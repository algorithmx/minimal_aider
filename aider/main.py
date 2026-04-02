#!/usr/bin/env python
"""
Simplified main entry point for minimal_aider.

Removed: git integration, analytics, config file loading, version checking.
Kept: Core initialization, file handling, coder creation, message loop.
"""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from aider import __version__
from aider.args import get_parser
from aider.coder import Coder
from aider.io import InputOutput
from aider.llm_client import Model, register_models
from aider.mcp import load_mcp_servers
from aider.utils import split_chat_history_markdown

from aider.dump import dump  # noqa: F401


def load_dotenv_files():
    """Load .env file from current directory."""
    dotenv_path = Path(".env")
    if dotenv_path.exists():
        load_dotenv(dotenv_path, override=True)
        return [str(dotenv_path)]
    return []


def main(argv=None, input=None, output=None, return_coder=False):
    """Main entry point."""
    if argv is None:
        argv = sys.argv[1:]

    # Parse arguments
    parser = get_parser()
    args = parser.parse_args(argv)

    # Load .env files
    loaded_dotenvs = load_dotenv_files()

    # Re-parse to include env vars
    args = parser.parse_args(argv)

    if args.verbose:
        print("Loaded .env files:", loaded_dotenvs)

    # Set up API key
    if args.api_key:
        os.environ["ANTHROPIC_API_KEY"] = args.api_key
    if args.base_url:
        os.environ["ANTHROPIC_BASE_URL"] = args.base_url

    # Check for API key
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("Error: ANTHROPIC_API_KEY not set.", file=sys.stderr)
        print("Set it via --api-key, ANTHROPIC_API_KEY env var, or .env file.", file=sys.stderr)
        return 1

    # Create IO
    io = InputOutput(
        pretty=True,
        yes_always=args.yes_always,
        input=input,
        output=output,
        chat_history_file=args.chat_history_file,
    )

    io.rule()

    # Load model settings
    model_settings_files = []
    if Path(args.model_settings_file).exists():
        model_settings_files.append(args.model_settings_file)

    if model_settings_files:
        try:
            register_models(model_settings_files)
            if args.verbose:
                io.tool_output(f"Loaded model settings from: {model_settings_files}")
        except Exception as e:
            io.tool_error(f"Error loading model settings: {e}")

    # Create model
    model_name = args.model or "claude-sonnet-4-20250514"
    main_model = Model(model_name, verbose=args.verbose)

    if args.verbose:
        io.tool_output(f"Using model: {main_model.name}")

    # Check if model has required keys
    if main_model.missing_keys:
        io.tool_error(f"Missing API keys: {main_model.missing_keys}")
        return 1

    # Set thinking tokens if specified
    if args.thinking_tokens is not None:
        main_model.set_thinking_tokens(args.thinking_tokens)

    # Collect files
    all_files = args.files + (args.file or [])
    fnames = [str(Path(fn).resolve()) for fn in all_files]

    read_only_fnames = []
    for fn in args.read or []:
        path = Path(fn).expanduser().resolve()
        if path.is_dir():
            read_only_fnames.extend(str(f) for f in path.rglob("*") if f.is_file())
        else:
            read_only_fnames.append(str(path))

    # Load MCP servers
    mcp_servers = load_mcp_servers(args.mcp_servers, args.mcp_servers_file, io, args.verbose)

    if mcp_servers and args.verbose:
        io.tool_output(f"Loaded {len(mcp_servers)} MCP server(s)")

    # Restore chat history if requested
    done_messages = []
    if args.restore_chat_history:
        history_md = io.read_text(args.chat_history_file)
        if history_md:
            done_messages = split_chat_history_markdown(history_md)
            if args.verbose:
                io.tool_output(f"Restored {len(done_messages)} messages from history")

    # Create Coder
    try:
        coder = Coder(
            main_model=main_model,
            io=io,
            allowed_fnames=fnames,
            read_only_fnames=read_only_fnames,
            stream=args.stream,
            verbose=args.verbose,
            done_messages=done_messages,
            mcp_servers=mcp_servers,
        )
    except Exception as e:
        io.tool_error(f"Error creating coder: {e}")
        return 1

    if return_coder:
        return coder

    # Exit if requested
    if args.exit:
        return 0

    # Handle single message
    if args.message:
        io.add_to_input_history(args.message)
        io.tool_output()
        coder.run(with_message=args.message)
        return 0

    if args.message_file:
        try:
            message_from_file = io.read_text(args.message_file)
            io.tool_output()
            coder.run(with_message=message_from_file)
        except FileNotFoundError:
            io.tool_error(f"Message file not found: {args.message_file}")
            return 1
        except IOError as e:
            io.tool_error(f"Error reading message file: {e}")
            return 1
        return 0

    # Interactive mode
    print(f"Aider v{__version__} - Model: {main_model.name}")
    print(f"Files available: {len(fnames)} (not loaded until requested)")
    if read_only_fnames:
        print(f"Read-only files: {len(read_only_fnames)}")
    if mcp_servers:
        print(f"MCP servers: {len(mcp_servers)}")
    print()
    print("Type your message, /add <file> to load a file, or /quit to exit.")
    print()

    while True:
        try:
            coder.run()
            return 0
        except KeyboardInterrupt:
            break

    return 0

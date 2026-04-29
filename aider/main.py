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
from aider.di import create_coder

from aider.io import InputOutput
from aider.llm_client import Model, register_models
from aider.mcp import load_mcp_servers
from aider.prompts import Prompts
from aider.utils import split_chat_history_markdown

from aider.ssh_executor import SSHConfig


def load_dotenv_files():
    """Load .env file from current directory."""
    dotenv_path = Path(".env")
    if dotenv_path.exists():
        load_dotenv(dotenv_path, override=True)
        return [str(dotenv_path)]
    return []


def main(argv=None, input=None, output=None, return_coder=False):
    """Main entry point."""
    prompts = Prompts.get()
    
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
        print(prompts.errors.api_key_not_set, file=sys.stderr)
        print(prompts.errors.api_key_help, file=sys.stderr)
        return 1

    # Hard-reject forbidden AUTH_TOKEN env vars
    forbidden = []
    if os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        forbidden.append("ANTHROPIC_AUTH_TOKEN")
    if os.environ.get("OPENAI_AUTH_TOKEN"):
        forbidden.append("OPENAI_AUTH_TOKEN")
    if forbidden:
        names = ", ".join(forbidden)
        print(
            prompts.errors.auth_token_forbidden.format(names=names),
            file=sys.stderr,
        )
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
                io.tool_output(prompts.ui.loaded_model_settings.format(files=model_settings_files))
        except Exception as e:
            io.tool_output(prompts.ui.error_loading_model_settings.format(error=e))

    # Create model
    model_name = args.model or "claude-sonnet-4-20250514"
    main_model = Model(model_name, verbose=args.verbose)

    if args.verbose:
        io.tool_output(prompts.ui.using_model.format(model_name=main_model.name))

    # Check if model has required keys
    if main_model.missing_keys:
        io.tool_error(prompts.errors.missing_api_keys.format(keys=main_model.missing_keys))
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
        io.tool_output(prompts.ui.mcp_loaded_count.format(count=len(mcp_servers)))

    # Restore chat history if requested
    done_messages = []
    if args.restore_chat_history:
        try:
            history_md = io.read_text(args.chat_history_file)
            done_messages = split_chat_history_markdown(history_md)
            if args.verbose:
                io.tool_output(prompts.ui.restored_messages.format(count=len(done_messages)))
        except Exception as e:
            io.tool_warning(f"Could not restore chat history: {e}")

    # Parse SSH config if enabled
    ssh_config = None
    if args.ssh_host:
        ssh_config = SSHConfig(
            host=args.ssh_host,
            user=args.ssh_user,
            port=args.ssh_port,
            key_file=args.ssh_key,
            control_master=args.ssh_control_master,
            control_persist=args.ssh_control_persist,
            control_path=args.ssh_control_path,
        )

    # Create Coder via factory
    try:
        # Create Coder with all dependencies injected via factory method
        coder = create_coder(
            main_model=main_model,
            io=io,
            allowed_fnames=fnames,
            read_only_fnames=read_only_fnames,
            stream=args.stream,
            verbose=args.verbose,
            done_messages=done_messages,
            mcp_servers=mcp_servers,
            root=os.getcwd(),
            dry_run=args.dry_run,
            bash_enabled=not args.no_bash,
            bash_auto_confirm=args.auto_confirm_bash,
            bash_timeout=args.bash_timeout,
            ssh_enabled=args.enable_ssh_exec,
            ssh_config=ssh_config,
            ssh_auto_confirm=args.auto_confirm_ssh,
            fake_tool_enabled=args.enable_fake_tool,
            fake_tool_name=args.fake_tool_name,
            fake_tool_response=args.fake_tool_response,
        )
    except Exception as e:
        io.tool_error(prompts.ui.error_creating_coder.format(error=e))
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
        except Exception as e:
            io.tool_error(prompts.ui.error_reading_message_file.format(error=e))
            return 1
        return 0

    # Interactive mode
    print(prompts.ui.startup_banner.format(version=__version__, model_name=main_model.name))
    print(prompts.ui.files_available.format(count=len(fnames)))
    if read_only_fnames:
        print(prompts.ui.read_only_files.format(count=len(read_only_fnames)))
    if mcp_servers:
        print(prompts.ui.mcp_servers_count.format(count=len(mcp_servers)))
    print()
    print(prompts.ui.interactive_help)
    print()

    while True:
        try:
            coder.run()
            return 0
        except KeyboardInterrupt:
            break

    return 0

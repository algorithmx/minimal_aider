"""Minimalist entry point for aider-minimal-agentic."""

import os
import sys

from aider import models
from aider.args import get_parser
from aider.commands import SwitchCoder
from aider.io import InputOutput
from aider.mcp import load_mcp_servers


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]

    parser = get_parser([], None)
    args, unknown = parser.parse_known_args(argv)
    args = parser.parse_args(argv)

    # Set API keys from --api-key arguments
    if args.api_key:
        for api_setting in args.api_key:
            try:
                provider, key = api_setting.split("=", 1)
                env_var = f"{provider.strip().upper()}_API_KEY"
                os.environ[env_var] = key.strip()
            except ValueError:
                print(f"Invalid --api-key format: {api_setting}", file=sys.stderr)
                return 1

    if args.anthropic_api_key:
        os.environ["ANTHROPIC_API_KEY"] = args.anthropic_api_key

    if args.openai_api_key:
        os.environ["OPENAI_API_KEY"] = args.openai_api_key

    if args.timeout:
        models.request_timeout = args.timeout

    # Create IO
    io = InputOutput(
        pretty=True,
        yes_always=args.yes_always,
        encoding=args.encoding,
    )

    # Register models from user-specified settings/metadata files
    model_settings_fnames = [args.model_settings_file] if args.model_settings_file else []
    model_metadata_fnames = [args.model_metadata_file] if args.model_metadata_file else []
    if model_settings_fnames:
        models.register_models(model_settings_fnames)
    if model_metadata_fnames:
        models.register_custom_models(model_metadata_fnames)

    # Determine model
    model_name = args.model or models.DEFAULT_MODEL_NAME

    # Handle aliases
    if args.alias:
        for alias_def in args.alias:
            parts = alias_def.split(":", 1)
            if len(parts) == 2:
                models.MODEL_ALIASES[parts[0].strip()] = parts[1].strip()

    main_model = models.Model(model_name)

    # Process MCP servers
    mcp_servers = None
    if args.mcp_servers or args.mcp_servers_file:
        mcp_servers = load_mcp_servers(args.mcp_servers, args.mcp_servers_file)

    # Collect files
    all_files = args.files + (args.file or [])
    fnames = [str(os.path.abspath(f)) for f in all_files]

    # Import Coder here to avoid circular imports at module level
    from aider.coders import Coder

    # Default to "ask" format since we only have ask/whole/diff coders
    edit_format = args.edit_format or "ask"

    # Create the coder
    try:
        coder = Coder.create(
            main_model=main_model,
            edit_format=edit_format,
            io=io,
            fnames=fnames,
            auto_commits=False,
            dirty_commits=False,
            use_git=False,
            verbose=args.verbose,
            mcp_servers=mcp_servers,
            suggest_shell_commands=getattr(args, "suggest_shell_commands", True),
            chat_language=args.chat_language,
        )
    except Exception as e:
        io.tool_error(f"Failed to create coder: {e}")
        if args.verbose:
            import traceback
            traceback.print_exc()
        return 1

    coder.show_announcements()

    # Handle --message mode
    if args.message:
        io.add_to_input_history(args.message)
        try:
            coder.run(with_message=args.message)
        except SwitchCoder:
            pass
        return

    if args.message_file:
        message = io.read_text(args.message_file)
        if message is None:
            io.tool_error(f"Could not read message file: {args.message_file}")
            return 1
        coder.run(with_message=message)
        return

    # Interactive loop
    while True:
        try:
            coder.run()
            return
        except SwitchCoder as switch:
            kwargs = dict(io=io, from_coder=coder)
            kwargs.update(switch.kwargs)
            if "show_announcements" in kwargs:
                del kwargs["show_announcements"]
            coder = Coder.create(**kwargs)
            if switch.kwargs.get("show_announcements") is not False:
                coder.show_announcements()
        except KeyboardInterrupt:
            io.tool_warning("\nGoodbye!")
            return


if __name__ == "__main__":
    sys.exit(main() or 0)

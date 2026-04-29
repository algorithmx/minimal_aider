import os

from aider.coder import Coder
from aider.file_manager import FileManager
from aider.message_builder import MessageBuilder
from aider.tool_runtime import ToolRuntime
from aider.stream_handler import StreamHandler
from aider.slash_command_handler import SlashCommandHandler
from aider.shell_command_runner import ShellCommandRunner
from aider.backup import BackupManager
from aider.linter import Linter
from aider.edit_applier import EditApplier
from aider.prompts import Prompts
from aider.workspace_service import WorkspaceService


class UnknownEditFormat(ValueError):
    def __init__(self, edit_format, valid_formats):
        self.edit_format = edit_format
        self.valid_formats = valid_formats
        p = Prompts.get()
        super().__init__(
            p.errors.unknown_edit_format.format(
                edit_format=edit_format,
                valid_formats=", ".join(valid_formats),
            )
        )


def create_coder(main_model=None, io=None, edit_format=None,
                 from_coder=None, summarize_from_coder=True,
                 root=None, dry_run=False,
                 bash_enabled=True, bash_auto_confirm=False, bash_timeout=60,
                 ssh_enabled=False, ssh_config=None, ssh_auto_confirm=False,
                 **kwargs):
    """
    Single factory entry point for creating a Coder with all dependencies wired.
    Handles from_coder state cloning, default model creation, and edit_format
    validation — all logic previously in Coder.create().
    """

    # Default main_model
    if not main_model:
        from aider.llm_client import Model, DEFAULT_MODEL_NAME
        main_model = Model(DEFAULT_MODEL_NAME)

    if edit_format is None:
        edit_format = "whole"

    # Handle from_coder: clone state from an existing Coder
    if from_coder:
        use_kwargs = dict(from_coder.original_kwargs)
        done_messages = from_coder._state.done_messages

        if edit_format != from_coder.edit_format and done_messages and summarize_from_coder:
            p = Prompts.get()
            io.tool_warning(p.errors.summarization_unavailable)

        update = dict(
            fnames=list(from_coder.file_manager.abs_fnames),
            read_only_fnames=list(from_coder.file_manager.abs_read_only_fnames),
            done_messages=done_messages,
            cur_messages=from_coder._state.cur_messages,
            ignore_mentions=from_coder.ignore_mentions,
        )
        use_kwargs.update(update)
        use_kwargs.update(kwargs)
        kwargs = use_kwargs

    # Only support "whole" edit format for simplicity
    if edit_format != "whole":
        valid_formats = ["whole"]
        raise UnknownEditFormat(edit_format, valid_formats)

    root = root or os.getcwd()

    # Core services
    workspace_service = WorkspaceService(root, io)
    file_manager = FileManager(root, io, workspace_service=workspace_service)
    backup_manager = BackupManager()
    linter = Linter(io=io)

    # Collaborators (dependency order matters)
    message_builder = MessageBuilder(file_manager=file_manager)
    edit_applier = EditApplier(backup_manager, io, linter)
    tool_runtime = ToolRuntime(
        file_manager=file_manager,
        edit_applier=edit_applier,
        io=io,
        root=root,
        workspace_service=workspace_service,
        dry_run=dry_run,
        bash_enabled=bash_enabled,
        bash_auto_confirm=bash_auto_confirm,
        bash_timeout=bash_timeout,
        ssh_enabled=ssh_enabled,
        ssh_config=ssh_config,
        ssh_auto_confirm=ssh_auto_confirm,
        fake_tool_enabled=kwargs.get("fake_tool_enabled", False),
        fake_tool_name=kwargs.get("fake_tool_name", "inspect_artifact"),
        fake_tool_response=kwargs.get("fake_tool_response"),
    )
    stream = kwargs.get("stream", True)
    if main_model is not None:
        stream = stream and main_model.streaming
    stream_handler = StreamHandler(io=io, model=main_model, stream=stream, tool_runtime=tool_runtime)
    slash_command_handler = SlashCommandHandler(file_manager=file_manager, io=io)
    shell_command_runner = ShellCommandRunner(io=io, root=root)

    coder = Coder(
        main_model=main_model,
        io=io,
        file_manager=file_manager,
        message_builder=message_builder,
        tool_runtime=tool_runtime,
        stream_handler=stream_handler,
        slash_command_handler=slash_command_handler,
        shell_command_runner=shell_command_runner,
        **kwargs,
    )
    coder.original_kwargs = dict(kwargs)
    return coder

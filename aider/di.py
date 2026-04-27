import os

from aider.coder import Coder
from aider.file_manager import FileManager
from aider.message_builder import MessageBuilder
from aider.tool_runtime import ToolRuntime
from aider.tool_processor import ToolProcessor
from aider.stream_handler import StreamHandler
from aider.slash_command_handler import SlashCommandHandler
from aider.backup import BackupManager
from aider.linter import Linter
from aider.edit_applier import EditApplier
from aider.workspace_service import WorkspaceService

def create_coder(main_model=None, io=None, root=None, dry_run=False,
                 bash_enabled=True, bash_auto_confirm=False, bash_timeout=60,
                 ssh_enabled=False, ssh_config=None, ssh_auto_confirm=False,
                 **kwargs):
    """
    Create a Coder with all dependencies wired.
    """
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
    tool_processor = ToolProcessor(runtime=tool_runtime)
    stream_handler = StreamHandler(io=io)
    slash_command_handler = SlashCommandHandler(file_manager=file_manager, io=io)

    return Coder(
        main_model=main_model,
        io=io,
        file_manager=file_manager,
        message_builder=message_builder,
        tool_runtime=tool_runtime,
        tool_processor=tool_processor,
        stream_handler=stream_handler,
        slash_command_handler=slash_command_handler,
        dry_run=dry_run,
        **kwargs,
    )

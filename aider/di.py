import os

from aider.coder import Coder
from aider.file_manager import FileManager
from aider.message_builder import MessageBuilder
from aider.tool_processor import ToolProcessor
from aider.stream_handler import StreamHandler
from aider.slash_command_handler import SlashCommandHandler
from aider.agentic_loop import AgenticLoop
from aider.backup import BackupManager
from aider.linter import Linter
from aider.edit_applier import EditApplier

def create_coder(main_model=None, io=None, root=None, dry_run=False,
                 bash_enabled=True, bash_auto_confirm=False, bash_timeout=60,
                 ssh_enabled=False, ssh_config=None, ssh_auto_confirm=False,
                 **kwargs):
    """
    Create a Coder with all dependencies wired.
    """
    root = root or os.getcwd()

    # Core services
    file_manager = FileManager(root, io)
    backup_manager = BackupManager()
    linter = Linter(io=io)

    # Collaborators (dependency order matters)
    message_builder = MessageBuilder(file_manager=file_manager)
    edit_applier = EditApplier(backup_manager, io, linter)
    tool_processor = ToolProcessor(
        file_manager=file_manager,
        edit_applier=edit_applier,
        io=io,
        root=root,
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
    stream_handler = StreamHandler(io=io)
    slash_command_handler = SlashCommandHandler(file_manager=file_manager, io=io)

    agentic_loop = AgenticLoop(
        stream_handler=stream_handler,
        tool_processor=tool_processor,
        message_builder=message_builder,
        io=io,
    )

    return Coder(
        main_model=main_model,
        io=io,
        file_manager=file_manager,
        message_builder=message_builder,
        tool_processor=tool_processor,
        stream_handler=stream_handler,
        slash_command_handler=slash_command_handler,
        agentic_loop=agentic_loop,
        dry_run=dry_run,
        **kwargs,
    )

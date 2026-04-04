"""
Dependency injection factory for Coder collaborators.
"""

import os

from aider.file_manager import FileManager
from aider.edit_applier import EditApplier
from aider.message_builder import MessageBuilder
from aider.tool_processor import ToolProcessor
from aider.stream_handler import StreamHandler
from aider.slash_command_handler import SlashCommandHandler
from aider.agentic_loop import AgenticLoop
from aider.backup import BackupManager
from aider.linter import Linter
from aider.tools import ToolExecutor


def build_coder_dependencies(main_model=None, io=None, **kwargs):
    """Factory that wires all Coder collaborators."""
    root = kwargs.get('root', os.getcwd())
    dry_run = kwargs.get('dry_run', False)

    file_manager = FileManager(root, io)

    # Create shared dependencies first
    backup_manager = BackupManager()
    linter = Linter(io)

    edit_applier = EditApplier(
        file_manager, io, dry_run,
        backup_manager=backup_manager,
        linter=linter
    )

    message_builder = MessageBuilder(file_manager)

    # Create ToolExecutor once, shared
    tool_executor = ToolExecutor(io, backup_manager, root)
    tool_processor = ToolProcessor(
        file_manager, edit_applier, io, root, dry_run,
        tool_executor=tool_executor
    )

    stream_handler = StreamHandler(io)
    slash_command_handler = SlashCommandHandler(file_manager, io)
    agentic_loop = AgenticLoop(stream_handler, tool_processor, message_builder, io)

    return {
        'file_manager': file_manager,
        'edit_applier': edit_applier,
        'message_builder': message_builder,
        'tool_processor': tool_processor,
        'stream_handler': stream_handler,
        'slash_command_handler': slash_command_handler,
        'agentic_loop': agentic_loop,
    }

"""
Dependency injection configuration for aider.

Provides factory functions and container configuration for wiring
all components with proper dependency injection.

Usage:
    from aider.di import create_container, create_coder
    
    # Create container with configuration
    container = create_container({"root": "/path/to/project"})
    
    # Register custom implementations
    container.register_instance(ILogger, MyCustomLogger())
    
    # Create Coder with all dependencies injected
    coder = create_coder(main_model=model, io=io, root="/path/to/project")
"""

import os
from typing import Any, Dict, Optional

from aider.container import DIContainer
from aider.interfaces import (
    ILLMClient,
    IModelInfoProvider,
    IBackupManager,
    ILinter,
    IFileManager,
    IEditApplier,
    IMessageBuilder,
    IToolProcessor,
    IAgenticLoop,
    IStreamHandler,
    ISlashCommandHandler,
    IInputOutput,
)

# Core components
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
from aider.io import InputOutput

# LLM components
from aider.llm.client import AnthropicClient
from aider.llm.models import Model, ModelInfoManager, model_info_manager


def create_container(config: Optional[Dict[str, Any]] = None) -> DIContainer:
    """
    Create and configure the DI container with all aider components.
    
    Args:
        config: Optional configuration dictionary with keys like:
            - root: Project root directory
            - dry_run: Whether to run in dry-run mode
            - model_name: Default model name
            - verbose: Enable verbose output
            - timeout: LLM client timeout
            
    Returns:
        Configured DIContainer instance
    """
    config = config or {}
    container = DIContainer()
    
    # Register configuration (both by name and by type for compatibility)
    container.register_instance("config", config)
    container.register_instance(dict, config)
    
    # Register LLM components
    _register_llm_components(container, config)
    
    # Register core collaborator components
    _register_core_components(container, config)
    
    return container


def _register_llm_components(container: DIContainer, config: Dict[str, Any]) -> None:
    """Register LLM-related components."""
    
    # Register LLM client as singleton
    def create_llm_client():
        return AnthropicClient(
            timeout=config.get("timeout", 600),
            base_url=os.environ.get("ANTHROPIC_BASE_URL"),
            api_key=os.environ.get("ANTHROPIC_API_KEY"),
        )
    
    container.register_factory(ILLMClient, create_llm_client, scope="singleton")
    container.register(AnthropicClient, factory=create_llm_client, scope="singleton")
    
    # Register model info provider
    container.register_instance(IModelInfoProvider, model_info_manager)
    container.register_instance(ModelInfoManager, model_info_manager)
    
    # Register Model (transient - each Coder gets its own)
    container.register(Model, Model)


def _register_core_components(container: DIContainer, config: Dict[str, Any]) -> None:
    """Register core collaborator components."""
    
    # InputOutput - singleton (shared across application)
    container.register_factory(
        InputOutput,
        lambda: InputOutput(),
        scope="singleton"
    )
    container.register(IInputOutput, InputOutput, scope="singleton")
    
    # FileManager - transient (each Coder gets its own)
    container.register(IFileManager, FileManager)
    container.register(FileManager, FileManager)
    
    # BackupManager - singleton (shared across components)
    container.register(IBackupManager, BackupManager, scope="singleton")
    container.register(BackupManager, BackupManager, scope="singleton")
    
    # Linter - transient (each component gets its own)
    container.register(ILinter, Linter)
    container.register(Linter, Linter)
    
    # EditApplier - transient
    container.register(IEditApplier, EditApplier)
    container.register(EditApplier, EditApplier)
    
    # MessageBuilder - transient
    container.register(IMessageBuilder, MessageBuilder)
    container.register(MessageBuilder, MessageBuilder)
    
    # ToolExecutor - transient (created per ToolProcessor)
    container.register(ToolExecutor, ToolExecutor)
    
    # ToolProcessor - transient
    container.register(IToolProcessor, ToolProcessor)
    container.register(ToolProcessor, ToolProcessor)
    
    # StreamHandler - transient
    container.register(IStreamHandler, StreamHandler)
    container.register(StreamHandler, StreamHandler)
    
    # SlashCommandHandler - transient
    container.register(ISlashCommandHandler, SlashCommandHandler)
    container.register(SlashCommandHandler, SlashCommandHandler)
    
    # AgenticLoop - transient
    container.register(IAgenticLoop, AgenticLoop)
    container.register(AgenticLoop, AgenticLoop)


def create_coder(
    container: Optional[DIContainer] = None,
    main_model: Optional[Model] = None,
    io: Optional[InputOutput] = None,
    **kwargs
) -> "Coder":
    """
    Create a Coder instance with fully injected dependencies.
    
    This is a convenience factory that handles container setup and
    Coder instantiation with all required dependencies.
    
    Args:
        container: Optional pre-configured container
        main_model: Optional pre-created Model instance
        io: Optional pre-created InputOutput instance
        **kwargs: Additional configuration (root, dry_run, verbose, etc.)
        
    Returns:
        Configured Coder instance
        
    Example:
        coder = create_coder(
            main_model=model,
            io=io,
            root="/path/to/project",
            dry_run=False
        )
    """
    from aider.coder import Coder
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
    
    # Create container if not provided
    if container is None:
        config = {
            "root": kwargs.get("root", os.getcwd()),
            "dry_run": kwargs.get("dry_run", False),
            "verbose": kwargs.get("verbose", False),
            "timeout": kwargs.get("timeout", 600),
        }
        container = create_container(config)
    
    # Register provided instances
    if main_model is not None:
        container.register_instance(Model, main_model)
    
    if io is not None:
        container.register_instance(InputOutput, io)
        container.register_instance(IInputOutput, io)
    
    # Resolve dependencies from container
    root = kwargs.get("root", os.getcwd())
    dry_run = kwargs.get("dry_run", False)
    
    # Get or create InputOutput
    if io is None:
        io = container.resolve(InputOutput)
    
    # Create FileManager first and register it so all collaborators get the same instance
    file_manager = FileManager(root, io)
    container.register_instance(IFileManager, file_manager)
    container.register_instance(FileManager, file_manager)
    
    # Create other collaborators via DI - they will use the registered FileManager
    edit_applier = container.resolve(IEditApplier)
    message_builder = container.resolve(IMessageBuilder)
    tool_processor = container.resolve(IToolProcessor)
    stream_handler = container.resolve(IStreamHandler)
    slash_command_handler = container.resolve(ISlashCommandHandler)
    agentic_loop = container.resolve(IAgenticLoop)
    
    # Create Coder with all dependencies injected
    # Filter out DI-specific kwargs that Coder doesn't accept
    coder_kwargs = {k: v for k, v in kwargs.items() if k not in ('root', 'timeout')}
    
    return Coder(
        main_model=main_model,
        io=io,
        file_manager=file_manager,
        edit_applier=edit_applier,
        message_builder=message_builder,
        tool_processor=tool_processor,
        stream_handler=stream_handler,
        slash_command_handler=slash_command_handler,
        agentic_loop=agentic_loop,
        **coder_kwargs
    )

"""
Abstract interfaces for core components.

Defines protocols and abstract base classes that enable:
- Dependency injection
- Mock substitution for testing
- Implementation swapping

Usage:
    from aider.interfaces import ILLMClient, IBackupManager
    
    class MyService:
        def __init__(self, llm_client: ILLMClient, backup_manager: IBackupManager):
            self.llm_client = llm_client
            self.backup_manager = backup_manager
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Protocol, Set, Tuple, Union, runtime_checkable


# =============================================================================
# LLM Interfaces
# =============================================================================

@runtime_checkable
class ILLMClient(Protocol):
    """Interface for LLM API clients."""
    
    def get_client(self) -> Any:
        """Get the underlying API client instance."""
        ...
    
    def count_tokens(self, model: str, messages: List[Dict], system: Optional[str] = None) -> int:
        """Count tokens in messages."""
        ...


@runtime_checkable
class IModelInfoProvider(Protocol):
    """Interface for model information lookup."""
    
    def get_model_info(self, model: str) -> Dict[str, Any]:
        """Get information about a model."""
        ...


# =============================================================================
# File Management Interfaces
# =============================================================================

@runtime_checkable
class IFileManager(Protocol):
    """Interface for file management."""
    
    @property
    def root(self) -> str:
        """Get the root directory."""
        ...
    
    @property
    def abs_fnames(self) -> Set[str]:
        """Get absolute file names being tracked."""
        ...
    
    @property
    def abs_read_only_fnames(self) -> Set[str]:
        """Get read-only file names."""
        ...
    
    @property
    def allowed_fnames(self) -> Set[str]:
        """Get allowed file names."""
        ...
    
    def abs_root_path(self, path: str) -> str:
        """Get absolute path from relative path."""
        ...
    
    def get_rel_fname(self, fname: str) -> str:
        """Get relative filename from absolute path."""
        ...
    
    def choose_fence(self) -> None:
        """Choose appropriate fence for code blocks."""
        ...


# =============================================================================
# Edit and Backup Interfaces
# =============================================================================

@runtime_checkable
class IBackupManager(Protocol):
    """Interface for backup management."""
    
    def backup_file(self, path: str) -> None:
        """Backup a single file."""
        ...
    
    def backup_files(self, paths: Set[str]) -> None:
        """Backup multiple files."""
        ...
    
    def restore_file(self, path: str) -> bool:
        """Restore a file from backup."""
        ...
    
    def restore_all(self) -> List[str]:
        """Restore all backed up files."""
        ...


@runtime_checkable
class ILinter(Protocol):
    """Interface for linting."""
    
    def lint(self, fname: str) -> List[Dict[str, Any]]:
        """Lint a file and return errors."""
        ...
    
    def format_lint_errors(self, errors: List[Dict[str, Any]]) -> str:
        """Format lint errors for display."""
        ...


@runtime_checkable
class IEditApplier(Protocol):
    """Interface for applying edits."""
    
    @property
    def backup_manager(self) -> IBackupManager:
        """Get the backup manager."""
        ...
    
    @backup_manager.setter
    def backup_manager(self, value: IBackupManager) -> None:
        """Set the backup manager."""
        ...
    
    @property
    def dry_run(self) -> bool:
        """Get dry run mode."""
        ...
    
    @dry_run.setter
    def dry_run(self, value: bool) -> None:
        """Set dry run mode."""
        ...
    
    def apply_updates(self, content: str, fence: Tuple[str, str]) -> Set[str]:
        """Apply SEARCH/REPLACE updates from content."""
        ...


# =============================================================================
# Message and Tool Interfaces
# =============================================================================

@runtime_checkable
class IMessageBuilder(Protocol):
    """Interface for message building."""
    
    def format_messages(
        self,
        main_model: Any,
        done_messages: List[Dict],
        cur_messages: List[Dict],
        add_cache_headers: bool = False
    ) -> Any:
        """Format all messages for the LLM."""
        ...
    
    def get_chat_files_messages(self, main_model: Any) -> List[Dict]:
        """Get messages for chat files."""
        ...
    
    def get_readonly_files_messages(self, main_model: Any) -> List[Dict]:
        """Get messages for read-only files."""
        ...


@runtime_checkable
class IToolProcessor(Protocol):
    """Interface for tool processing."""
    
    @property
    def num_tool_calls(self) -> int:
        """Get number of tool calls made."""
        ...
    
    @num_tool_calls.setter
    def num_tool_calls(self, value: int) -> None:
        """Set number of tool calls."""
        ...
    
    @property
    def max_tool_calls(self) -> int:
        """Get maximum allowed tool calls."""
        ...
    
    @max_tool_calls.setter
    def max_tool_calls(self, value: int) -> None:
        """Set maximum allowed tool calls."""
        ...
    
    def get_tool_list(self) -> List[Dict]:
        """Get list of available tools."""
        ...
    
    def process_tool_calls(self, tool_call_response: Any, cur_messages: List[Dict], edited_files: Set[str]) -> Any:
        """Process tool calls from LLM response."""
        ...


# =============================================================================
# Loop and Stream Interfaces
# =============================================================================

@runtime_checkable
class IAgenticLoop(Protocol):
    """Interface for the agentic loop."""
    
    def run(self, coder: Any, inp: str):
        """Run the agentic loop with user input."""
        ...


@runtime_checkable
class IStreamHandler(Protocol):
    """Interface for stream handling."""
    
    def send(self, coder: Any, messages: List[Dict], model: Any = None, functions: Any = None):
        """Send messages and handle streaming response."""
        ...
    
    def show_send_output_stream(self, coder: Any, completion: Any):
        """Stream output from LLM."""
        ...


@runtime_checkable
class ISlashCommandHandler(Protocol):
    """Interface for slash command handling."""
    
    def get_input(self, coder: Any) -> str:
        """Get input from user with slash command support."""
        ...
    
    def handle_slash_command(self, coder: Any, cmd: str) -> Optional[str]:
        """Handle a slash command."""
        ...


# =============================================================================
# I/O Interface
# =============================================================================

@runtime_checkable
class IInputOutput(Protocol):
    """Interface for input/output operations."""
    
    def tool_output(self, msg: str = "", bold: bool = False, log_only: bool = False, strip: bool = True) -> None:
        """Output a tool message."""
        ...
    
    def tool_error(self, msg: str, strip: bool = True) -> None:
        """Output an error message."""
        ...
    
    def tool_warning(self, msg: str) -> None:
        """Output a warning message."""
        ...
    
    def confirm_ask(self, msg: str, subject: Optional[str] = None, **kwargs) -> bool:
        """Ask for confirmation."""
        ...
    
    def read_text(self, path: str) -> str:
        """Read text from a file."""
        ...
    
    def write_text(self, path: str, content: str) -> None:
        """Write text to a file."""
        ...


# =============================================================================
# Abstract Base Classes (for inheritance)
# =============================================================================

class AbstractLLMClient(ABC):
    """Abstract base class for LLM clients."""
    
    @abstractmethod
    def get_client(self) -> Any:
        """Get the underlying API client instance."""
        pass
    
    @abstractmethod
    def count_tokens(self, model: str, messages: List[Dict], system: Optional[str] = None) -> int:
        """Count tokens in messages."""
        pass


class AbstractBackupManager(ABC):
    """Abstract base class for backup managers."""
    
    @abstractmethod
    def backup_file(self, path: str) -> None:
        """Backup a single file."""
        pass
    
    @abstractmethod
    def restore_file(self, path: str) -> bool:
        """Restore a file from backup."""
        pass

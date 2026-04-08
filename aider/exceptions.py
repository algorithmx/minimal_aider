"""Centralized exception hierarchy for minimal_aider.

This module defines a comprehensive exception hierarchy that provides:
1. Consistent error types across the codebase
2. Rich error context (messages, details, original cause)
3. A centralized ErrorHandler for consistent formatting
"""

import traceback
from typing import Optional


class AiderError(Exception):
    """Base exception for all Aider errors.
    
    All custom exceptions in the aider codebase should inherit from this
    to allow catching all aider-specific errors in a single except block.
    
    Attributes:
        message: Primary error message
        details: Additional context for the error
        cause: Original exception that caused this (if wrapped)
    """
    
    def __init__(self, message: str, *, details: Optional[str] = None, cause: Optional[Exception] = None):
        super().__init__(message)
        self.message = message
        self.details = details
        self.cause = cause

    def __str__(self) -> str:
        if self.details:
            return f"{self.message}: {self.details}"
        return self.message

    def format_full(self) -> str:
        """Format the error with full context including cause."""
        lines = [self.message]
        if self.details:
            lines.append(f"  Details: {self.details}")
        if self.cause:
            lines.append(f"  Caused by: {type(self.cause).__name__}: {self.cause}")
        return "\n".join(lines)


# =============================================================================
# File Operations
# =============================================================================

class FileOperationError(AiderError):
    """File operation failed (read, write, delete, rename)."""
    pass


class FileNotFoundError(FileOperationError):
    """File not found when expected to exist."""
    pass


class FileReadError(FileOperationError):
    """Failed to read file content."""
    pass


class FileWriteError(FileOperationError):
    """Failed to write file content."""
    pass


class FileAccessError(FileOperationError):
    """Permission denied or access error."""
    pass


class FileAlreadyExistsError(FileOperationError):
    """File already exists when expected not to."""
    pass


# =============================================================================
# Edit Operations
# =============================================================================

class EditError(AiderError):
    """Edit operation failed."""
    pass


class SearchReplaceError(EditError):
    """SEARCH/REPLACE block parsing or application failed."""
    pass


class NoMatchError(EditError):
    """Search text not found in file content."""
    pass


class MultipleMatchesError(EditError):
    """Search text found multiple times (ambiguous)."""
    pass


class ParseError(EditError):
    """Failed to parse edit block format."""
    pass


# =============================================================================
# Tool Operations
# =============================================================================

class ToolError(AiderError):
    """Tool execution failed."""
    pass


class ToolNotFoundError(ToolError):
    """Requested tool not found."""
    pass


class ToolExecutionError(ToolError):
    """Tool execution raised an exception."""
    pass


class ToolValidationError(ToolError):
    """Tool arguments failed validation."""
    pass


# =============================================================================
# LLM/API Operations
# =============================================================================

class LLMError(AiderError):
    """LLM API operation failed."""
    pass


class APIError(LLMError):
    """API request failed (non-retryable)."""
    pass


class APIRetryableError(LLMError):
    """API request failed but can be retried."""
    pass


class ContextWindowError(LLMError):
    """Context window exceeded."""
    pass


class AuthenticationError(LLMError):
    """API authentication failed."""
    pass


class RateLimitError(APIRetryableError):
    """Rate limit exceeded."""
    pass


# =============================================================================
# MCP Operations
# =============================================================================

class MCPError(AiderError):
    """MCP server operation failed."""
    pass


class MCPServerError(MCPError):
    """MCP server connection or execution failed."""
    pass


class MCPToolError(MCPError):
    """MCP tool execution failed."""
    pass


# =============================================================================
# Configuration/Input Errors
# =============================================================================

class ConfigurationError(AiderError):
    """Configuration error."""
    pass


class ValidationError(AiderError):
    """Input validation failed."""
    pass


# =============================================================================
# Error Handler
# =============================================================================

class ErrorHandler:
    """Centralized error handling with consistent formatting.
    
    This class provides a unified way to handle and display errors
    throughout the codebase, ensuring consistent user experience.
    
    Example:
        handler = ErrorHandler(io)
        try:
            result = risky_operation()
        except AiderError as e:
            handler.handle(e)
        except Exception as e:
            handler.handle(e, show_traceback=True)
    """
    
    def __init__(self, io):
        """Initialize with an IO instance.
        
        Args:
            io: An InputOutput instance with tool_error(), tool_warning() methods
        """
        self.io = io
    
    def handle(self, error: Exception, *, show_traceback: bool = False) -> None:
        """Handle an error with consistent formatting.
        
        Args:
            error: The exception to handle
            show_traceback: Whether to show full traceback for unexpected errors
        """
        if isinstance(error, AiderError):
            # Structured aider error - show message and details
            self.io.tool_error(str(error))
            if error.details:
                self.io.tool_warning(f"Details: {error.details}")
            
            # Show cause traceback if requested
            if show_traceback and error.cause:
                lines = traceback.format_exception(
                    type(error.cause), error.cause, error.cause.__traceback__
                )
                self.io.tool_warning("Caused by:")
                self.io.tool_warning("".join(lines))
        else:
            # Unexpected error - show message and optionally traceback
            self.io.tool_error(str(error))
            if show_traceback:
                lines = traceback.format_exception(type(error), error, error.__traceback__)
                self.io.tool_warning("Traceback:")
                self.io.tool_warning("".join(lines))
    
    def handle_warning(self, message: str, *, details: Optional[str] = None) -> None:
        """Handle a warning message.
        
        Args:
            message: The warning message
            details: Optional additional details
        """
        if details:
            self.io.tool_warning(f"{message}: {details}")
        else:
            self.io.tool_warning(message)
    
    def handle_fatal(self, error: Exception, *, show_traceback: bool = True) -> None:
        """Handle a fatal error that should terminate the operation.
        
        Args:
            error: The fatal exception
            show_traceback: Whether to show full traceback
        """
        self.io.tool_error("Fatal error occurred:")
        self.handle(error, show_traceback=show_traceback)


# =============================================================================
# Helper functions for common error patterns
# =============================================================================

def wrap_exception(exc: Exception, message: str, error_class: type = AiderError) -> AiderError:
    """Wrap an exception in an AiderError.
    
    Args:
        exc: The original exception
        message: New error message
        error_class: The AiderError subclass to use
        
    Returns:
        A new AiderError wrapping the original
    """
    return error_class(message, cause=exc)


def raise_from_os_error(path: str, exc: OSError) -> None:
    """Convert an OSError to the appropriate AiderError.
    
    Args:
        path: The file path that caused the error
        exc: The original OSError
        
    Raises:
        FileNotFoundError: If file doesn't exist
        FileAccessError: If permission denied
        FileOperationError: For other OS errors
    """
    import errno
    
    if exc.errno == errno.ENOENT:
        raise FileNotFoundError(f"File not found: {path}", cause=exc)
    elif exc.errno in (errno.EACCES, errno.EPERM):
        raise FileAccessError(f"Permission denied: {path}", cause=exc)
    else:
        raise FileOperationError(f"File operation failed: {path}", details=str(exc), cause=exc)

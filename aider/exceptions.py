"""Exception hierarchy for minimal_aider."""

import errno
from typing import Optional


class AiderError(Exception):
    """Base exception for all Aider errors.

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


# File Operations

class FileOperationError(AiderError):
    """File operation failed (read, write, delete, rename)."""
    pass


class FileNotFoundAiderError(FileOperationError):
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


# Edit Operations

class SearchReplaceError(AiderError):
    """SEARCH/REPLACE block parsing or application failed."""
    pass


# Tool Operations

class ToolError(AiderError):
    """Tool execution failed."""
    pass


# Helper functions

def raise_from_os_error(path: str, exc: OSError) -> None:
    """Convert an OSError to the appropriate AiderError.

    Args:
        path: The file path that caused the error
        exc: The original OSError

    Raises:
        FileNotFoundAiderError: If file doesn't exist
        FileAccessError: If permission denied
        FileOperationError: For other OS errors
    """
    if exc.errno == errno.ENOENT:
        raise FileNotFoundAiderError(f"File not found: {path}", cause=exc)
    elif exc.errno in (errno.EACCES, errno.EPERM):
        raise FileAccessError(f"Permission denied: {path}", cause=exc)
    else:
        raise FileOperationError(f"File operation failed: {path}", details=str(exc), cause=exc)

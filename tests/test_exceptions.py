"""Tests for the exception hierarchy."""

import errno
import os
import pytest
from aider.exceptions import (
    # Base
    AiderError,
    # File operations
    FileOperationError,
    FileNotFoundError,
    FileReadError,
    FileWriteError,
    FileAccessError,
    # Edit operations
    EditError,
    SearchReplaceError,
    NoMatchError,
    MultipleMatchesError,
    ParseError,
    # Tool operations
    ToolError,
    ToolNotFoundError,
    ToolExecutionError,
    ToolValidationError,
    # LLM operations
    LLMError,
    APIError,
    APIRetryableError,
    ContextWindowError,
    AuthenticationError,
    RateLimitError,
    # MCP operations
    MCPError,
    MCPServerError,
    MCPToolError,
    # Config/Validation
    ConfigurationError,
    ValidationError,
    # Helpers
    ErrorHandler,
    wrap_exception,
    raise_from_os_error,
)
from aider.io import InputOutput


class TestExceptionHierarchy:
    """Test the exception class hierarchy."""

    def test_all_exceptions_inherit_from_aider_error(self):
        """All custom exceptions should inherit from AiderError."""
        exceptions = [
            FileOperationError("test"),
            FileNotFoundError("test"),
            FileReadError("test"),
            FileWriteError("test"),
            FileAccessError("test"),
            EditError("test"),
            SearchReplaceError("test"),
            NoMatchError("test"),
            MultipleMatchesError("test"),
            ParseError("test"),
            ToolError("test"),
            ToolNotFoundError("test"),
            ToolExecutionError("test"),
            ToolValidationError("test"),
            LLMError("test"),
            APIError("test"),
            APIRetryableError("test"),
            ContextWindowError("test"),
            AuthenticationError("test"),
            RateLimitError("test"),
            MCPError("test"),
            MCPServerError("test"),
            MCPToolError("test"),
            ConfigurationError("test"),
            ValidationError("test"),
        ]
        for exc in exceptions:
            assert isinstance(exc, AiderError), f"{type(exc).__name__} should inherit from AiderError"

    def test_exception_is_base_exception(self):
        """AiderError should be a proper Exception."""
        err = AiderError("test")
        assert isinstance(err, Exception)
        assert isinstance(err, BaseException)


class TestErrorMessages:
    """Test error message formatting."""

    def test_simple_message(self):
        """Test simple error message."""
        err = AiderError("Something went wrong")
        assert str(err) == "Something went wrong"

    def test_message_with_details(self):
        """Test error message with details."""
        err = FileReadError("Failed to read file", details="Permission denied")
        assert "Failed to read file" in str(err)
        assert "Permission denied" in str(err)

    def test_message_without_details(self):
        """Test error message without details only shows message."""
        err = FileReadError("Failed to read file")
        assert str(err) == "Failed to read file"

    def test_full_format_with_details(self):
        """Test full format with details."""
        err = FileReadError("Failed to read", details="Disk full")
        full = err.format_full()
        assert "Failed to read" in full
        assert "Details: Disk full" in full

    def test_full_format_with_cause(self):
        """Test full format with cause."""
        cause = ValueError("Original error")
        err = FileReadError("Failed", cause=cause)
        full = err.format_full()
        assert "Failed" in full
        assert "ValueError" in full
        assert "Original error" in full


class TestErrorWrapping:
    """Test error wrapping functionality."""

    def test_wrap_exception(self):
        """Test wrap_exception helper."""
        original = ValueError("Original")
        wrapped = wrap_exception(original, "Wrapped message", FileReadError)
        
        assert isinstance(wrapped, FileReadError)
        assert wrapped.message == "Wrapped message"
        assert wrapped.cause is original
        assert "Wrapped message" in str(wrapped)

    def test_wrap_with_default_class(self):
        """Test wrap_exception with default AiderError."""
        original = RuntimeError("Runtime problem")
        wrapped = wrap_exception(original, "Something failed")
        
        assert isinstance(wrapped, AiderError)
        assert wrapped.cause is original


class TestOSErrorConversion:
    """Test conversion of OSError to AiderError."""

    def test_file_not_found_error(self):
        """Test ENOENT conversion."""
        with pytest.raises(FileNotFoundError) as exc_info:
            raise_from_os_error("/missing/file", OSError(errno.ENOENT, "No such file"))
        
        assert "not found" in str(exc_info.value).lower()
        assert "/missing/file" in str(exc_info.value)

    def test_permission_denied_error(self):
        """Test EACCES conversion."""
        with pytest.raises(FileAccessError) as exc_info:
            raise_from_os_error("/root/secret", OSError(errno.EACCES, "Permission denied"))
        
        assert "permission denied" in str(exc_info.value).lower()

    def test_generic_os_error(self):
        """Test generic OSError conversion."""
        with pytest.raises(FileOperationError) as exc_info:
            raise_from_os_error("/some/file", OSError(errno.EIO, "I/O error"))
        
        assert "failed" in str(exc_info.value).lower()


class TestErrorHandler:
    """Test the ErrorHandler class."""

    def test_init(self):
        """Test ErrorHandler initialization."""
        io = InputOutput()
        handler = ErrorHandler(io)
        assert handler.io is io

    def test_handle_simple_error(self, capsys):
        """Test handling a simple error."""
        io = InputOutput()
        handler = ErrorHandler(io)
        
        err = FileReadError("Test error")
        handler.handle(err)
        
        captured = capsys.readouterr()
        assert "Test error" in captured.err

    def test_handle_error_with_details(self, capsys):
        """Test handling error with details."""
        io = InputOutput()
        handler = ErrorHandler(io)
        
        err = FileReadError("Failed", details="Disk full")
        handler.handle(err)
        
        captured = capsys.readouterr()
        assert "Failed" in captured.err
        assert "Disk full" in captured.err

    def test_handle_with_cause_traceback(self, capsys):
        """Test handling error with cause traceback."""
        io = InputOutput()
        handler = ErrorHandler(io)
        
        original = ValueError("Original error")
        err = FileReadError("Wrapped", cause=original)
        handler.handle(err, show_traceback=True)
        
        captured = capsys.readouterr()
        assert "Wrapped" in captured.err
        # Traceback should contain ValueError
        assert "ValueError" in captured.err

    def test_handle_unexpected_error_with_traceback(self, capsys):
        """Test handling unexpected error with traceback."""
        io = InputOutput()
        handler = ErrorHandler(io)
        
        err = RuntimeError("Unexpected")
        handler.handle(err, show_traceback=True)
        
        captured = capsys.readouterr()
        assert "Unexpected" in captured.err
        assert "Traceback" in captured.err

    def test_handle_warning(self, capsys):
        """Test handle_warning."""
        io = InputOutput()
        handler = ErrorHandler(io)
        
        handler.handle_warning("Something might be wrong")
        
        captured = capsys.readouterr()
        assert "Something might be wrong" in captured.err

    def test_handle_warning_with_details(self, capsys):
        """Test handle_warning with details."""
        io = InputOutput()
        handler = ErrorHandler(io)
        
        handler.handle_warning("Warning", details="Extra info")
        
        captured = capsys.readouterr()
        assert "Warning" in captured.err
        assert "Extra info" in captured.err

    def test_handle_fatal(self, capsys):
        """Test handle_fatal."""
        io = InputOutput()
        handler = ErrorHandler(io)
        
        err = RuntimeError("Fatal")
        handler.handle_fatal(err)
        
        captured = capsys.readouterr()
        assert "Fatal error" in captured.err
        assert "Fatal" in captured.err


class TestExceptionAttributes:
    """Test exception attributes are set correctly."""

    def test_error_attributes(self):
        """Test that error attributes are accessible."""
        cause = ValueError("cause")
        err = FileReadError("message", details="details", cause=cause)
        
        assert err.message == "message"
        assert err.details == "details"
        assert err.cause is cause

    def test_error_without_optional_attributes(self):
        """Test error without optional attributes."""
        err = FileReadError("message")
        
        assert err.message == "message"
        assert err.details is None
        assert err.cause is None


class TestErrorInheritance:
    """Test specific error inheritance relationships."""

    def test_file_errors_inherit_file_operation(self):
        """All file errors inherit from FileOperationError."""
        file_errors = [
            FileNotFoundError("test"),
            FileReadError("test"),
            FileWriteError("test"),
            FileAccessError("test"),
        ]
        for err in file_errors:
            assert isinstance(err, FileOperationError)

    def test_edit_errors_inherit_edit(self):
        """All edit errors inherit from EditError."""
        edit_errors = [
            SearchReplaceError("test"),
            NoMatchError("test"),
            MultipleMatchesError("test"),
            ParseError("test"),
        ]
        for err in edit_errors:
            assert isinstance(err, EditError)

    def test_tool_errors_inherit_tool(self):
        """All tool errors inherit from ToolError."""
        tool_errors = [
            ToolNotFoundError("test"),
            ToolExecutionError("test"),
            ToolValidationError("test"),
        ]
        for err in tool_errors:
            assert isinstance(err, ToolError)

    def test_llm_errors_inherit_llm(self):
        """All LLM errors inherit from LLMError."""
        llm_errors = [
            APIError("test"),
            APIRetryableError("test"),
            ContextWindowError("test"),
            AuthenticationError("test"),
            RateLimitError("test"),
        ]
        for err in llm_errors:
            assert isinstance(err, LLMError)

    def test_mcp_errors_inherit_mcp(self):
        """All MCP errors inherit from MCPError."""
        mcp_errors = [
            MCPServerError("test"),
            MCPToolError("test"),
        ]
        for err in mcp_errors:
            assert isinstance(err, MCPError)

    def test_rate_limit_inherits_retryable(self):
        """RateLimitError inherits from APIRetryableError."""
        err = RateLimitError("rate limited")
        assert isinstance(err, APIRetryableError)
        assert isinstance(err, LLMError)

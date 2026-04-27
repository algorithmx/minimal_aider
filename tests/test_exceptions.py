"""Tests for the exception hierarchy."""

import errno
import os
import pytest
from aider.exceptions import (
    AiderError,
    FileOperationError,
    FileNotFoundAiderError,
    FileReadError,
    FileWriteError,
    FileAccessError,
    FileAlreadyExistsError,
    SearchReplaceError,
    ToolError,
    raise_from_os_error,
)
from aider.io import InputOutput


class TestExceptionHierarchy:
    """Test the exception class hierarchy."""

    def test_all_exceptions_inherit_from_aider_error(self):
        """All custom exceptions should inherit from AiderError."""
        exceptions = [
            FileOperationError("test"),
            FileNotFoundAiderError("test"),
            FileReadError("test"),
            FileWriteError("test"),
            FileAccessError("test"),
            FileAlreadyExistsError("test"),
            SearchReplaceError("test"),
            ToolError("test"),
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


class TestOSErrorConversion:
    """Test conversion of OSError to AiderError."""

    def test_file_not_found_error(self):
        """Test ENOENT conversion."""
        with pytest.raises(FileNotFoundAiderError) as exc_info:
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
            FileNotFoundAiderError("test"),
            FileReadError("test"),
            FileWriteError("test"),
            FileAccessError("test"),
            FileAlreadyExistsError("test"),
        ]
        for err in file_errors:
            assert isinstance(err, FileOperationError)

    def test_search_replace_directly_inherits_aider_error(self):
        """SearchReplaceError inherits directly from AiderError (not EditError)."""
        err = SearchReplaceError("test")
        assert isinstance(err, AiderError)

    def test_tool_error_inherits_aider_error(self):
        """ToolError inherits directly from AiderError."""
        err = ToolError("test")
        assert isinstance(err, AiderError)

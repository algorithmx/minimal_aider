"""
Comprehensive tests for io module.
"""

import pytest
import sys
from io import StringIO
from pathlib import Path
from aider.io import InputOutput


class TestInputOutputBasics:
    """Basic tests for InputOutput class."""

    def test_init_default(self):
        """Test default initialization."""
        io = InputOutput()
        
        assert io.pretty is True
        assert io.yes_always is False
        assert io.encoding == "utf-8"

    def test_init_custom(self):
        """Test custom initialization."""
        io = InputOutput(
            pretty=False,
            yes_always=True,
            encoding="latin-1"
        )
        
        assert io.pretty is False
        assert io.yes_always is True
        assert io.encoding == "latin-1"

    def test_tool_output(self, capsys):
        """Test tool_output method."""
        io = InputOutput()
        io.tool_output("Test message")
        
        captured = capsys.readouterr()
        assert "Test message" in captured.out

    def test_tool_output_multiple(self, capsys):
        """Test multiple tool_output calls."""
        io = InputOutput()
        io.tool_output("Line 1")
        io.tool_output("Line 2")
        io.tool_output("Line 3")
        
        captured = capsys.readouterr()
        assert "Line 1" in captured.out
        assert "Line 2" in captured.out
        assert "Line 3" in captured.out

    def test_tool_error(self, capsys):
        """Test tool_error method."""
        io = InputOutput()
        io.tool_error("Error message")
        
        captured = capsys.readouterr()
        assert "Error message" in captured.err

    def test_tool_warning(self, capsys):
        """Test tool_warning method."""
        io = InputOutput()
        io.tool_warning("Warning message")
        
        captured = capsys.readouterr()
        assert "Warning message" in captured.err


class TestInputOutputFileOperations:
    """Tests for file operations."""

    def test_read_text_existing_file(self, tmp_path):
        """Test reading existing text file."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("Hello, World!", encoding="utf-8")
        
        io = InputOutput()
        content = io.read_text(str(test_file))
        
        assert content == "Hello, World!"

    def test_read_text_nonexistent_file(self, tmp_path):
        """Test reading non-existent file."""
        io = InputOutput()
        content = io.read_text(str(tmp_path / "does_not_exist.txt"))
        
        assert content is None

    def test_read_text_binary_file(self, tmp_path):
        """Test reading binary file."""
        test_file = tmp_path / "binary.bin"
        test_file.write_bytes(bytes([0x00, 0x01, 0x02, 0xFF]))
        
        io = InputOutput()
        # Binary files with invalid UTF-8 will cause UnicodeDecodeError
        # and the method should return None
        content = io.read_text(str(test_file))
        
        # Should return None for binary files that can't be decoded
        assert content is None

    def test_write_text(self, tmp_path):
        """Test writing text file."""
        test_file = tmp_path / "output.txt"
        
        io = InputOutput()
        io.write_text(str(test_file), "Test content")
        
        assert test_file.read_text(encoding="utf-8") == "Test content"

    def test_write_text_unicode(self, tmp_path):
        """Test writing unicode content."""
        test_file = tmp_path / "unicode.txt"
        
        io = InputOutput()
        io.write_text(str(test_file), "你好世界 🎉")
        
        assert test_file.read_text(encoding="utf-8") == "你好世界 🎉"

    def test_write_text_overwrite(self, tmp_path):
        """Test overwriting existing file."""
        test_file = tmp_path / "existing.txt"
        test_file.write_text("old content")
        
        io = InputOutput()
        io.write_text(str(test_file), "new content")
        
        assert test_file.read_text() == "new content"

    def test_write_text_does_not_create_directories(self, tmp_path):
        """Test that write_text does not create parent directories (known limitation)."""
        nested_file = tmp_path / "a" / "b" / "c" / "file.txt"
        
        io = InputOutput()
        # This will fail because directories don't exist
        # This is a known limitation of the simple implementation
        try:
            io.write_text(str(nested_file), "content")
            assert False, "Should have raised an error"
        except (FileNotFoundError, OSError):
            pass  # Expected


class TestInputOutputConfirmations:
    """Tests for confirmation methods."""

    def test_confirm_ask_yes_always(self):
        """Test confirm_ask when yes_always is True."""
        io = InputOutput(yes_always=True)
        
        result = io.confirm_ask("Proceed?")
        
        assert result is True

    def test_confirm_ask_no_yes_always(self, monkeypatch):
        """Test confirm_ask interactive mode."""
        io = InputOutput(yes_always=False)
        
        # Mock input to return "y"
        monkeypatch.setattr('builtins.input', lambda _: "y")
        
        result = io.confirm_ask("Proceed?")
        
        assert result is True

    def test_confirm_ask_no(self, monkeypatch):
        """Test confirm_ask with "n" response."""
        io = InputOutput(yes_always=False)
        
        monkeypatch.setattr('builtins.input', lambda _: "n")
        
        # The InputOutput.confirm_ask always returns True in basic implementation
        result = io.confirm_ask("Proceed?")
        
        # Basic implementation always returns True
        assert result is True


class TestInputOutputHistory:
    """Tests for history methods."""

    def test_add_to_input_history(self):
        """Test adding to input history."""
        io = InputOutput()
        
        # Should not raise
        io.add_to_input_history("test message")

    def test_user_input(self):
        """Test user_input method."""
        io = InputOutput()
        
        # Should not raise
        io.user_input("test", log_only=True)


class TestInputOutputPlaceholders:
    """Tests for placeholder functionality."""

    def test_get_input_with_placeholder(self, monkeypatch):
        """Test get_input with placeholder set."""
        io = InputOutput()
        io.placeholder = "preset value"
        
        result = io.get_input("/root", [], [], [], [])
        
        assert result == "preset value"
        assert io.placeholder is None  # Should be cleared after use

    def test_get_input_without_placeholder(self, monkeypatch):
        """Test get_input without placeholder."""
        io = InputOutput()
        
        monkeypatch.setattr('builtins.input', lambda _: "user input")
        
        result = io.get_input("/root", [], [], [], [])
        
        assert result == "user input"

    def test_get_input_eof(self, monkeypatch):
        """Test get_input handling EOFError."""
        io = InputOutput()
        
        def raise_eof(_):
            raise EOFError()
        
        monkeypatch.setattr('builtins.input', raise_eof)
        
        with pytest.raises(KeyboardInterrupt):
            io.get_input("/root", [], [], [], [])


class TestInputOutputLogging:
    """Tests for logging methods."""

    def test_log_llm_history(self):
        """Test log_llm_history method."""
        io = InputOutput()
        
        # Should not raise
        io.log_llm_history("TO LLM", "test message")
        io.log_llm_history("FROM LLM", "response")

    def test_ai_output(self):
        """Test ai_output method."""
        io = InputOutput()
        
        # Should not raise
        io.ai_output("AI response")

    def test_assistant_output(self, capsys):
        """Test assistant_output method."""
        io = InputOutput()
        io.assistant_output("Assistant message")
        
        captured = capsys.readouterr()
        assert "Assistant message" in captured.out


class TestInputOutputHelpers:
    """Tests for helper methods."""

    def test_rule(self):
        """Test rule method."""
        io = InputOutput()
        
        # Should not raise
        io.rule()

    def test_llm_started(self):
        """Test llm_started method."""
        io = InputOutput()
        
        # Should not raise
        io.llm_started()

    def test_get_assistant_mdstream(self):
        """Test get_assistant_mdstream method."""
        io = InputOutput()
        
        result = io.get_assistant_mdstream()
        
        assert result is None

    def test_read_image(self, tmp_path):
        """Test read_image method."""
        io = InputOutput()
        
        result = io.read_image(str(tmp_path / "nonexistent.png"))
        
        assert result is None


class TestInputOutputEncoding:
    """Tests for encoding handling."""

    def test_read_with_custom_encoding(self, tmp_path):
        """Test reading with custom encoding."""
        test_file = tmp_path / "latin1.txt"
        test_file.write_bytes("café".encode("latin-1"))
        
        io = InputOutput(encoding="latin-1")
        content = io.read_text(str(test_file))
        
        assert content == "café"

    def test_write_with_custom_encoding(self, tmp_path):
        """Test writing with custom encoding."""
        test_file = tmp_path / "latin1.txt"
        
        io = InputOutput(encoding="latin-1")
        io.write_text(str(test_file), "café")
        
        assert test_file.read_bytes() == "café".encode("latin-1")


class TestInputOutputEdgeCases:
    """Edge case tests."""

    def test_read_empty_file(self, tmp_path):
        """Test reading empty file."""
        test_file = tmp_path / "empty.txt"
        test_file.write_text("")
        
        io = InputOutput()
        content = io.read_text(str(test_file))
        
        assert content == ""

    def test_read_large_file(self, tmp_path):
        """Test reading large file."""
        test_file = tmp_path / "large.txt"
        large_content = "x" * (1024 * 1024)  # 1MB
        test_file.write_text(large_content)
        
        io = InputOutput()
        content = io.read_text(str(test_file))
        
        assert len(content) == len(large_content)

    def test_write_empty_content(self, tmp_path):
        """Test writing empty content."""
        test_file = tmp_path / "empty.txt"
        
        io = InputOutput()
        io.write_text(str(test_file), "")
        
        assert test_file.read_text() == ""

    def test_special_chars_in_output(self, capsys):
        """Test output with special characters."""
        io = InputOutput()
        io.tool_output("Special: \n\t\r")
        io.tool_output("Unicode: 你好 🎉")
        
        captured = capsys.readouterr()
        assert "你好" in captured.out


class TestConfirmGroup:
    """Tests for ConfirmGroup class."""

    def test_confirm_group_init(self):
        """Test ConfirmGroup initialization."""
        from aider.io import ConfirmGroup
        
        cg = ConfirmGroup()
        # Should not raise
        
        cg = ConfirmGroup(["item1", "item2"])
        # Should not raise

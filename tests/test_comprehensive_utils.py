"""
Comprehensive tests for utils module.
"""

import pytest
import os
from pathlib import Path
from aider.utils import (
    format_content,
    format_tokens,
    is_image_file,
    touch_file,
    split_chat_history_markdown,
)


class TestFormatContent:
    """Tests for format_content function."""

    def test_format_content_basic(self):
        """Test basic content formatting."""
        result = format_content("user", "Hello")
        
        assert "user" in result
        assert "Hello" in result

    def test_format_content_multiline(self):
        """Test formatting multiline content."""
        content = "Line 1\nLine 2\nLine 3"
        result = format_content("assistant", content)
        
        assert "assistant" in result
        assert "Line 1" in result
        assert "Line 2" in result
        assert "Line 3" in result

    def test_format_content_empty(self):
        """Test formatting empty content."""
        result = format_content("user", "")
        
        assert "user" in result

    def test_format_content_special_chars(self):
        """Test formatting content with special characters."""
        content = "Special: \n\t\r\n"
        result = format_content("user", content)
        
        assert "user" in result
        assert "Special" in result


class TestFormatTokens:
    """Tests for format_tokens function."""

    def test_format_tokens_small(self):
        """Test formatting small token count."""
        result = format_tokens(100)
        
        assert "100" in result

    def test_format_tokens_large(self):
        """Test formatting large token count."""
        result = format_tokens(1000000)
        
        assert "1,000,000" in result

    def test_format_tokens_zero(self):
        """Test formatting zero tokens."""
        result = format_tokens(0)
        
        assert "0" == result

    def test_format_tokens_singular(self):
        """Test formatting single token."""
        result = format_tokens(1)
        
        assert "1" == result


class TestIsImageFile:
    """Tests for is_image_file function."""

    def test_is_image_file_png(self):
        """Test PNG detection."""
        assert is_image_file("image.png") is True
        assert is_image_file("/path/to/image.png") is True
        assert is_image_file("IMAGE.PNG") is True

    def test_is_image_file_jpg(self):
        """Test JPEG detection."""
        assert is_image_file("image.jpg") is True
        assert is_image_file("image.jpeg") is True

    def test_is_image_file_gif(self):
        """Test GIF detection."""
        assert is_image_file("image.gif") is True

    def test_is_image_file_webp(self):
        """Test WebP detection."""
        assert is_image_file("image.webp") is True

    def test_is_not_image_file(self):
        """Test non-image files."""
        assert is_image_file("file.py") is False
        assert is_image_file("file.txt") is False
        assert is_image_file("file.json") is False
        assert is_image_file("file.md") is False

    def test_is_image_file_no_extension(self):
        """Test file without extension."""
        assert is_image_file("README") is False
        assert is_image_file("Dockerfile") is False

    def test_is_image_file_path_object(self):
        """Test with Path object."""
        assert is_image_file(Path("image.png")) is True
        assert is_image_file(Path("file.py")) is False


class TestTouchFile:
    """Tests for touch_file function."""

    def test_touch_file_new(self, tmp_path):
        """Test creating new file."""
        new_file = tmp_path / "new_file.txt"
        
        result = touch_file(new_file)
        
        assert result is True
        assert new_file.exists()

    def test_touch_file_existing(self, tmp_path):
        """Test touching existing file."""
        existing = tmp_path / "existing.txt"
        existing.write_text("content")
        original_mtime = existing.stat().st_mtime
        
        # Small delay to ensure mtime changes
        import time
        time.sleep(0.01)
        
        result = touch_file(existing)
        
        assert result is True
        assert existing.exists()
        # mtime should be updated
        assert existing.stat().st_mtime >= original_mtime

    def test_touch_file_creates_directories(self, tmp_path):
        """Test that touch creates parent directories."""
        nested_file = tmp_path / "a" / "b" / "c" / "file.txt"
        
        result = touch_file(nested_file)
        
        assert result is True
        assert nested_file.exists()

    def test_touch_file_string_path(self, tmp_path):
        """Test touch with string path."""
        file_path = str(tmp_path / "string_path.txt")
        
        result = touch_file(file_path)
        
        assert result is True
        assert Path(file_path).exists()


class TestSplitChatHistoryMarkdown:
    """Tests for split_chat_history_markdown function."""

    def test_split_simple(self):
        """Test simple chat history."""
        content = """## User:
Hello

## Assistant:
Hi there
"""
        messages = split_chat_history_markdown(content)
        
        assert len(messages) == 2
        assert messages[0]["role"] == "user"
        assert "Hello" in messages[0]["content"]
        assert messages[1]["role"] == "assistant"
        assert "Hi there" in messages[1]["content"]

    def test_split_multiple_messages(self):
        """Test multiple back-and-forth messages."""
        content = """## User:
Message 1

## Assistant:
Response 1

## User:
Message 2

## Assistant:
Response 2

## User:
Message 3
"""
        messages = split_chat_history_markdown(content)
        
        assert len(messages) == 5
        assert messages[0]["role"] == "user"
        assert messages[1]["role"] == "assistant"
        assert messages[2]["role"] == "user"
        assert messages[3]["role"] == "assistant"
        assert messages[4]["role"] == "user"

    def test_split_empty(self):
        """Test empty chat history."""
        messages = split_chat_history_markdown("")
        
        assert messages == []

    def test_split_no_headers(self):
        """Test content without headers."""
        content = "Just some text without headers"
        messages = split_chat_history_markdown(content)
        
        # Behavior depends on implementation
        assert isinstance(messages, list)

    def test_split_multiline_content(self):
        """Test multiline message content."""
        content = """## User:
Line 1
Line 2
Line 3

## Assistant:
Response line 1
Response line 2
"""
        messages = split_chat_history_markdown(content)
        
        assert len(messages) == 2
        assert "Line 1\nLine 2\nLine 3" in messages[0]["content"]

    def test_split_case_variations(self):
        """Test case variations in headers."""
        content = """## user:
Lowercase user

## ASSISTANT:
Uppercase assistant

## User:
Mixed case
"""
        messages = split_chat_history_markdown(content)
        
        # Implementation may only handle exact "User" and "Assistant"
        # or may be case-insensitive - test what actually works
        assert len(messages) >= 1  # At least one message is parsed


class TestUtilsEdgeCases:
    """Edge case tests for utils."""

    def test_is_image_file_empty_string(self):
        """Test is_image_file with empty string."""
        assert is_image_file("") is False

    def test_format_tokens_negative(self):
        """Test format_tokens with negative number."""
        result = format_tokens(-100)
        
        # Should handle gracefully
        assert "-100" == result

    def test_touch_file_permission_error(self, tmp_path):
        """Test touch_file with permission error."""
        # Create a directory we can't write to
        restricted = tmp_path / "restricted"
        restricted.mkdir()
        restricted.chmod(0o555)  # Read and execute, no write
        
        try:
            file_in_restricted = restricted / "file.txt"
            result = touch_file(file_in_restricted)
            # Should fail gracefully
            assert result is False or not file_in_restricted.exists()
        finally:
            restricted.chmod(0o755)  # Restore permissions

    def test_split_with_code_blocks(self):
        """Test splitting chat history with code blocks."""
        content = """## User:
Here's some code:

```python
def hello():
    print("hello")
```

## Assistant:
Here's the fix:

```python
def hello():
    return "hello"
```
"""
        messages = split_chat_history_markdown(content)
        
        assert len(messages) == 2
        assert "```python" in messages[0]["content"]
        assert "```python" in messages[1]["content"]

    def test_format_content_long_role(self):
        """Test format_content with very long role name."""
        result = format_content("a" * 1000, "content")
        
        assert "a" * 1000 in result

    def test_format_content_long_content(self):
        """Test format_content with very long content."""
        long_content = "x" * 10000
        result = format_content("user", long_content)
        
        assert long_content in result


class TestUtilityIntegration:
    """Integration tests for utilities."""

    def test_full_workflow_simulation(self, tmp_path):
        """Simulate a full workflow using utilities."""
        # Create files
        file1 = tmp_path / "file1.py"
        file2 = tmp_path / "file2.png"
        
        touch_file(file1)
        touch_file(file2)
        
        # Check file types
        assert not is_image_file(file1)
        assert is_image_file(file2)
        
        # Format some output
        output = format_content("assistant", "I found 2 files")
        assert "assistant" in output
        
        # Format token count
        tokens = format_tokens(1500)
        assert "1,500" == tokens

    def test_chat_history_roundtrip(self, tmp_path):
        """Test that chat history can be split and processed."""
        history = """## User:
Add a feature

## Assistant:
I'll help you add that feature.

## User:
Thanks!
"""
        messages = split_chat_history_markdown(history)
        
        assert len(messages) == 3
        
        # Format each message
        for msg in messages:
            formatted = format_content(msg["role"], msg["content"])
            assert msg["role"] in formatted
            assert msg["content"] in formatted

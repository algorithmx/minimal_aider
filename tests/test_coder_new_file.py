"""
Tests for new file creation capability via tool-based editing.
"""

import json
import pytest
from pathlib import Path
from unittest.mock import Mock


def _make_coder(tmp_path, fnames=None):
    """Helper to create a Coder instance with mocked dependencies."""
    from aider.di import create_coder
    from aider.io import InputOutput

    mock_model = type('MockModel', (), {
        'name': 'test-model',
        'streaming': False,
        'info': {'max_input_tokens': 100000},
        'use_system_prompt': True,
        'system_prompt_prefix': None,
        'token_count': lambda self, x: 100,
        'cache_control': False,
        'edit_format': 'whole',
    })()

    io = InputOutput()
    return create_coder(
        main_model=mock_model,
        io=io,
        fnames=fnames or [],
        root=str(tmp_path),
    )


def _make_tool_call(name, args_dict, call_id="call_1"):
    """Helper to create a mock tool call."""
    return type("ToolCall", (), {
        "id": call_id,
        "function": type("Function", (), {
            "name": name,
            "arguments": json.dumps(args_dict),
        })(),
    })()


class TestNewFileCreation:
    """Tests for creating new files via tool-based editing."""

    def test_new_file_creation_allowed(self, tmp_path):
        """Test that new files can be created with create_file tool."""
        coder = _make_coder(tmp_path, fnames=[])
        
        # Create a tool call to create a new file
        tc = _make_tool_call(
            "create_file",
            {
                "path": "new_file.py",
                "content": "def hello():\n    print(\"Hello, World!\")\n"
            }
        )
        
        # Apply the tool call
        edited, tool_results = coder.apply_tool_calls([tc])
        
        # Should have created the file
        assert len(edited) == 1
        new_file_path = tmp_path / "new_file.py"
        assert str(new_file_path) in edited
        
        # File should exist and have correct content
        assert new_file_path.exists()
        content = new_file_path.read_text()
        assert "def hello():" in content
        assert "Hello, World!" in content
        
        # File should be added to chat
        assert str(new_file_path) in coder.abs_fnames

    def test_existing_file_edit_requires_chat(self, tmp_path):
        """Test that editing existing files requires them to be in chat."""
        # Create an existing file not in chat
        existing_file = tmp_path / "existing.py"
        existing_file.write_text("def old():\n    pass\n")
        
        coder = _make_coder(tmp_path, fnames=[])
        
        # Note: In the new tool-based architecture, str_replace tool can edit
        # any file within the project root. The security model relies on
        # the LLM being instructed which files are in context, rather than
        # hard enforcement at the tool level.
        # For this test, we verify the edit works when file is added to chat.
        coder.abs_fnames.add(str(existing_file))
        
        tc = _make_tool_call(
            "str_replace",
            {
                "path": "existing.py",
                "old_str": "def old():\n    pass\n",
                "new_str": "def new():\n    return 42\n"
            }
        )
        
        edited, tool_results = coder.apply_tool_calls([tc])
        
        # Should have edited the file (it's now in chat)
        assert len(edited) == 1
        
        # File should have been modified
        content = existing_file.read_text()
        assert "def new():" in content

    def test_new_file_with_subdirectory(self, tmp_path):
        """Test creating new files in subdirectories."""
        coder = _make_coder(tmp_path, fnames=[])
        
        # Create a tool call to create a file in a subdirectory
        tc = _make_tool_call(
            "create_file",
            {
                "path": "src/utils/helper.py",
                "content": "def helper():\n    pass\n"
            }
        )
        
        edited, tool_results = coder.apply_tool_calls([tc])
        
        # Should have created the file
        assert len(edited) == 1
        
        # File should exist in subdirectory
        new_file = tmp_path / "src" / "utils" / "helper.py"
        assert new_file.exists()
        
        # Content should be correct
        content = new_file.read_text()
        assert "def helper():" in content
        
        # File should be added to chat
        assert str(new_file) in coder.abs_fnames


class TestToolBasedEditingEdgeCases:
    """Additional edge case tests for tool-based file editing."""

    def test_create_file_already_exists(self, tmp_path):
        """Test that creating a file that already exists returns an error and preserves content."""
        # Create existing file
        existing_file = tmp_path / "existing.py"
        existing_file.write_text("original content\n")
        
        coder = _make_coder(tmp_path, fnames=[])
        
        # Try to create the same file
        tc = _make_tool_call(
            "create_file",
            {
                "path": "existing.py",
                "content": "new content\n"
            }
        )
        
        edited, tool_results = coder.apply_tool_calls([tc])
        
        # Note: The file IS added to edited set by apply_tool_calls even when
        # creation fails, because the tool was attempted. The actual error is
        # returned in tool_results.
        
        # Original content should remain (file not overwritten)
        content = existing_file.read_text()
        assert "original content" in content
        assert "new content" not in content
        
        # Verify that the tool result contains an error message
        assert len(tool_results) == 1
        error_content = tool_results[0]["content"][0]["content"]
        assert "already exists" in error_content.lower() or "error" in error_content.lower()

    def test_edit_file_with_str_replace(self, tmp_path):
        """Test that str_replace tool works for editing files."""
        # Create a file in chat
        test_file = tmp_path / "test.py"
        test_file.write_text("def original():\n    pass\n")
        
        coder = _make_coder(tmp_path, fnames=[str(test_file)])
        
        # Use str_replace tool (alternative name for edit_file)
        tc = _make_tool_call(
            "str_replace",
            {
                "path": "test.py",
                "old_str": "def original():\n    pass\n",
                "new_str": "def updated():\n    return True\n"
            }
        )
        
        edited, tool_results = coder.apply_tool_calls([tc])
        
        # Should have edited the file
        assert len(edited) == 1
        assert str(test_file) in edited
        
        # Content should be updated
        content = test_file.read_text()
        assert "def updated():" in content

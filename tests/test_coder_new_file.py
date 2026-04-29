"""
Tests for new file creation capability via tool-based editing.
"""

import pytest

from .helpers import _make_coder, _make_tool_call, _apply_tool_calls


class TestNewFileCreation:
    """Tests for creating new files via tool-based editing."""

    def test_new_file_creation_allowed(self, tmp_path):
        """Test that new files can be created with create_file tool."""
        coder = _make_coder(tmp_path, fnames=[])

        tc = _make_tool_call(
            "create_file",
            {
                "path": "new_file.py",
                "content": "def hello():\n    print(\"Hello, World!\")\n"
            }
        )

        edited, tool_results = _apply_tool_calls(coder, [tc])

        assert len(edited) == 1
        new_file_path = tmp_path / "new_file.py"
        assert str(new_file_path) in edited

        assert new_file_path.exists()
        content = new_file_path.read_text()
        assert "def hello():" in content
        assert "Hello, World!" in content

        assert str(new_file_path) in coder.file_manager.abs_fnames

    def test_existing_file_edit_requires_chat(self, tmp_path):
        """Test that editing existing files requires them to be in chat."""
        existing_file = tmp_path / "existing.py"
        existing_file.write_text("def old():\n    pass\n")

        coder = _make_coder(tmp_path, fnames=[])
        coder.file_manager.abs_fnames.add(str(existing_file))

        tc = _make_tool_call(
            "str_replace",
            {
                "path": "existing.py",
                "old_str": "def old():\n    pass\n",
                "new_str": "def new():\n    return 42\n"
            }
        )

        edited, tool_results = _apply_tool_calls(coder, [tc])

        assert len(edited) == 1
        content = existing_file.read_text()
        assert "def new():" in content

    def test_new_file_with_subdirectory(self, tmp_path):
        """Test creating new files in subdirectories."""
        coder = _make_coder(tmp_path, fnames=[])

        tc = _make_tool_call(
            "create_file",
            {
                "path": "src/utils/helper.py",
                "content": "def helper():\n    pass\n"
            }
        )

        edited, tool_results = _apply_tool_calls(coder, [tc])

        assert len(edited) == 1
        new_file = tmp_path / "src" / "utils" / "helper.py"
        assert new_file.exists()

        content = new_file.read_text()
        assert "def helper():" in content

        assert str(new_file) in coder.file_manager.abs_fnames


class TestToolBasedEditingEdgeCases:
    """Additional edge case tests for tool-based file editing."""

    def test_create_file_already_exists(self, tmp_path):
        """Test that creating a file that already exists returns an error."""
        existing_file = tmp_path / "existing.py"
        existing_file.write_text("original content\n")

        coder = _make_coder(tmp_path, fnames=[])

        tc = _make_tool_call(
            "create_file",
            {
                "path": "existing.py",
                "content": "new content\n"
            }
        )

        edited, tool_results = _apply_tool_calls(coder, [tc])

        # Original content should remain
        content = existing_file.read_text()
        assert "original content" in content
        assert "new content" not in content

        # Verify that the tool result contains an error message
        assert len(tool_results) == 1
        error_content = tool_results[0]["content"][0]["content"]
        assert "already exists" in error_content.lower() or "error" in error_content.lower()

    def test_edit_file_with_str_replace(self, tmp_path):
        """Test that str_replace tool works for editing files."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def original():\n    pass\n")

        coder = _make_coder(tmp_path, fnames=[str(test_file)])

        tc = _make_tool_call(
            "str_replace",
            {
                "path": "test.py",
                "old_str": "def original():\n    pass\n",
                "new_str": "def updated():\n    return True\n"
            }
        )

        edited, tool_results = _apply_tool_calls(coder, [tc])

        assert len(edited) == 1
        assert str(test_file) in edited

        content = test_file.read_text()
        assert "def updated():" in content

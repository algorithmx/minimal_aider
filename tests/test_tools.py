"""
Tests for tool-based file editing via ToolProcessor pipeline.
"""

import pytest

from .helpers import _make_coder, _make_tool_call, _apply_tool_calls


class TestStrReplace:
    """Tests for str_replace tool execution."""

    def test_edit_file_success(self, tmp_path):
        """Test successful file edit via tool."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def old():\n    pass\n")

        coder = _make_coder(tmp_path)
        coder.abs_fnames.add(str(test_file))

        tc = _make_tool_call("str_replace", {
            "path": "test.py",
            "old_str": "def old():\n    pass",
            "new_str": "def new():\n    return 42",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        assert len(edited) == 1
        assert "def new():" in test_file.read_text()
        content = tool_results[0]["content"][0]["content"]
        assert "Successfully edited" in content

    def test_edit_file_no_match(self, tmp_path):
        """Test file edit when search doesn't match."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def foo():\n    pass\n")

        coder = _make_coder(tmp_path)
        coder.abs_fnames.add(str(test_file))

        tc = _make_tool_call("str_replace", {
            "path": "test.py",
            "old_str": "def nonexistent():",
            "new_str": "def new():",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        # Should fail — error in tool result
        content = tool_results[0]["content"][0]["content"]
        assert "did not match" in content.lower()


class TestCreateFile:
    """Tests for create_file tool execution."""

    def test_create_file(self, tmp_path):
        """Test creating new file via tool."""
        coder = _make_coder(tmp_path)

        tc = _make_tool_call("create_file", {
            "path": "new_file.py",
            "content": "def hello():\n    print('hello')\n",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        new_file = tmp_path / "new_file.py"
        assert new_file.exists()
        assert "def hello():" in new_file.read_text()
        content = tool_results[0]["content"][0]["content"]
        assert "Successfully created" in content

    def test_create_file_already_exists(self, tmp_path):
        """Test creating file when it already exists."""
        test_file = tmp_path / "existing.py"
        test_file.write_text("existing content")

        coder = _make_coder(tmp_path)

        tc = _make_tool_call("create_file", {
            "path": "existing.py",
            "content": "new content",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        content = tool_results[0]["content"][0]["content"]
        assert "already exists" in content.lower()


class TestDeleteFile:
    """Tests for delete_file tool execution."""

    def test_delete_file(self, tmp_path):
        """Test deleting file via tool."""
        test_file = tmp_path / "to_delete.py"
        test_file.write_text("content")

        coder = _make_coder(tmp_path)

        tc = _make_tool_call("delete_file", {"path": "to_delete.py"})

        edited, tool_results = _apply_tool_calls(coder, [tc])

        assert not test_file.exists()
        content = tool_results[0]["content"][0]["content"]
        assert "Successfully deleted" in content


class TestRenameFile:
    """Tests for rename_file tool execution."""

    def test_rename_file(self, tmp_path):
        """Test renaming file via tool."""
        test_file = tmp_path / "old_name.py"
        test_file.write_text("content")

        coder = _make_coder(tmp_path)

        tc = _make_tool_call("rename_file", {
            "old_path": "old_name.py",
            "new_path": "new_name.py",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        assert not test_file.exists()
        assert (tmp_path / "new_name.py").exists()
        content = tool_results[0]["content"][0]["content"]
        assert "Successfully renamed" in content


class TestReadFile:
    """Tests for read_file tool execution."""

    def test_read_file_success(self, tmp_path):
        """Test reading file via tool."""
        test_file = tmp_path / "test.py"
        test_content = "def hello():\n    print('world')\n"
        test_file.write_text(test_content)

        coder = _make_coder(tmp_path)
        coder.allowed_fnames.add(str(test_file))

        tc = _make_tool_call("read_file", {"path": "test.py"})

        edited, tool_results = _apply_tool_calls(coder, [tc])

        content = tool_results[0]["content"][0]["content"]
        assert test_content in content

    def test_read_file_not_found(self, tmp_path):
        """Test reading non-existent file."""
        coder = _make_coder(tmp_path)
        coder.allowed_fnames.add(str(tmp_path / "nonexistent.py"))

        tc = _make_tool_call("read_file", {"path": "nonexistent.py"})

        edited, tool_results = _apply_tool_calls(coder, [tc])

        content = tool_results[0]["content"][0]["content"]
        assert "does not exist" in content

    def test_read_file_outside_root(self, tmp_path):
        """Test reading file outside root directory."""
        coder = _make_coder(tmp_path)

        tc = _make_tool_call("read_file", {"path": "../../../etc/passwd"})

        edited, tool_results = _apply_tool_calls(coder, [tc])

        content = tool_results[0]["content"][0]["content"]
        assert "Access denied" in content


class TestFileEditingTools:
    """Tests for get_file_editing_tools() schema definitions."""

    def test_tool_schemas_valid(self):
        """Test that all tool schemas are valid JSON schema."""
        from aider.tools import get_file_editing_tools
        import jsonschema

        for tool in get_file_editing_tools():
            jsonschema.Draft7Validator.check_schema(tool["input_schema"])

    def test_required_fields_present(self):
        """Test that all tools have required fields."""
        from aider.tools import get_file_editing_tools

        for tool in get_file_editing_tools():
            assert "name" in tool
            assert "description" in tool
            assert "input_schema" in tool
            assert "type" in tool["input_schema"]
            assert tool["input_schema"]["type"] == "object"
            assert "properties" in tool["input_schema"]
            assert "required" in tool["input_schema"]

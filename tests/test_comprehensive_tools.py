"""
Comprehensive tests for Anthropic SDK tools module.
"""

import pytest
import json
from pathlib import Path
from unittest.mock import Mock, MagicMock, patch
import jsonschema

from aider.tools import (
    get_file_editing_tools,
    ToolExecutor,
    FileEdit,
    FileCreate,
    FileDelete,
    convert_tool_calls_to_messages,
)
from aider.backup import BackupManager
from aider.io import InputOutput


class TestToolDefinitions:
    """Tests for tool schema definitions."""

    def test_all_tools_have_required_fields(self):
        """Test that all tools have required schema fields."""
        required_fields = ["name", "description", "input_schema"]
        
        for tool in get_file_editing_tools():
            for field in required_fields:
                assert field in tool, f"Tool missing {field}"

    def test_tool_schemas_are_valid_jsonschema(self):
        """Test that all tool schemas are valid JSON Schema."""
        for tool in get_file_editing_tools():
            try:
                jsonschema.Draft7Validator.check_schema(tool["input_schema"])
            except jsonschema.SchemaError as e:
                pytest.fail(f"Invalid schema for {tool['name']}: {e}")

    def test_tool_input_schemas_are_objects(self):
        """Test that all tool input schemas are type object."""
        for tool in get_file_editing_tools():
            assert tool["input_schema"]["type"] == "object"
            assert "properties" in tool["input_schema"]
            assert "required" in tool["input_schema"]

    def test_edit_file_tool_structure(self):
        """Test str_replace tool specific structure."""
        edit_tool = next(t for t in get_file_editing_tools() if t["name"] == "str_replace")
        
        assert "path" in edit_tool["input_schema"]["properties"]
        assert "old_str" in edit_tool["input_schema"]["properties"]
        assert "new_str" in edit_tool["input_schema"]["properties"]
        assert "path" in edit_tool["input_schema"]["required"]
        assert "old_str" in edit_tool["input_schema"]["required"]
        assert "new_str" in edit_tool["input_schema"]["required"]

    def test_create_file_tool_structure(self):
        """Test create_file tool specific structure."""
        create_tool = next(t for t in get_file_editing_tools() if t["name"] == "create_file")
        
        assert "path" in create_tool["input_schema"]["properties"]
        assert "content" in create_tool["input_schema"]["properties"]
        assert "path" in create_tool["input_schema"]["required"]
        assert "content" in create_tool["input_schema"]["required"]

    def test_delete_file_tool_structure(self):
        """Test delete_file tool specific structure."""
        delete_tool = next(t for t in get_file_editing_tools() if t["name"] == "delete_file")
        
        assert "path" in delete_tool["input_schema"]["properties"]
        assert "path" in delete_tool["input_schema"]["required"]

    def test_rename_file_tool_structure(self):
        """Test rename_file tool specific structure."""
        rename_tool = next(t for t in get_file_editing_tools() if t["name"] == "rename_file")
        
        assert "old_path" in rename_tool["input_schema"]["properties"]
        assert "new_path" in rename_tool["input_schema"]["properties"]
        assert "old_path" in rename_tool["input_schema"]["required"]
        assert "new_path" in rename_tool["input_schema"]["required"]


class TestToolExecutorEditFile:
    """Comprehensive tests for edit_file tool execution."""

    def test_edit_file_success(self, tmp_path):
        """Test successful file edit."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def old():\n    pass\n")
        
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "str_replace"
        tool_call.input = {
            "path": "test.py",
            "old_str": "def old():\n    pass",
            "new_str": "def new():\n    return 42"
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Successfully edited" in result
        assert "def new():" in test_file.read_text()

    def test_edit_file_not_found(self, tmp_path):
        """Test editing non-existent file."""
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "str_replace"
        tool_call.input = {
            "path": "nonexistent.py",
            "old_str": "old",
            "new_str": "new"
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Error:" in result
        assert "does not exist" in result.lower()

    def test_edit_file_no_match(self, tmp_path):
        """Test edit when search doesn't match."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def foo():\n    pass\n")
        
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "str_replace"
        tool_call.input = {
            "path": "test.py",
            "old_str": "def nonexistent():",
            "new_str": "def new():"
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Error:" in result
        assert "did not match" in result.lower()

    def test_edit_file_empty_search_appends(self, tmp_path):
        """Test edit with empty search appends to file."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def existing():\n    pass\n")
        
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "str_replace"
        tool_call.input = {
            "path": "test.py",
            "old_str": "",
            "new_str": "\ndef new():\n    pass\n"
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Successfully edited" in result
        content = test_file.read_text()
        assert "def existing():" in content
        assert "def new():" in content

    def test_edit_file_multiline(self, tmp_path):
        """Test editing multiple lines."""
        test_file = tmp_path / "test.py"
        test_file.write_text("""
def func1():
    pass

def func2():
    old_code()

def func3():
    pass
""")
        
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "str_replace"
        tool_call.input = {
            "path": "test.py",
            "old_str": "def func2():\n    old_code()",
            "new_str": "def func2():\n    new_code()"
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Successfully edited" in result
        content = test_file.read_text()
        assert "def func1():" in content
        assert "new_code()" in content
        assert "def func3():" in content

    def test_edit_file_preserves_whitespace(self, tmp_path):
        """Test that edit preserves file whitespace."""
        test_file = tmp_path / "test.py"
        test_file.write_text("    indented\n        more_indented\n")
        
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "str_replace"
        tool_call.input = {
            "path": "test.py",
            "old_str": "    indented",
            "new_str": "    replaced"
        }
        
        result = executor._execute_single_tool(tool_call)
        
        content = test_file.read_text()
        assert "    replaced" in content
        assert "        more_indented" in content


class TestToolExecutorCreateFile:
    """Comprehensive tests for create_file tool execution."""

    def test_create_file_success(self, tmp_path):
        """Test successful file creation."""
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "create_file"
        tool_call.input = {
            "path": "new_file.py",
            "content": "def hello():\n    print('hello')\n"
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Successfully created" in result
        new_file = tmp_path / "new_file.py"
        assert new_file.exists()
        assert "def hello():" in new_file.read_text()

    def test_create_file_already_exists(self, tmp_path):
        """Test creating file that already exists."""
        existing = tmp_path / "existing.py"
        existing.write_text("content")
        
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "create_file"
        tool_call.input = {
            "path": "existing.py",
            "content": "new content"
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Error:" in result
        assert "already exists" in result.lower()
        assert existing.read_text() == "content"  # Unchanged

    def test_create_file_in_subdirectory(self, tmp_path):
        """Test creating file in subdirectory."""
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "create_file"
        tool_call.input = {
            "path": "src/utils/helpers.py",
            "content": "def helper():\n    pass\n"
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Successfully created" in result
        new_file = tmp_path / "src" / "utils" / "helpers.py"
        assert new_file.exists()

    def test_create_empty_file(self, tmp_path):
        """Test creating empty file."""
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "create_file"
        tool_call.input = {
            "path": "empty.py",
            "content": ""
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Successfully created" in result
        new_file = tmp_path / "empty.py"
        assert new_file.exists()
        assert new_file.read_text() == ""

    def test_create_file_with_special_chars(self, tmp_path):
        """Test creating file with special characters in content."""
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "create_file"
        tool_call.input = {
            "path": "special.py",
            "content": "regex = r'\\d+\nunicode = '你好🎉'\n"
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Successfully created" in result


class TestToolExecutorDeleteFile:
    """Comprehensive tests for delete_file tool execution."""

    def test_delete_file_success(self, tmp_path):
        """Test successful file deletion."""
        test_file = tmp_path / "to_delete.py"
        test_file.write_text("content")
        
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "delete_file"
        tool_call.input = {"path": "to_delete.py"}
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Successfully deleted" in result
        assert not test_file.exists()

    def test_delete_file_not_found(self, tmp_path):
        """Test deleting non-existent file."""
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "delete_file"
        tool_call.input = {"path": "nonexistent.py"}
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Error:" in result
        assert "does not exist" in result.lower()

    def test_delete_file_creates_backup(self, tmp_path):
        """Test that deleted file is backed up."""
        test_file = tmp_path / "to_delete.py"
        test_file.write_text("important content")
        
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "delete_file"
        tool_call.input = {"path": "to_delete.py"}
        
        executor._execute_single_tool(tool_call)
        
        # Should be able to undo
        assert bm.can_undo(str(test_file))


class TestToolExecutorRenameFile:
    """Comprehensive tests for rename_file tool execution."""

    def test_rename_file_success(self, tmp_path):
        """Test successful file rename."""
        old_file = tmp_path / "old.py"
        old_file.write_text("content")
        
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "rename_file"
        tool_call.input = {
            "old_path": "old.py",
            "new_path": "new.py"
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Successfully renamed" in result
        assert not old_file.exists()
        assert (tmp_path / "new.py").exists()
        assert (tmp_path / "new.py").read_text() == "content"

    def test_rename_file_source_not_found(self, tmp_path):
        """Test renaming non-existent file."""
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "rename_file"
        tool_call.input = {
            "old_path": "nonexistent.py",
            "new_path": "new.py"
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Error:" in result
        assert "does not exist" in result.lower()

    def test_rename_file_destination_exists(self, tmp_path):
        """Test renaming when destination exists."""
        old_file = tmp_path / "old.py"
        old_file.write_text("old content")
        new_file = tmp_path / "new.py"
        new_file.write_text("existing content")
        
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "rename_file"
        tool_call.input = {
            "old_path": "old.py",
            "new_path": "new.py"
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Error:" in result
        assert "already exists" in result.lower()

    def test_rename_to_subdirectory(self, tmp_path):
        """Test moving file to subdirectory."""
        old_file = tmp_path / "file.py"
        old_file.write_text("content")
        (tmp_path / "subdir").mkdir()
        
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "rename_file"
        tool_call.input = {
            "old_path": "file.py",
            "new_path": "subdir/file.py"
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Successfully renamed" in result
        assert (tmp_path / "subdir" / "file.py").exists()


class TestToolExecutorMultiple:
    """Tests for executing multiple tools."""

    def test_execute_multiple_tool_calls(self, tmp_path):
        """Test executing multiple tool calls in sequence."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def old():\n    pass\n")
        
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_calls = [
            Mock(name="tc1", id="call_1", name_="str_replace", input={
                "path": "test.py",
                "old_str": "def old():\n    pass",
                "new_str": "def intermediate():\n    pass"
            }),
            Mock(name="tc2", id="call_2", name_="str_replace", input={
                "path": "test.py",
                "old_str": "def intermediate():\n    pass",
                "new_str": "def final():\n    return 42"
            }),
        ]
        
        # Fix mock name attribute
        for tc in tool_calls:
            tc.name = tc.name_
        
        results = executor.execute_tool_calls(tool_calls)
        
        assert len(results) == 2
        # New format: tool results are user messages with content blocks
        assert results[0]["role"] == "user"
        assert results[1]["role"] == "user"
        assert results[0]["content"][0]["type"] == "tool_result"
        assert results[1]["content"][0]["type"] == "tool_result"
        assert "Successfully edited" in results[0]["content"][0]["content"]
        assert "Successfully edited" in results[1]["content"][0]["content"]

    def test_mixed_tool_calls(self, tmp_path):
        """Test mix of create, edit, and delete."""
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_calls = [
            Mock(id="call_1", name="create_file", input={
                "path": "temp.py",
                "content": "def temp():\n    pass\n"
            }),
            Mock(id="call_2", name="str_replace", input={
                "path": "temp.py",
                "old_str": "def temp():\n    pass",
                "new_str": "def modified():\n    return 42"
            }),
            Mock(id="call_3", name="delete_file", input={
                "path": "temp.py"
            }),
        ]
        
        results = executor.execute_tool_calls(tool_calls)
        
        assert len(results) == 3
        # File should be created then deleted
        assert not (tmp_path / "temp.py").exists()


class TestConvertToolCalls:
    """Tests for convert_tool_calls_to_messages."""

    def test_single_tool_call(self):
        """Test converting single tool call."""
        tool_call = Mock()
        tool_call.id = "call_1"
        tool_call.name = "str_replace"
        tool_call.input = {"path": "test.py", "old_str": "old", "new_str": "new"}
        
        messages = convert_tool_calls_to_messages([tool_call])
        
        assert len(messages) == 1
        assert messages[0]["role"] == "assistant"
        assert messages[0]["content"][0]["type"] == "tool_use"
        assert messages[0]["content"][0]["id"] == "call_1"

    def test_multiple_tool_calls(self):
        """Test converting multiple tool calls."""
        tool_calls = [
            Mock(id="call_1", name="create_file", input={"path": "a.py", "content": ""}),
            Mock(id="call_2", name="str_replace", input={"path": "b.py", "old_str": "", "new_str": ""}),
            Mock(id="call_3", name="delete_file", input={"path": "c.py"}),
        ]
        
        messages = convert_tool_calls_to_messages(tool_calls)
        
        assert len(messages) == 1
        assert len(messages[0]["content"]) == 3


class TestToolExecutorErrors:
    """Tests for error handling in tool execution."""

    def test_unknown_tool(self, tmp_path):
        """Test handling of unknown tool."""
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "unknown_tool"
        tool_call.input = {}
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Error:" in result
        assert "Unknown tool" in result

    def test_missing_required_field(self, tmp_path):
        """Test handling missing required field."""
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "str_replace"
        tool_call.input = {
            "path": "test.py"
            # Missing "old_str" and "new_str"
        }
        
        # Should handle gracefully (may error or use defaults)
        result = executor._execute_single_tool(tool_call)
        
        assert isinstance(result, str)

    def test_exception_during_execution(self, tmp_path):
        """Test handling of exception during tool execution."""
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "str_replace"
        tool_call.input = {
            "path": "/nonexistent/path/file.py",  # Invalid path
            "old_str": "old",
            "new_str": "new"
        }
        
        result = executor._execute_single_tool(tool_call)
        
        # Should return error message
        assert "Error" in result or "does not exist" in result


class TestDataClasses:
    """Tests for dataclass helpers."""

    def test_file_edit_to_dict(self):
        """Test FileEdit to_dict conversion."""
        edit = FileEdit(path="test.py", old_str="old", new_str="new")
        
        d = edit.to_dict()
        
        assert d["path"] == "test.py"
        assert d["old_str"] == "old"
        assert d["new_str"] == "new"

    def test_file_create_to_dict(self):
        """Test FileCreate to_dict conversion."""
        create = FileCreate(path="new.py", content="code")
        
        d = create.to_dict()
        
        assert d["path"] == "new.py"
        assert d["content"] == "code"

    def test_file_delete_to_dict(self):
        """Test FileDelete to_dict conversion."""
        delete = FileDelete(path="old.py")
        
        d = delete.to_dict()
        
        assert d["path"] == "old.py"


class TestEdgeCases:
    """Edge case tests."""

    def test_path_traversal_attempt(self, tmp_path):
        """Test handling of path traversal in path."""
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        # This tests that paths are resolved correctly
        # Actual path traversal protection depends on the abs_root_path implementation
        tool_call = Mock()
        tool_call.name = "create_file"
        tool_call.input = {
            "path": "../outside.txt",
            "content": "test"
        }
        
        # Should either succeed (within root) or fail gracefully
        result = executor._execute_single_tool(tool_call)
        assert isinstance(result, str)

    def test_unicode_in_paths(self, tmp_path):
        """Test handling of unicode in file paths."""
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        tool_call = Mock()
        tool_call.name = "create_file"
        tool_call.input = {
            "path": "文件_🎉.py",
            "content": "# Unicode filename"
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Successfully created" in result

    def test_very_long_content(self, tmp_path):
        """Test handling of very long content."""
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        long_content = "x" * (1024 * 1024)  # 1MB
        
        tool_call = Mock()
        tool_call.name = "create_file"
        tool_call.input = {
            "path": "large.py",
            "content": long_content
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Successfully created" in result
        assert (tmp_path / "large.py").read_text() == long_content

    def test_special_chars_in_content(self, tmp_path):
        """Test handling of special characters in content."""
        io = InputOutput()
        bm = BackupManager()
        executor = ToolExecutor(io, bm, str(tmp_path))
        
        special_content = '''Special chars: \n\t\r
Quotes: "single" and 'double'
Backslash: \\
Unicode: 你好
Emoji: 🎉
Null: \x00
'''
        
        tool_call = Mock()
        tool_call.name = "create_file"
        tool_call.input = {
            "path": "special.py",
            "content": special_content
        }
        
        result = executor._execute_single_tool(tool_call)
        
        assert "Successfully created" in result

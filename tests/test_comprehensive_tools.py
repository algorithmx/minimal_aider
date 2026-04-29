"""
Comprehensive tests for tool-based file editing via ToolRuntime pipeline.
"""

import pytest
import jsonschema

from aider.tools import get_file_editing_tools
from .helpers import _make_coder, _make_tool_call, _apply_tool_calls


# ---------------------------------------------------------------------------
# Schema tests (unchanged — tools.py still exports schemas)
# ---------------------------------------------------------------------------

class TestToolDefinitions:
    """Tests for tool schema definitions."""

    def test_all_tools_have_required_fields(self):
        required_fields = ["name", "description", "input_schema"]
        for tool in get_file_editing_tools():
            for field in required_fields:
                assert field in tool, f"Tool missing {field}"

    def test_tool_schemas_are_valid_jsonschema(self):
        for tool in get_file_editing_tools():
            try:
                jsonschema.Draft7Validator.check_schema(tool["input_schema"])
            except jsonschema.SchemaError as e:
                pytest.fail(f"Invalid schema for {tool['name']}: {e}")

    def test_tool_input_schemas_are_objects(self):
        for tool in get_file_editing_tools():
            assert tool["input_schema"]["type"] == "object"
            assert "properties" in tool["input_schema"]
            assert "required" in tool["input_schema"]

    def test_edit_file_tool_structure(self):
        edit_tool = next(t for t in get_file_editing_tools() if t["name"] == "str_replace")
        assert "path" in edit_tool["input_schema"]["properties"]
        assert "old_str" in edit_tool["input_schema"]["properties"]
        assert "new_str" in edit_tool["input_schema"]["properties"]

    def test_create_file_tool_structure(self):
        create_tool = next(t for t in get_file_editing_tools() if t["name"] == "create_file")
        assert "path" in create_tool["input_schema"]["properties"]
        assert "content" in create_tool["input_schema"]["properties"]

    def test_delete_file_tool_structure(self):
        delete_tool = next(t for t in get_file_editing_tools() if t["name"] == "delete_file")
        assert "path" in delete_tool["input_schema"]["properties"]

    def test_rename_file_tool_structure(self):
        rename_tool = next(t for t in get_file_editing_tools() if t["name"] == "rename_file")
        assert "old_path" in rename_tool["input_schema"]["properties"]
        assert "new_path" in rename_tool["input_schema"]["properties"]


# ---------------------------------------------------------------------------
# Execution tests via pipeline
# ---------------------------------------------------------------------------

class TestStrReplaceExecution:
    """Comprehensive tests for str_replace tool execution."""

    def test_edit_file_success(self, tmp_path):
        test_file = tmp_path / "test.py"
        test_file.write_text("def old():\n    pass\n")

        coder = _make_coder(tmp_path)
        coder.file_manager.abs_fnames.add(str(test_file))

        tc = _make_tool_call("str_replace", {
            "path": "test.py",
            "old_str": "def old():\n    pass",
            "new_str": "def new():\n    return 42",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        assert str(test_file) in edited
        assert "def new():" in test_file.read_text()
        assert "Successfully edited" in tool_results[0]["content"][0]["content"]

    def test_edit_file_not_found(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.file_manager.abs_fnames.add(str(tmp_path / "nonexistent.py"))

        tc = _make_tool_call("str_replace", {
            "path": "nonexistent.py",
            "old_str": "old",
            "new_str": "new",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        content = tool_results[0]["content"][0]["content"]
        assert "does not exist" in content.lower()

    def test_edit_file_no_match(self, tmp_path):
        test_file = tmp_path / "test.py"
        test_file.write_text("def foo():\n    pass\n")

        coder = _make_coder(tmp_path)
        coder.file_manager.abs_fnames.add(str(test_file))

        tc = _make_tool_call("str_replace", {
            "path": "test.py",
            "old_str": "def nonexistent():",
            "new_str": "def new():",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        content = tool_results[0]["content"][0]["content"]
        assert "did not match" in content.lower()

    def test_edit_file_empty_search_appends(self, tmp_path):
        test_file = tmp_path / "test.py"
        test_file.write_text("def existing():\n    pass\n")

        coder = _make_coder(tmp_path)
        coder.file_manager.abs_fnames.add(str(test_file))

        tc = _make_tool_call("str_replace", {
            "path": "test.py",
            "old_str": "",
            "new_str": "\ndef new():\n    pass\n",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        content = test_file.read_text()
        assert "def existing():" in content
        assert "def new():" in content

    def test_edit_file_multiline(self, tmp_path):
        test_file = tmp_path / "test.py"
        test_file.write_text("""
def func1():
    pass

def func2():
    old_code()

def func3():
    pass
""")

        coder = _make_coder(tmp_path)
        coder.file_manager.abs_fnames.add(str(test_file))

        tc = _make_tool_call("str_replace", {
            "path": "test.py",
            "old_str": "def func2():\n    old_code()",
            "new_str": "def func2():\n    new_code()",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        content = test_file.read_text()
        assert "def func1():" in content
        assert "new_code()" in content
        assert "def func3():" in content

    def test_edit_file_preserves_whitespace(self, tmp_path):
        test_file = tmp_path / "test.py"
        test_file.write_text("    indented\n        more_indented\n")

        coder = _make_coder(tmp_path)
        coder.file_manager.abs_fnames.add(str(test_file))

        tc = _make_tool_call("str_replace", {
            "path": "test.py",
            "old_str": "    indented",
            "new_str": "    replaced",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        content = test_file.read_text()
        assert "    replaced" in content
        assert "        more_indented" in content


class TestCreateFileExecution:
    """Comprehensive tests for create_file tool execution."""

    def test_create_file_success(self, tmp_path):
        coder = _make_coder(tmp_path)

        tc = _make_tool_call("create_file", {
            "path": "new_file.py",
            "content": "def hello():\n    print('hello')\n",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        new_file = tmp_path / "new_file.py"
        assert new_file.exists()
        assert "def hello():" in new_file.read_text()

    def test_create_file_already_exists(self, tmp_path):
        existing = tmp_path / "existing.py"
        existing.write_text("content")

        coder = _make_coder(tmp_path)

        tc = _make_tool_call("create_file", {
            "path": "existing.py",
            "content": "new content",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        content = tool_results[0]["content"][0]["content"]
        assert "already exists" in content.lower()
        assert existing.read_text() == "content"

    def test_create_file_in_subdirectory(self, tmp_path):
        coder = _make_coder(tmp_path)

        tc = _make_tool_call("create_file", {
            "path": "src/utils/helpers.py",
            "content": "def helper():\n    pass\n",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        new_file = tmp_path / "src" / "utils" / "helpers.py"
        assert new_file.exists()

    def test_create_empty_file(self, tmp_path):
        coder = _make_coder(tmp_path)

        tc = _make_tool_call("create_file", {
            "path": "empty.py",
            "content": "",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        new_file = tmp_path / "empty.py"
        assert new_file.exists()
        assert new_file.read_text() == ""

    def test_create_file_with_special_chars(self, tmp_path):
        coder = _make_coder(tmp_path)

        tc = _make_tool_call("create_file", {
            "path": "special.py",
            "content": "regex = r'\\d+\nunicode = '你好🎉'\n",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        assert (tmp_path / "special.py").exists()


class TestDeleteFileExecution:
    """Comprehensive tests for delete_file tool execution."""

    def test_delete_file_success(self, tmp_path):
        test_file = tmp_path / "to_delete.py"
        test_file.write_text("content")

        coder = _make_coder(tmp_path)

        tc = _make_tool_call("delete_file", {"path": "to_delete.py"})

        edited, tool_results = _apply_tool_calls(coder, [tc])

        assert not test_file.exists()

    def test_delete_file_not_found(self, tmp_path):
        coder = _make_coder(tmp_path)

        tc = _make_tool_call("delete_file", {"path": "nonexistent.py"})

        edited, tool_results = _apply_tool_calls(coder, [tc])

        content = tool_results[0]["content"][0]["content"]
        assert "does not exist" in content.lower()

    def test_delete_file_creates_backup(self, tmp_path):
        test_file = tmp_path / "to_delete.py"
        test_file.write_text("important content")

        coder = _make_coder(tmp_path)

        tc = _make_tool_call("delete_file", {"path": "to_delete.py"})

        _apply_tool_calls(coder, [tc])

        assert coder.tool_runtime.edit_applier.backup_manager.can_undo(str(test_file))


class TestRenameFileExecution:
    """Comprehensive tests for rename_file tool execution."""

    def test_rename_file_success(self, tmp_path):
        old_file = tmp_path / "old.py"
        old_file.write_text("content")

        coder = _make_coder(tmp_path)

        tc = _make_tool_call("rename_file", {
            "old_path": "old.py",
            "new_path": "new.py",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        assert not old_file.exists()
        assert (tmp_path / "new.py").exists()
        assert (tmp_path / "new.py").read_text() == "content"

    def test_rename_file_source_not_found(self, tmp_path):
        coder = _make_coder(tmp_path)

        tc = _make_tool_call("rename_file", {
            "old_path": "nonexistent.py",
            "new_path": "new.py",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        content = tool_results[0]["content"][0]["content"]
        assert "does not exist" in content.lower()

    def test_rename_file_destination_exists(self, tmp_path):
        old_file = tmp_path / "old.py"
        old_file.write_text("old content")
        new_file = tmp_path / "new.py"
        new_file.write_text("existing content")

        coder = _make_coder(tmp_path)

        tc = _make_tool_call("rename_file", {
            "old_path": "old.py",
            "new_path": "new.py",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        content = tool_results[0]["content"][0]["content"]
        assert "already exists" in content.lower()

    def test_rename_to_subdirectory(self, tmp_path):
        old_file = tmp_path / "file.py"
        old_file.write_text("content")
        (tmp_path / "subdir").mkdir()

        coder = _make_coder(tmp_path)

        tc = _make_tool_call("rename_file", {
            "old_path": "file.py",
            "new_path": "subdir/file.py",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        assert (tmp_path / "subdir" / "file.py").exists()


class TestMultipleToolCalls:
    """Tests for executing multiple tools via pipeline."""

    def test_mixed_tool_calls(self, tmp_path):
        """Test mix of create, edit, and delete in one pipeline pass."""
        coder = _make_coder(tmp_path)

        tc_create = _make_tool_call("create_file", {
            "path": "temp.py",
            "content": "def temp():\n    pass\n",
        }, call_id="call_1")

        tc_edit = _make_tool_call("str_replace", {
            "path": "temp.py",
            "old_str": "def temp():\n    pass",
            "new_str": "def modified():\n    return 42",
        }, call_id="call_2")

        tc_delete = _make_tool_call("delete_file", {
            "path": "temp.py",
        }, call_id="call_3")

        edited, tool_results = _apply_tool_calls(coder, [tc_create, tc_edit, tc_delete])

        assert len(tool_results) == 3
        assert not (tmp_path / "temp.py").exists()


class TestEdgeCases:
    """Edge case tests."""

    def test_unicode_in_paths(self, tmp_path):
        coder = _make_coder(tmp_path)

        tc = _make_tool_call("create_file", {
            "path": "文件_🎉.py",
            "content": "# Unicode filename",
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        content = tool_results[0]["content"][0]["content"]
        assert "Successfully created" in content

    def test_very_long_content(self, tmp_path):
        coder = _make_coder(tmp_path)

        long_content = "x" * (1024 * 1024)  # 1MB

        tc = _make_tool_call("create_file", {
            "path": "large.py",
            "content": long_content,
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        content = tool_results[0]["content"][0]["content"]
        assert "Successfully created" in content
        assert (tmp_path / "large.py").read_text() == long_content

    def test_special_chars_in_content(self, tmp_path):
        coder = _make_coder(tmp_path)

        special_content = '''Special chars: \n\t\r
Quotes: "single" and 'double'
Backslash: \\
Unicode: 你好
Emoji: 🎉
'''

        tc = _make_tool_call("create_file", {
            "path": "special.py",
            "content": special_content,
        })

        edited, tool_results = _apply_tool_calls(coder, [tc])

        content = tool_results[0]["content"][0]["content"]
        assert "Successfully created" in content

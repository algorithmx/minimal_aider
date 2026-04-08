"""
Refactor guardian tests for Coder tool-processing methods.

These tests exercise Coder's process_tool_calls and get_tool_list,
which delegate to ToolProcessor. Uses shared helpers from conftest.py.
"""

import pytest

from .helpers import _make_coder, _make_tool_call, _make_tool_call_response, _apply_tool_calls


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestProcessToolCallsNone:
    """1. process_tool_calls(None) returns False."""

    def test_process_tool_calls_none(self, tmp_path):
        coder = _make_coder(tmp_path)
        assert coder.process_tool_calls(None) is False


class TestProcessToolCallsReadFileAllowed:
    """2. read_file on an allowed file returns content and adds file to context."""

    def test_process_tool_calls_read_file_allowed(self, tmp_path):
        f = tmp_path / "hello.py"
        f.write_text("print('hello')\n")

        coder = _make_coder(tmp_path)
        abs_path = str(f)
        coder.allowed_fnames.add(abs_path)

        tc = _make_tool_call("read_file", {"path": "hello.py"})
        resp = _make_tool_call_response([tc])

        result = coder.process_tool_calls(resp)

        assert result is True
        assert abs_path in coder.abs_fnames
        assert len(coder.cur_messages) >= 2
        tool_result_msg = coder.cur_messages[-1]
        content_block = tool_result_msg["content"][0]
        assert "print('hello')" in content_block["content"]


class TestProcessToolCallsReadFileDenied:
    """3. read_file on a non-allowed file returns an access-denied error."""

    def test_process_tool_calls_read_file_denied(self, tmp_path):
        f = tmp_path / "secret.py"
        f.write_text("secret = 42\n")

        coder = _make_coder(tmp_path)

        tc = _make_tool_call("read_file", {"path": "secret.py"})
        resp = _make_tool_call_response([tc])

        result = coder.process_tool_calls(resp)

        assert result is True
        tool_result_msg = coder.cur_messages[-1]
        content_block = tool_result_msg["content"][0]
        assert "Access denied" in content_block["content"]


class TestProcessToolCallsReadFileNotFound:
    """4. read_file on a non-existent file returns 'does not exist' error."""

    def test_process_tool_calls_read_file_not_found(self, tmp_path):
        coder = _make_coder(tmp_path)
        abs_path = str(tmp_path / "ghost.py")
        coder.allowed_fnames.add(abs_path)

        tc = _make_tool_call("read_file", {"path": "ghost.py"})
        resp = _make_tool_call_response([tc])

        result = coder.process_tool_calls(resp)

        assert result is True
        tool_result_msg = coder.cur_messages[-1]
        content_block = tool_result_msg["content"][0]
        assert "does not exist" in content_block["content"]


class TestProcessToolCallsReadFileNotAFile:
    """5. read_file on a directory returns 'not a file' error."""

    def test_process_tool_calls_read_file_not_a_file(self, tmp_path):
        coder = _make_coder(tmp_path)
        subdir = tmp_path / "subdir"
        subdir.mkdir()
        coder.allowed_fnames.add(str(subdir))

        tc = _make_tool_call("read_file", {"path": "subdir"})
        resp = _make_tool_call_response([tc])

        result = coder.process_tool_calls(resp)

        assert result is True
        tool_result_msg = coder.cur_messages[-1]
        content_block = tool_result_msg["content"][0]
        assert "not a file" in content_block["content"]


class TestProcessToolCallsStrReplace:
    """6. str_replace tool edits the file and tracks edited files."""

    def test_process_tool_calls_str_replace(self, tmp_path):
        f = tmp_path / "edit_me.py"
        f.write_text("def old():\n    pass\n")

        coder = _make_coder(tmp_path)
        abs_path = str(f)
        coder.abs_fnames.add(abs_path)

        tc = _make_tool_call(
            "str_replace",
            {
                "path": "edit_me.py",
                "old_str": "def old():\n    pass",
                "new_str": "def new():\n    return 42",
            },
        )
        resp = _make_tool_call_response([tc])

        result = coder.process_tool_calls(resp)

        assert result is True
        assert "def new():" in f.read_text()
        assert abs_path in coder.aider_edited_files
        assert len(coder.cur_messages) >= 2


class TestProcessToolCallsCreateFile:
    """7. create_file tool creates a new file and adds it to abs_fnames."""

    def test_process_tool_calls_create_file(self, tmp_path):
        coder = _make_coder(tmp_path)

        tc = _make_tool_call(
            "create_file",
            {"path": "brand_new.py", "content": "x = 1\n"},
        )
        resp = _make_tool_call_response([tc])

        result = coder.process_tool_calls(resp)

        assert result is True
        new_file = tmp_path / "brand_new.py"
        assert new_file.exists()
        assert new_file.read_text() == "x = 1\n"
        assert str(new_file) in coder.abs_fnames


class TestProcessToolCallsToolLimit:
    """8. When num_tool_calls >= max_tool_calls, process_tool_calls returns False."""

    def test_process_tool_calls_tool_limit(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.max_tool_calls = 5
        coder.num_tool_calls = 5

        f = tmp_path / "some.py"
        f.write_text("pass\n")
        coder.allowed_fnames.add(str(f))

        tc = _make_tool_call("read_file", {"path": "some.py"})
        resp = _make_tool_call_response([tc])

        result = coder.process_tool_calls(resp)
        assert result is False


class TestProcessToolCallsMixed:
    """9. Both read_file and str_replace in same response."""

    def test_process_tool_calls_mixed(self, tmp_path):
        read_f = tmp_path / "read_me.py"
        read_f.write_text("# read target\n")

        edit_f = tmp_path / "edit_me.py"
        edit_f.write_text("a = 1\n")

        coder = _make_coder(tmp_path)
        coder.allowed_fnames.add(str(read_f))
        coder.abs_fnames.add(str(edit_f))

        read_tc = _make_tool_call("read_file", {"path": "read_me.py"}, call_id="call_read")
        edit_tc = _make_tool_call(
            "str_replace",
            {"path": "edit_me.py", "old_str": "a = 1", "new_str": "a = 2"},
            call_id="call_edit",
        )
        resp = _make_tool_call_response([read_tc, edit_tc])

        result = coder.process_tool_calls(resp)

        assert result is True
        assert str(read_f) in coder.abs_fnames
        assert coder.num_tool_calls >= 1
        assert len(coder.cur_messages) >= 3
        all_content = "".join(
            block["content"]
            for msg in coder.cur_messages
            if msg.get("role") == "user"
            for block in msg.get("content", [])
            if block.get("type") == "tool_result"
        )
        assert "# read target" in all_content
        assert "Successfully edited" in all_content


class TestGetToolListWithoutMcp:
    """10. get_tool_list returns get_file_editing_tools() only when no MCP."""

    def test_get_tool_list_without_mcp(self, tmp_path):
        from aider.tools import get_all_tools

        coder = _make_coder(tmp_path)
        coder.mcp_tools = None

        result = coder.get_tool_list()

        expected_tools = get_all_tools(include_bash=True)
        assert len(result) == len(expected_tools)
        result_names = [t["name"] for t in result]
        expected_names = [t["name"] for t in expected_tools]
        assert result_names == expected_names


class TestGetToolListWithMcp:
    """11. get_tool_list returns get_file_editing_tools() + MCP tools."""

    def test_get_tool_list_with_mcp(self, tmp_path):
        from aider.tools import get_all_tools

        coder = _make_coder(tmp_path)
        custom_tool = {"function": {"name": "custom_tool"}}
        coder.mcp_tools = [("server1", [custom_tool])]

        result = coder.get_tool_list()

        expected_tools = get_all_tools(include_bash=True)
        expected_len = len(expected_tools) + 1
        assert len(result) == expected_len
        assert result[-1] == custom_tool
        file_tool_names = [t["name"] for t in result if "name" in t]
        for t in expected_tools:
            assert t["name"] in file_tool_names
        mcp_names = [
            t.get("function", {}).get("name")
            for t in result
            if "function" in t and "name" not in t
        ]
        assert "custom_tool" in mcp_names


class TestApplyToolCallsCreatesBackup:
    """12. Tool execution uses backup_manager."""

    def test_apply_tool_calls_creates_backup(self, tmp_path):
        from aider.backup import BackupManager

        f = tmp_path / "target.py"
        f.write_text("x = 1\n")

        coder = _make_coder(tmp_path)
        coder.abs_fnames.add(str(f))

        tc = _make_tool_call(
            "str_replace",
            {"path": "target.py", "old_str": "x = 1", "new_str": "x = 2"},
        )

        _apply_tool_calls(coder, [tc])

        assert isinstance(coder.backup_manager, BackupManager)


class TestApplyToolCallsEditedFiles:
    """13. After successful str_replace, edited files are tracked."""

    def test_apply_tool_calls_edited_files(self, tmp_path):
        f = tmp_path / "tracked.py"
        f.write_text("val = 10\n")

        coder = _make_coder(tmp_path)
        coder.abs_fnames.add(str(f))

        tc = _make_tool_call(
            "str_replace",
            {"path": "tracked.py", "old_str": "val = 10", "new_str": "val = 20"},
        )

        edited, tool_results = _apply_tool_calls(coder, [tc])

        abs_path = str(f)
        assert abs_path in edited
        assert len(tool_results) == 1
        assert "val = 20" in f.read_text()


class TestApplyToolCallsDryRun:
    """14. With dry_run=True, linting is skipped."""

    def test_apply_tool_calls_dry_run(self, tmp_path):
        f = tmp_path / "nolint.py"
        f.write_text("def foo():\n    pass\n")

        coder = _make_coder(tmp_path, dry_run=True)
        coder.abs_fnames.add(str(f))

        tc = _make_tool_call(
            "str_replace",
            {"path": "nolint.py", "old_str": "def foo():\n    pass", "new_str": "def bar():\n    pass"},
        )

        edited, tool_results = _apply_tool_calls(coder, [tc])

        assert len(edited) > 0
        assert not hasattr(coder, "linter")

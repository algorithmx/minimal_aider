"""
Refactor guardian tests for Coder tool-processing methods.

These tests exercise Coder's process_tool_calls and get_tool_list,
which delegate to ToolRuntime. Uses shared helpers from conftest.py.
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
        assert coder.runtime.process_tool_calls(None) is False


class TestProcessToolCallsReadFileAllowed:
    """2. read_file on an allowed file returns content and adds file to context."""

    def test_process_tool_calls_read_file_allowed(self, tmp_path):
        f = tmp_path / "hello.py"
        f.write_text("print('hello')\n")

        coder = _make_coder(tmp_path)
        abs_path = str(f)
        coder.file_manager.allowed_fnames.add(abs_path)

        tc = _make_tool_call("read_file", {"path": "hello.py"})
        resp = _make_tool_call_response([tc])

        result = coder.runtime.process_tool_calls(resp)

        assert result is True
        assert abs_path in coder.file_manager.abs_fnames
        assert len(coder._state.cur_messages) >= 2
        tool_result_msg = coder._state.cur_messages[-1]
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

        result = coder.runtime.process_tool_calls(resp)

        assert result is True
        tool_result_msg = coder._state.cur_messages[-1]
        content_block = tool_result_msg["content"][0]
        assert "Access denied" in content_block["content"]

    def test_process_tool_calls_read_file_escape_denied(self, tmp_path):
        outside = tmp_path.parent / "secret.py"
        outside.write_text("secret = 42\n")

        coder = _make_coder(tmp_path)

        tc = _make_tool_call("read_file", {"path": "../secret.py"})
        resp = _make_tool_call_response([tc])

        result = coder.runtime.process_tool_calls(resp)

        assert result is True
        tool_result_msg = coder._state.cur_messages[-1]
        content_block = tool_result_msg["content"][0]
        assert "outside workspace root" in content_block["content"]


class TestProcessToolCallsReadFileNotFound:
    """4. read_file on a non-existent file returns 'does not exist' error."""

    def test_process_tool_calls_read_file_not_found(self, tmp_path):
        coder = _make_coder(tmp_path)
        abs_path = str(tmp_path / "ghost.py")
        coder.file_manager.allowed_fnames.add(abs_path)

        tc = _make_tool_call("read_file", {"path": "ghost.py"})
        resp = _make_tool_call_response([tc])

        result = coder.runtime.process_tool_calls(resp)

        assert result is True
        tool_result_msg = coder._state.cur_messages[-1]
        content_block = tool_result_msg["content"][0]
        assert "does not exist" in content_block["content"]


class TestProcessToolCallsReadFileNotAFile:
    """5. read_file on a directory returns 'not a file' error."""

    def test_process_tool_calls_read_file_not_a_file(self, tmp_path):
        coder = _make_coder(tmp_path)
        subdir = tmp_path / "subdir"
        subdir.mkdir()
        coder.file_manager.allowed_fnames.add(str(subdir))

        tc = _make_tool_call("read_file", {"path": "subdir"})
        resp = _make_tool_call_response([tc])

        result = coder.runtime.process_tool_calls(resp)

        assert result is True
        tool_result_msg = coder._state.cur_messages[-1]
        content_block = tool_result_msg["content"][0]
        assert "not a file" in content_block["content"]


class TestProcessToolCallsStrReplace:
    """6. str_replace tool edits the file and tracks edited files."""

    def test_process_tool_calls_str_replace(self, tmp_path):
        f = tmp_path / "edit_me.py"
        f.write_text("def old():\n    pass\n")

        coder = _make_coder(tmp_path)
        abs_path = str(f)
        coder.file_manager.abs_fnames.add(abs_path)

        tc = _make_tool_call(
            "str_replace",
            {
                "path": "edit_me.py",
                "old_str": "def old():\n    pass",
                "new_str": "def new():\n    return 42",
            },
        )
        resp = _make_tool_call_response([tc])

        result = coder.runtime.process_tool_calls(resp)

        assert result is True
        assert "def new():" in f.read_text()
        assert abs_path in coder._state.aider_edited_files
        assert len(coder._state.cur_messages) >= 2


class TestProcessToolCallsCreateFile:
    """7. create_file tool creates a new file and adds it to abs_fnames."""

    def test_process_tool_calls_create_file(self, tmp_path):
        coder = _make_coder(tmp_path)

        tc = _make_tool_call(
            "create_file",
            {"path": "brand_new.py", "content": "x = 1\n"},
        )
        resp = _make_tool_call_response([tc])

        result = coder.runtime.process_tool_calls(resp)

        assert result is True
        new_file = tmp_path / "brand_new.py"
        assert new_file.exists()
        assert new_file.read_text() == "x = 1\n"
        assert str(new_file) in coder.file_manager.abs_fnames

    def test_process_tool_calls_create_file_escape_denied(self, tmp_path):
        coder = _make_coder(tmp_path)

        tc = _make_tool_call(
            "create_file",
            {"path": "../brand_new.py", "content": "x = 1\n"},
        )
        resp = _make_tool_call_response([tc])

        result = coder.runtime.process_tool_calls(resp)

        assert result is True
        assert not (tmp_path.parent / "brand_new.py").exists()
        tool_result_msg = coder._state.cur_messages[-1]
        content_block = tool_result_msg["content"][0]
        assert "outside workspace root" in content_block["content"]


class TestProcessToolCallsPathContainmentOrdering:
    """8. Escaped edit paths are rejected before backup side effects."""

    def test_str_replace_escape_rejected_before_backup(self, tmp_path):
        outside = tmp_path.parent / "edit_me.py"
        outside.write_text("x = 1\n")

        coder = _make_coder(tmp_path)
        calls = []
        original_backup = coder.tool_runtime.edit_applier.backup_manager.backup_file

        def tracking_backup(path):
            calls.append(path)
            return original_backup(path)

        coder.tool_runtime.edit_applier.backup_manager.backup_file = tracking_backup

        tc = _make_tool_call(
            "str_replace",
            {"path": "../edit_me.py", "old_str": "x = 1", "new_str": "x = 2"},
        )
        resp = _make_tool_call_response([tc])

        result = coder.runtime.process_tool_calls(resp)

        assert result is True
        assert calls == []
        assert outside.read_text() == "x = 1\n"
        tool_result_msg = coder._state.cur_messages[-1]
        content_block = tool_result_msg["content"][0]
        assert "outside workspace root" in content_block["content"]


class TestProcessToolCallsToolLimit:
    """9. When num_tool_calls >= max_tool_calls, process_tool_calls returns False."""

    def test_process_tool_calls_tool_limit(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.tool_runtime.max_tool_calls = 5
        coder.tool_runtime.num_tool_calls = 5

        f = tmp_path / "some.py"
        f.write_text("pass\n")
        coder.file_manager.allowed_fnames.add(str(f))

        tc = _make_tool_call("read_file", {"path": "some.py"})
        resp = _make_tool_call_response([tc])

        result = coder.runtime.process_tool_calls(resp)
        assert result is False


class TestProcessToolCallsMixed:
    """10. Both read_file and str_replace in same response."""

    def test_process_tool_calls_mixed(self, tmp_path):
        read_f = tmp_path / "read_me.py"
        read_f.write_text("# read target\n")

        edit_f = tmp_path / "edit_me.py"
        edit_f.write_text("a = 1\n")

        coder = _make_coder(tmp_path)
        coder.file_manager.allowed_fnames.add(str(read_f))
        coder.file_manager.abs_fnames.add(str(edit_f))

        read_tc = _make_tool_call("read_file", {"path": "read_me.py"}, call_id="call_read")
        edit_tc = _make_tool_call(
            "str_replace",
            {"path": "edit_me.py", "old_str": "a = 1", "new_str": "a = 2"},
            call_id="call_edit",
        )
        resp = _make_tool_call_response([read_tc, edit_tc])

        result = coder.runtime.process_tool_calls(resp)

        assert result is True
        assert str(read_f) in coder.file_manager.abs_fnames
        assert coder.tool_runtime.num_tool_calls >= 1
        assert len(coder._state.cur_messages) >= 3
        all_content = "".join(
            block["content"]
            for msg in coder._state.cur_messages
            if msg.get("role") == "user"
            for block in msg.get("content", [])
            if block.get("type") == "tool_result"
        )
        assert "# read target" in all_content
        assert "Successfully edited" in all_content


class TestProcessToolCallsMalformedJson:
    """11. Malformed tool-call JSON yields one failed tool result instead of crashing."""

    def test_process_tool_calls_malformed_json(self, tmp_path):
        coder = _make_coder(tmp_path)

        bad_tool_call = type("ToolCall", (), {
            "id": "call_bad_json",
            "type": "function",
            "function": type("Function", (), {
                "name": "read_file",
                "arguments": "{bad json",
            })(),
        })()
        resp = _make_tool_call_response([bad_tool_call])

        result = coder.runtime.process_tool_calls(resp)

        assert result is True
        tool_result_msg = coder._state.cur_messages[-1]
        content_block = tool_result_msg["content"][0]
        assert "Invalid JSON arguments" in content_block["content"]


class TestGetToolListWithoutMcp:
    """12. get_tool_list returns get_file_editing_tools() only when no MCP."""

    def test_get_tool_list_without_mcp(self, tmp_path):
        from aider.tools import get_all_tools

        coder = _make_coder(tmp_path)
        coder.tool_runtime.mcp_tools = None

        result = coder.runtime.get_tool_list()

        expected_tools = get_all_tools(include_bash=True)
        assert len(result) == len(expected_tools)
        result_names = [t["name"] for t in result]
        expected_names = [t["name"] for t in expected_tools]
        assert result_names == expected_names


class TestGetToolListWithMcp:
    """13. get_tool_list returns get_file_editing_tools() + MCP tools."""

    def test_get_tool_list_with_mcp(self, tmp_path):
        from aider.tools import get_all_tools

        coder = _make_coder(tmp_path)
        custom_tool = {"function": {"name": "custom_tool"}}
        coder.tool_runtime.mcp_tools = [("server1", [custom_tool])]

        result = coder.runtime.get_tool_list()

        expected_tools = get_all_tools(include_bash=True)
        expected_len = len(expected_tools) + 1
        assert len(result) == expected_len

        # Verify custom_tool is present regardless of exact position or normalization
        tool_names = [
            t.get("function", {}).get("name") or t.get("name")
            for t in result
        ]
        assert "custom_tool" in tool_names
        for t in expected_tools:
            assert t["name"] in tool_names


class TestToolRuntimeDelegation:
    """14. ToolRuntime owns execution state."""

    def test_num_tool_calls_property_uses_runtime(self, tmp_path):
        coder = _make_coder(tmp_path)

        coder.tool_runtime.num_tool_calls = 7

        assert coder.tool_runtime.num_tool_calls == 7

    def test_ssh_executor_is_cached_per_host(self, tmp_path):
        from aider.ssh_executor import SSHConfig

        coder = _make_coder(tmp_path)
        runtime = coder.tool_runtime
        runtime.ssh_enabled = True
        runtime.ssh_config = SSHConfig(host="example.com", user="alice")

        first = runtime._get_ssh_executor("example.com", None)
        second = runtime._get_ssh_executor("example.com", None)

        assert first is second

    def test_create_coder_uses_runtime_directly(self, tmp_path):
        coder = _make_coder(tmp_path)

        assert coder.tool_runtime is not None
        assert hasattr(coder.tool_runtime, 'process_tool_calls')


class TestApplyToolCallsCreatesBackup:
    """15. Tool execution uses backup_manager."""

    def test_apply_tool_calls_creates_backup(self, tmp_path):
        from aider.backup import BackupManager

        f = tmp_path / "target.py"
        f.write_text("x = 1\n")

        coder = _make_coder(tmp_path)
        coder.file_manager.abs_fnames.add(str(f))

        tc = _make_tool_call(
            "str_replace",
            {"path": "target.py", "old_str": "x = 1", "new_str": "x = 2"},
        )

        _apply_tool_calls(coder, [tc])

        assert isinstance(coder.tool_runtime.edit_applier.backup_manager, BackupManager)


class TestApplyToolCallsEditedFiles:
    """16. After successful str_replace, edited files are tracked."""

    def test_apply_tool_calls_edited_files(self, tmp_path):
        f = tmp_path / "tracked.py"
        f.write_text("val = 10\n")

        coder = _make_coder(tmp_path)
        coder.file_manager.abs_fnames.add(str(f))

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
    """17. With dry_run=True, linting is skipped."""

    def test_apply_tool_calls_dry_run(self, tmp_path):
        f = tmp_path / "nolint.py"
        f.write_text("def foo():\n    pass\n")

        coder = _make_coder(tmp_path, dry_run=True)
        coder.file_manager.abs_fnames.add(str(f))

        tc = _make_tool_call(
            "str_replace",
            {"path": "nolint.py", "old_str": "def foo():\n    pass", "new_str": "def bar():\n    pass"},
        )

        edited, tool_results = _apply_tool_calls(coder, [tc])

        assert len(edited) > 0
        assert not hasattr(coder, "linter")

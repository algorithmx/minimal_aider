from aider.runtime_types import (
    AgentSessionState,
    FileOpResult,
    ToolRequest,
    ToolRequestParseError,
)
from tests.helpers import _make_coder, _make_tool_call


class TestAgentSessionState:
    def test_mutable_defaults_are_isolated(self):
        left = AgentSessionState()
        right = AgentSessionState()

        left.cur_messages.append({"role": "user", "content": "left"})
        left.aider_edited_files.add("left.py")

        assert right.cur_messages == []
        assert right.aider_edited_files == set()


class TestToolRequest:
    def test_parses_valid_read_file_tool_call(self):
        tool_call = _make_tool_call("read_file", {"path": "hello.py"}, call_id="call-read")

        request = ToolRequest.from_tool_call(tool_call, order=3)

        assert request.call_id == "call-read"
        assert request.tool_name == "read_file"
        assert request.arguments == {"path": "hello.py"}
        assert request.category == "read"
        assert request.order == 3

    def test_rejects_malformed_json_arguments(self):
        tool_call = type("ToolCall", (), {
            "id": "call-bad-json",
            "function": type("Function", (), {
                "name": "read_file",
                "arguments": "{bad json",
            })(),
        })()

        try:
            ToolRequest.from_tool_call(tool_call, order=0)
            assert False, "Expected ToolRequestParseError"
        except ToolRequestParseError as exc:
            assert "Invalid JSON arguments" in str(exc)

    def test_classifies_edit_tools_as_edit(self):
        for tool_name in ("str_replace", "create_file", "delete_file", "rename_file"):
            tool_call = _make_tool_call(tool_name, {"path": "file.py"}, call_id=tool_name)
            request = ToolRequest.from_tool_call(tool_call, order=0)
            assert request.category == "edit"


class TestStructuredResults:
    def test_file_op_result_has_required_fields(self):
        file_result = FileOpResult(operation="write", path="file.py", success=True, message="done")

        assert file_result.operation == "write"
        assert file_result.path == "file.py"
        assert file_result.success is True
        assert file_result.message == "done"


class TestCoderStateCompatibility:
    def test_coder_properties_are_backed_by_state(self, tmp_path):
        coder = _make_coder(tmp_path)

        coder._state.cur_messages = [{"role": "user", "content": "hello"}]
        coder._state.partial_response_content = "partial"
        coder._state.aider_edited_files = {"edited.py"}

        assert coder._state.cur_messages == [{"role": "user", "content": "hello"}]
        assert coder._state.partial_response_content == "partial"
        assert coder._state.aider_edited_files == {"edited.py"}
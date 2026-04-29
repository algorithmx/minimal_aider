from unittest.mock import MagicMock

from aider.agent_runtime import AgentRuntime
from aider.runtime_types import AgentSessionState
from tests.helpers import _make_coder


class TestAgentRuntimeStateTransitions:
    def test_append_response_chunk_updates_partial_and_multi(self):
        runtime = AgentRuntime(
            state=AgentSessionState(),
            main_model=MagicMock(),
            message_builder=MagicMock(),
            tool_runtime=MagicMock(),
            io=MagicMock(),
            stream_handler=MagicMock(),
        )

        runtime.append_response_chunk("Hello ")
        runtime.append_response_chunk("world")

        assert runtime.partial_response_content == "Hello world"
        assert runtime.multi_response_content == "Hello world"

    def test_append_assistant_reply_uses_partial_response_content(self):
        state = AgentSessionState(cur_messages=[{"role": "user", "content": "hi"}])
        runtime = AgentRuntime(
            state=state,
            main_model=MagicMock(),
            message_builder=MagicMock(),
            tool_runtime=MagicMock(),
            io=MagicMock(),
            stream_handler=MagicMock(),
        )
        runtime.partial_response_content = "answer"

        runtime.append_assistant_reply()

        assert state.cur_messages[-1] == {"role": "assistant", "content": "answer"}

    def test_process_tool_calls_delegates_with_state_owned_collections(self):
        state = AgentSessionState(cur_messages=[{"role": "user", "content": "hi"}])
        tool_runtime = MagicMock()
        runtime = AgentRuntime(
            state=state,
            main_model=MagicMock(),
            message_builder=MagicMock(),
            tool_runtime=tool_runtime,
            io=MagicMock(),
            stream_handler=MagicMock(),
        )

        runtime.process_tool_calls("resp")

        tool_runtime.process_tool_calls.assert_called_once_with(
            "resp",
            state.cur_messages,
            state.aider_edited_files,
        )

    def test_format_messages_uses_state_owned_message_lists(self):
        state = AgentSessionState(
            cur_messages=[{"role": "user", "content": "cur"}],
            done_messages=[{"role": "assistant", "content": "done"}],
        )
        message_builder = MagicMock()
        runtime = AgentRuntime(
            state=state,
            main_model="model",
            message_builder=message_builder,
            tool_runtime=MagicMock(),
            io=MagicMock(),
            stream_handler=MagicMock(),
            add_cache_headers=True,
        )

        runtime.format_messages()

        message_builder.format_messages.assert_called_once_with(
            "model",
            state.done_messages,
            state.cur_messages,
            add_cache_headers=True,
        )


class TestAgentRuntimeOrchestration:
    def test_real_coder_creation_no_longer_requires_agentic_loop_dependency(self, tmp_path):
        coder = _make_coder(tmp_path)

        assert not hasattr(coder, "agentic_loop")

    def test_run_turn_appends_messages_and_exits_without_tool_calls(self):
        state = AgentSessionState()
        message_builder = MagicMock()
        message_builder.format_messages.return_value = MagicMock(all_messages=lambda: [])
        stream_handler = MagicMock()
        stream_handler.send.return_value = iter(())
        tool_runtime = MagicMock()
        tool_runtime.num_tool_calls = 0
        tool_runtime.max_tool_calls = 3
        runtime = AgentRuntime(
            state=state,
            main_model=MagicMock(),
            message_builder=message_builder,
            tool_runtime=tool_runtime,
            io=MagicMock(),
            stream_handler=stream_handler,
        )

        runtime.check_tokens = MagicMock(return_value=True)
        tool_runtime.process_tool_calls.return_value = None

        list(runtime.run_turn("hello"))

        assert state.cur_messages[0] == {"role": "user", "content": "hello"}
        assert state.cur_messages[-1] == {"role": "assistant", "content": ""}
        stream_handler.send.assert_called_once_with(runtime, [])
        tool_runtime.process_tool_calls.assert_called_once_with(
            None,
            [{"role": "user", "content": "hello"}, {"role": "assistant", "content": ""}],
            set(),
        )

    def test_real_coder_tool_properties_are_backed_by_tool_runtime(self, tmp_path):
        coder = _make_coder(tmp_path)

        coder.tool_runtime.num_tool_calls = 5
        coder.tool_runtime.max_tool_calls = 11
        coder.tool_runtime.mcp_tools = [("server", [{"name": "demo"}])]

        assert coder.tool_runtime.num_tool_calls == 5
        assert coder.tool_runtime.max_tool_calls == 11
        assert coder.tool_runtime.mcp_tools == [("server", [{"name": "demo"}])]
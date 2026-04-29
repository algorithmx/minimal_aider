"""
Guardian tests for the agentic loop backed by AgentRuntime.

These tests exercise the turn lifecycle through Coder.send_message(), which
delegates to AgentRuntime.run_turn() — the authoritative agentic core.
"""

import pytest

from aider.agent_runtime import FinishReasonLength

from tests.helpers import _make_coder


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestSendMessageNoToolCalls:
    """1. Basic flow: user msg added, assistant reply added."""

    def test_send_message_no_tool_calls(self, tmp_path, monkeypatch):
        coder = _make_coder(tmp_path)

        def mock_send(runtime, messages):
            runtime.multi_response_content = "mock response"
            yield from []

        monkeypatch.setattr(coder.stream_handler, "send", mock_send)

        list(coder.runtime.run_turn("hello"))

        # User message appended
        assert coder._state.cur_messages[0] == {"role": "user", "content": "hello"}
        # Assistant reply added
        assert coder._state.cur_messages[-1] == {"role": "assistant", "content": "mock response"}

    def test_send_message_uses_runtime_backed_state(self, tmp_path, monkeypatch):
        coder = _make_coder(tmp_path)

        def mock_send(runtime, messages):
            runtime.multi_response_content = "runtime response"
            yield from []

        monkeypatch.setattr(coder.stream_handler, "send", mock_send)

        list(coder.runtime.run_turn("hello"))

        assert coder.runtime.cur_messages[0] == {"role": "user", "content": "hello"}
        assert coder.runtime.cur_messages[-1] == {"role": "assistant", "content": "runtime response"}


class TestSendMessageWithToolCalls:
    """2. After send(), detects tool calls, calls process_tool_calls(), increments
    num_tool_calls, and loops again."""

    def test_send_message_with_tool_calls(self, tmp_path, monkeypatch):
        coder = _make_coder(tmp_path)
        coder.tool_runtime.num_tool_calls = 0

        send_calls = [0]

        def mock_send(runtime, messages):
            send_calls[0] += 1
            runtime.partial_response_content = f"response {send_calls[0]}"
            runtime.partial_response_tool_call = []
            yield from []

        process_calls = [0]

        def mock_process_tool_calls(resp):
            process_calls[0] += 1
            if process_calls[0] == 1:
                coder.tool_runtime.num_tool_calls += 1
                return True
            return False

        monkeypatch.setattr(coder.stream_handler, "send", mock_send)
        monkeypatch.setattr(coder.runtime, "process_tool_calls", mock_process_tool_calls)

        list(coder.runtime.run_turn("hello"))

        # send() called twice because first iteration had tool calls
        assert send_calls[0] == 2
        # num_tool_calls incremented once
        assert coder.tool_runtime.num_tool_calls == 0  # reset on second iteration
        # Two assistant replies in cur_messages
        assistant_msgs = [m for m in coder._state.cur_messages if m["role"] == "assistant"]
        assert len(assistant_msgs) == 2


class TestSendMessageToolCallLimit:
    """3. If num_tool_calls >= max_tool_calls, warns and breaks loop."""

    def test_send_message_tool_call_limit(self, tmp_path, monkeypatch, capsys):
        coder = _make_coder(tmp_path)
        coder.tool_runtime.max_tool_calls = 3
        coder.tool_runtime.num_tool_calls = 3  # already at limit

        def mock_send(runtime, messages):
            runtime.multi_response_content = "mock response"
            yield from []

        monkeypatch.setattr(coder.stream_handler, "send", mock_send)

        list(coder.runtime.run_turn("hello"))

        captured = capsys.readouterr()
        combined = captured.out + captured.err
        assert "Reached maximum of 3 tool calls" in combined
        # Counter is reset and loop breaks after warning
        assert coder.tool_runtime.num_tool_calls == 0


class TestSendMessageExhausted:
    """4. FinishReasonLength without prefill support shows exhausted error and breaks."""

    def test_send_message_exhausted(self, tmp_path, monkeypatch, capsys):
        coder = _make_coder(tmp_path)
        coder.main_model.info["supports_assistant_prefill"] = False

        def mock_send(runtime, messages):
            raise FinishReasonLength()
            yield

        monkeypatch.setattr(coder.stream_handler, "send", mock_send)

        list(coder.runtime.run_turn("hello"))

        captured = capsys.readouterr()
        combined = captured.out + captured.err
        assert "Token limit exceeded" in combined or "token limit" in combined.lower()


class TestSendMessageKeyboardInterrupt:
    """5. KeyboardInterrupt during send adds interrupt messages and breaks."""

    def test_send_message_keyboard_interrupt(self, tmp_path, monkeypatch):
        coder = _make_coder(tmp_path)

        def mock_send(runtime, messages):
            raise KeyboardInterrupt()
            yield

        monkeypatch.setattr(coder.stream_handler, "send", mock_send)

        list(coder.runtime.run_turn("hello"))

        # Interrupt message appended to last user message
        assert coder._state.cur_messages[-2]["role"] == "user"
        assert "KeyboardInterrupt" in coder._state.cur_messages[-2]["content"]
        assert coder._state.cur_messages[-1]["role"] == "assistant"
        assert "interrupted" in coder._state.cur_messages[-1]["content"].lower()


class TestSendMessageWantsToContinue:
    """6. When no tool calls but content contains 'let me read' and had_tool_calls
    is True, appends 'go ahead' message and continues."""

    def test_send_message_wants_to_continue(self, tmp_path, monkeypatch):
        coder = _make_coder(tmp_path)

        send_calls = [0]

        def mock_send(runtime, messages):
            send_calls[0] += 1
            if send_calls[0] == 1:
                runtime.multi_response_content = "tool call response"
            elif send_calls[0] == 2:
                runtime.multi_response_content = "let me read the next file"
            else:
                runtime.multi_response_content = "done reading"
            runtime.partial_response_tool_call = []
            yield from []

        process_calls = [0]

        def mock_process_tool_calls(resp):
            process_calls[0] += 1
            if process_calls[0] == 1:
                coder.tool_runtime.num_tool_calls += 1
                return True
            return False

        monkeypatch.setattr(coder.stream_handler, "send", mock_send)
        monkeypatch.setattr(coder.runtime, "process_tool_calls", mock_process_tool_calls)

        list(coder.runtime.run_turn("hello"))

        # Three iterations: tool calls -> wants to continue -> final
        assert send_calls[0] == 3
        go_ahead_msgs = [
            m for m in coder._state.cur_messages
            if m["role"] == "user" and "Go ahead" in m.get("content", "")
        ]
        assert len(go_ahead_msgs) == 1


class TestSendMessageGenericException:
    """7. Unexpected exceptions during send report error and return."""

    def test_send_message_unexpected_error_returns(self, tmp_path, monkeypatch, capsys):
        coder = _make_coder(tmp_path)

        def mock_send(runtime, messages):
            raise ValueError("unexpected error")
            yield

        monkeypatch.setattr(coder.stream_handler, "send", mock_send)

        list(coder.runtime.run_turn("hello"))

        captured = capsys.readouterr()
        combined = captured.out + captured.err
        assert "unexpected error" in combined or "Unexpected" in combined

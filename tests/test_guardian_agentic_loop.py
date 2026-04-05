"""
Refactor guardian tests for Coder.send_message agentic loop.

These tests exercise the send_message method directly on the Coder class,
providing a safety net for a future extraction to an AgenticLoop class.
"""

import pytest

from aider.coder import FinishReasonLength


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_coder(tmp_path, fnames=None):
    from aider.di import create_coder
    from aider.io import InputOutput

    mock_model = type(
        "MockModel",
        (),
        {
            "name": "test-model",
            "streaming": False,
            "info": {"max_input_tokens": 100000},
            "use_system_prompt": True,
            "system_prompt_prefix": None,
            "token_count": lambda self, x: 100,
            "cache_control": False,
            "edit_format": "whole",
        },
    )()
    io = InputOutput()
    coder = create_coder(main_model=mock_model, io=io, fnames=fnames or [], root=str(tmp_path))
    return coder


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestSendMessageNoToolCalls:
    """1. Basic flow: user msg added, assistant reply added."""

    def test_send_message_no_tool_calls(self, tmp_path, monkeypatch):
        coder = _make_coder(tmp_path)

        def mock_send(messages):
            coder.multi_response_content = "mock response"
            return
            yield  # make it a generator

        monkeypatch.setattr(coder, "send", mock_send)

        list(coder.send_message("hello"))

        # User message appended
        assert coder.cur_messages[0] == {"role": "user", "content": "hello"}
        # Assistant reply added
        assert coder.cur_messages[-1] == {"role": "assistant", "content": "mock response"}


class TestSendMessageWithToolCalls:
    """2. After send(), detects tool calls, calls process_tool_calls(), increments
    num_tool_calls, and loops again."""

    def test_send_message_with_tool_calls(self, tmp_path, monkeypatch):
        coder = _make_coder(tmp_path)
        coder.num_tool_calls = 0

        send_calls = [0]

        def mock_send(messages):
            send_calls[0] += 1
            coder.partial_response_content = f"response {send_calls[0]}"
            coder.partial_response_tool_call = []
            return
            yield

        process_calls = [0]

        def mock_process_tool_calls(resp):
            process_calls[0] += 1
            if process_calls[0] == 1:
                coder.num_tool_calls += 1
                return True
            return False

        monkeypatch.setattr(coder, "send", mock_send)
        monkeypatch.setattr(coder, "process_tool_calls", mock_process_tool_calls)

        list(coder.send_message("hello"))

        # send() called twice because first iteration had tool calls
        assert send_calls[0] == 2
        # num_tool_calls incremented once
        assert coder.num_tool_calls == 0  # reset on second iteration
        # Two assistant replies in cur_messages
        assistant_msgs = [m for m in coder.cur_messages if m["role"] == "assistant"]
        assert len(assistant_msgs) == 2


class TestSendMessageToolCallLimit:
    """3. If num_tool_calls >= max_tool_calls, warns and breaks loop."""

    def test_send_message_tool_call_limit(self, tmp_path, monkeypatch, capsys):
        coder = _make_coder(tmp_path)
        coder.max_tool_calls = 3
        coder.num_tool_calls = 3  # already at limit

        def mock_send(messages):
            coder.multi_response_content = "mock response"
            return
            yield

        monkeypatch.setattr(coder, "send", mock_send)

        list(coder.send_message("hello"))

        captured = capsys.readouterr()
        combined = captured.out + captured.err
        assert "Reached maximum of 3 tool calls" in combined
        # Loop should have broken after warning
        assert coder.num_tool_calls == 0  # reset after warning


class TestSendMessageExhausted:
    """4. FinishReasonLength without prefill support shows exhausted error and breaks."""

    def test_send_message_exhausted(self, tmp_path, monkeypatch, capsys):
        coder = _make_coder(tmp_path)
        coder.main_model.info["supports_assistant_prefill"] = False

        def mock_send(messages):
            raise FinishReasonLength()
            yield

        monkeypatch.setattr(coder, "send", mock_send)

        list(coder.send_message("hello"))

        captured = capsys.readouterr()
        combined = captured.out + captured.err
        assert "Token limit exceeded" in combined or "token limit" in combined.lower()
        assert coder.num_exhausted_context_windows == 1


class TestSendMessageKeyboardInterrupt:
    """5. KeyboardInterrupt during send adds interrupt messages and breaks."""

    def test_send_message_keyboard_interrupt(self, tmp_path, monkeypatch):
        coder = _make_coder(tmp_path)

        def mock_send(messages):
            raise KeyboardInterrupt()
            yield

        monkeypatch.setattr(coder, "send", mock_send)

        list(coder.send_message("hello"))

        # Interrupt message appended to last user message
        assert coder.cur_messages[-2]["role"] == "user"
        assert "KeyboardInterrupt" in coder.cur_messages[-2]["content"]
        assert coder.cur_messages[-1]["role"] == "assistant"
        assert "interrupted" in coder.cur_messages[-1]["content"].lower()


class TestSendMessageWantsToContinue:
    """6. When no tool calls but content contains 'let me read' and had_tool_calls
    is True, appends 'go ahead' message and continues."""

    def test_send_message_wants_to_continue(self, tmp_path, monkeypatch):
        coder = _make_coder(tmp_path)

        send_calls = [0]

        def mock_send(messages):
            send_calls[0] += 1
            if send_calls[0] == 1:
                coder.multi_response_content = "tool call response"
            elif send_calls[0] == 2:
                coder.multi_response_content = "let me read the next file"
            else:
                coder.multi_response_content = "done reading"
            coder.partial_response_tool_call = []
            return
            yield

        process_calls = [0]

        def mock_process_tool_calls(resp):
            process_calls[0] += 1
            if process_calls[0] == 1:
                coder.num_tool_calls += 1
                return True
            return False

        monkeypatch.setattr(coder, "send", mock_send)
        monkeypatch.setattr(coder, "process_tool_calls", mock_process_tool_calls)

        list(coder.send_message("hello"))

        # Three iterations: tool calls -> wants to continue -> final
        assert send_calls[0] == 3
        go_ahead_msgs = [
            m for m in coder.cur_messages
            if m["role"] == "user" and "Go ahead" in m.get("content", "")
        ]
        assert len(go_ahead_msgs) == 1

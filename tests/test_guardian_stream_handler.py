"""
Refactor guardian tests for Coder stream-handling methods.

These tests exercise Coder methods (send, show_send_output_stream,
show_send_output) that are slated for extraction into a future
StreamHandler class.  Every test operates on Coder directly.
"""

import pytest

from aider.llm_client import (
    AdapterStreamChunk,
    AdapterStreamChoice,
    AdapterDelta,
    AdapterCompletion,
    AdapterChoice,
    AdapterMessage,
    AdapterToolCall,
    AdapterFunctionCall,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_coder(tmp_path, fnames=None, read_only_fnames=None, dry_run=False):
    from aider.di import create_coder
    from aider.io import InputOutput

    mock_model = type("MockModel", (), {
        "name": "test-model",
        "streaming": False,
        "info": {"max_input_tokens": 100000},
        "use_system_prompt": True,
        "system_prompt_prefix": None,
        "token_count": lambda self, x: 100,
        "cache_control": False,
        "edit_format": "whole",
    })()
    io = InputOutput()
    coder = create_coder(main_model=mock_model, io=io, fnames=fnames or [], root=str(tmp_path), dry_run=dry_run)
    if read_only_fnames:
        for f in read_only_fnames:
            abs_f = str(tmp_path / f)
            coder.abs_read_only_fnames.add(abs_f)
    return coder


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestShowSendOutputStreamContent:
    """1. Content chunks accumulate into partial_response_content and multi_response_content."""

    def test_content_accumulation(self, tmp_path, capsys):
        coder = _make_coder(tmp_path)
        chunks = [
            AdapterStreamChunk(choices=[AdapterStreamChoice(delta=AdapterDelta(content="Hello "))]),
            AdapterStreamChunk(choices=[AdapterStreamChoice(delta=AdapterDelta(content="world"))]),
        ]
        result = list(coder.show_send_output_stream(iter(chunks)))

        assert len(result) == 2
        assert coder.partial_response_content == "Hello world"
        assert coder.multi_response_content == "Hello world"
        captured = capsys.readouterr()
        assert captured.out == "Hello world\n"


class TestShowSendOutputStreamReasoning:
    """2. reasoning_content does not print but sets in_thinking flag, but [thinking] status is shown."""

    def test_reasoning_content_no_print(self, tmp_path, capsys):
        coder = _make_coder(tmp_path)
        chunks = [
            AdapterStreamChunk(choices=[AdapterStreamChoice(delta=AdapterDelta(reasoning_content="internal reasoning text"))]),
            AdapterStreamChunk(choices=[AdapterStreamChoice(delta=AdapterDelta(content="answer"))]),
        ]
        result = list(coder.show_send_output_stream(iter(chunks)))

        assert len(result) == 2
        assert coder.partial_response_content == "answer"
        captured = capsys.readouterr()
        # Raw reasoning content should not be in output
        assert "internal reasoning text" not in captured.out
        # But [thinking] status messages should be shown
        assert "[thinking]" in captured.out
        assert "thinking..." in captured.out  # Status message
        assert "thinking complete" in captured.out  # Status message
        assert "answer\n" in captured.out


class TestShowSendOutputStreamToolCalls:
    """3. Tool-call chunks are appended to partial_response_tool_call."""

    def test_tool_calls_appended(self, tmp_path):
        coder = _make_coder(tmp_path)
        tc_chunk = AdapterStreamChunk(
            choices=[
                AdapterStreamChoice(
                    delta=AdapterDelta(
                        tool_calls=[{"index": 0, "function": {"name": "read_file", "arguments": ""}}]
                    )
                )
            ]
        )
        chunks = [tc_chunk]
        result = list(coder.show_send_output_stream(iter(chunks)))

        assert len(result) == 1
        assert len(coder.partial_response_tool_call) == 1
        assert coder.partial_response_tool_call[0] is tc_chunk


class TestShowSendOutputStreamFinishReason:
    """4. finish_reason prints newline and returns early."""

    def test_finish_reason_returns_early(self, tmp_path, capsys):
        coder = _make_coder(tmp_path)
        chunks = [
            AdapterStreamChunk(
                choices=[AdapterStreamChoice(delta=AdapterDelta(content="done"), finish_reason="stop")]
            ),
            AdapterStreamChunk(choices=[AdapterStreamChoice(delta=AdapterDelta(content="more"))]),
        ]
        result = list(coder.show_send_output_stream(iter(chunks)))

        assert result == []
        assert coder.partial_response_content == "done"
        captured = capsys.readouterr()
        assert captured.out == "done\n"


class TestShowSendOutputContent:
    """5. Non-streaming message content sets partial_response_content."""

    def test_message_content(self, tmp_path, capsys):
        coder = _make_coder(tmp_path)
        completion = AdapterCompletion(
            choices=[
                AdapterChoice(
                    message=AdapterMessage(content="non-streaming response"),
                    finish_reason="stop",
                )
            ]
        )
        coder.show_send_output(completion)

        assert coder.partial_response_content == "non-streaming response"
        captured = capsys.readouterr()
        assert "non-streaming response" in captured.out


class TestShowSendOutputToolCalls:
    """6. Non-streaming tool_calls build proper partial_response_tool_call list."""

    def test_tool_calls_build_partial_response(self, tmp_path):
        coder = _make_coder(tmp_path)
        tool_call = AdapterToolCall(
            id="call_1",
            type="function",
            function=AdapterFunctionCall(name="str_replace", arguments='{"path": "foo.py"}'),
        )
        completion = AdapterCompletion(
            choices=[
                AdapterChoice(
                    message=AdapterMessage(content=None, tool_calls=[tool_call]),
                    finish_reason="tool_calls",
                )
            ]
        )
        coder.show_send_output(completion)

        assert len(coder.partial_response_tool_call) == 1
        chunk = coder.partial_response_tool_call[0]
        assert isinstance(chunk, AdapterStreamChunk)
        delta = chunk.choices[0].delta
        assert delta.tool_calls[0]["index"] == 0
        assert delta.tool_calls[0]["id"] == "call_1"
        assert delta.tool_calls[0]["type"] == "function"
        assert delta.tool_calls[0]["function"]["name"] == "str_replace"
        assert delta.tool_calls[0]["function"]["arguments"] == '{"path": "foo.py"}'


class TestSendIntegration:
    """7. send() integration mocks model.send_completion and verifies logging."""

    def test_send_streaming(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.stream = True

        chunk = AdapterStreamChunk(
            choices=[AdapterStreamChoice(delta=AdapterDelta(content="streamed"))]
        )

        def mock_send_completion(messages, functions, stream, temperature, tools=None):
            return (None, iter([chunk]))

        coder.main_model.send_completion = mock_send_completion

        logged = []
        original_log = coder.io.log_llm_history

        def capture_log(label, content):
            logged.append((label, content))
            return original_log(label, content)

        coder.io.log_llm_history = capture_log

        result = list(coder.send([{"role": "user", "content": "hi"}]))

        assert len(result) == 1
        assert result[0] is chunk
        assert coder.partial_response_content == "streamed"
        assert logged[0] == ("TO LLM", str([{"role": "user", "content": "hi"}]))
        assert logged[1][0] == "LLM RESPONSE"
        assert "streamed" in logged[1][1]

    def test_send_non_streaming(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.stream = False

        completion = AdapterCompletion(
            choices=[
                AdapterChoice(
                    message=AdapterMessage(content="direct"),
                    finish_reason="stop",
                )
            ]
        )

        def mock_send_completion(messages, functions, stream, temperature, tools=None):
            return (None, completion)

        coder.main_model.send_completion = mock_send_completion

        logged = []
        original_log = coder.io.log_llm_history

        def capture_log(label, content):
            logged.append((label, content))
            return original_log(label, content)

        coder.io.log_llm_history = capture_log

        result = list(coder.send([{"role": "user", "content": "hi"}]))

        assert result == []
        assert coder.partial_response_content == "direct"
        assert logged[0] == ("TO LLM", str([{"role": "user", "content": "hi"}]))
        assert logged[1][0] == "LLM RESPONSE"
        assert "direct" in logged[1][1]

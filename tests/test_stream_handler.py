"""Tests for StreamHandler — the extracted streaming/non-streaming output handler."""

from unittest.mock import MagicMock, patch

import pytest

from aider.llm import (
    AdapterChoice,
    AdapterCompletion,
    AdapterMessage,
    AdapterStreamChunk,
    AdapterStreamChoice,
    AdapterDelta,
    AdapterUsage,
)
from aider.llm.exceptions import AnthropicExceptions
from aider.llm.openai_exceptions import OpenAIExceptions
from aider.stream_handler import StreamHandler


@pytest.fixture
def mock_io():
    return MagicMock()


@pytest.fixture
def mock_model():
    m = MagicMock()
    m.token_count.return_value = 42
    m._get_exceptions.return_value = AnthropicExceptions()
    return m


@pytest.fixture
def mock_runtime(mock_model):
    runtime = MagicMock()
    runtime.partial_response_content = ""
    runtime.partial_response_tool_call = []
    runtime.multi_response_content = ""

    def _set_partial_response_content(content):
        runtime.partial_response_content = content

    def _set_partial_tool_calls(chunks):
        runtime.partial_response_tool_call = chunks

    def _append_response_chunk(content):
        runtime.multi_response_content += content
        runtime.partial_response_content = runtime.multi_response_content

    runtime.set_partial_response_content.side_effect = _set_partial_response_content
    runtime.set_partial_tool_calls.side_effect = _set_partial_tool_calls
    runtime.append_response_chunk.side_effect = _append_response_chunk
    return runtime


class TestStreamHandlerSendHappyPath:
    """Test normal streaming and non-streaming paths."""

    def test_non_streaming_calls_io_methods(self, mock_io, mock_runtime, mock_model):
        handler = StreamHandler(mock_io, mock_model, stream=False)
        completion = AdapterCompletion(
            choices=[AdapterChoice(
                message=AdapterMessage(content="hello world"),
                finish_reason="stop",
            )],
            usage=AdapterUsage(prompt_tokens=5, completion_tokens=3),
        )
        mock_model.send_completion.return_value = (MagicMock(), completion)

        list(handler.send(mock_runtime, messages=[{"role": "user", "content": "hi"}]))

        mock_io.llm_request.assert_called_once()
        mock_io.llm_waiting.assert_called_once()
        mock_io.llm_response.assert_called_once()
        mock_io.ai_output.assert_called_once_with("hello world")

    def test_streaming_yields_chunks(self, mock_io, mock_runtime, mock_model):
        handler = StreamHandler(mock_io, mock_model, stream=True)
        chunks = [
            AdapterStreamChunk(choices=[AdapterStreamChoice(delta=AdapterDelta(content="hi"), finish_reason=None)]),
            AdapterStreamChunk(choices=[AdapterStreamChoice(delta=AdapterDelta(content=" there"), finish_reason="stop")]),
        ]
        mock_model.send_completion.return_value = (MagicMock(), iter(chunks))

        with patch("aider.ui.live.Live") as MockLive:
            result = list(handler.send(mock_runtime, messages=[{"role": "user", "content": "hi"}]))

        # Second chunk has finish_reason="stop" which triggers early return
        # inside show_send_output_stream before yield, so only first chunk emitted
        assert len(result) == 1


class TestStreamHandlerSendExceptions:
    """Test exception handling in StreamHandler.send."""

    def test_api_exception_before_streaming(self, mock_io, mock_runtime, mock_model):
        handler = StreamHandler(mock_io, mock_model, stream=False)
        import anthropic
        mock_model.send_completion.side_effect = anthropic.RateLimitError(
            "rate limited", response=MagicMock(request=MagicMock()), body=None
        )

        with pytest.raises(anthropic.RateLimitError):
            list(handler.send(mock_runtime, messages=[{"role": "user", "content": "hi"}]))

        mock_io.llm_response.assert_called_once_with(0)

    def test_api_exception_mid_stream_calls_stream_error(self, mock_io, mock_runtime, mock_model):
        handler = StreamHandler(mock_io, mock_model, stream=True)
        mock_runtime.partial_response_content = "partial"
        import anthropic

        def broken_stream():
            yield AdapterStreamChunk(choices=[AdapterStreamChoice(delta=AdapterDelta(content="partial"), finish_reason=None)])
            raise anthropic.RateLimitError("rate limited", response=MagicMock(request=MagicMock()), body=None)

        mock_model.send_completion.return_value = (MagicMock(), broken_stream())

        with patch("aider.ui.live.Live") as MockLive:
            list(handler.send(mock_runtime, messages=[{"role": "user", "content": "hi"}]))

        # show_send_output_stream catches all exceptions and reports via stream_error
        mock_io.stream_error.assert_called_once()
        assert "Stream broken" in mock_io.stream_error.call_args[0][0]

    def test_keyboard_interrupt_reports_tokens(self, mock_io, mock_runtime, mock_model):
        handler = StreamHandler(mock_io, mock_model, stream=True)
        mock_runtime.partial_response_content = "partial"

        def broken_stream():
            yield AdapterStreamChunk(choices=[AdapterStreamChoice(delta=AdapterDelta(content="partial"), finish_reason=None)])
            raise KeyboardInterrupt()

        mock_model.send_completion.return_value = (MagicMock(), broken_stream())

        with patch("aider.ui.live.Live") as MockLive:
            with pytest.raises(KeyboardInterrupt):
                list(handler.send(mock_runtime, messages=[{"role": "user", "content": "hi"}]))

        mock_io.llm_response.assert_called_with(42)

    def test_generic_exception_calls_stream_error(self, mock_io, mock_runtime, mock_model):
        handler = StreamHandler(mock_io, mock_model, stream=False)
        mock_model.send_completion.side_effect = ValueError("boom")

        with pytest.raises(ValueError, match="boom"):
            list(handler.send(mock_runtime, messages=[{"role": "user", "content": "hi"}]))

        mock_io.stream_error.assert_called_once_with("boom")
        mock_io.llm_response.assert_called_once_with(0)


class TestStreamHandlerEmptyResponse:
    """Test empty response handling."""

    def test_empty_response_calls_llm_empty_response(self, mock_io, mock_runtime, mock_model):
        handler = StreamHandler(mock_io, mock_model, stream=False)
        completion = AdapterCompletion(
            choices=[AdapterChoice(
                message=AdapterMessage(content=None),
                finish_reason="stop",
            )],
            usage=None,
        )
        mock_model.send_completion.return_value = (MagicMock(), completion)

        list(handler.send(mock_runtime, messages=[{"role": "user", "content": "hi"}]))

        mock_io.llm_empty_response.assert_called_once()


class TestStreamHandlerOpenAIProvider:
    """Test that OpenAI provider exceptions are caught correctly."""

    def test_openai_rate_limit_caught(self, mock_io, mock_runtime, mock_model):
        handler = StreamHandler(mock_io, mock_model, stream=False)
        mock_model._get_exceptions.return_value = OpenAIExceptions()
        import openai
        mock_model.send_completion.side_effect = openai.RateLimitError(
            "rate limited", response=MagicMock(request=MagicMock()), body=None
        )

        with pytest.raises(openai.RateLimitError):
            list(handler.send(mock_runtime, messages=[{"role": "user", "content": "hi"}]))

        mock_io.llm_response.assert_called_once_with(0)

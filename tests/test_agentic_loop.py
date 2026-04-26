"""Tests for AgenticLoop — the extracted send-message / tool-call loop."""

from unittest.mock import MagicMock, patch

import pytest

from aider.agentic_loop import AgenticLoop, FinishReasonLength
from aider.llm.exceptions import AnthropicExceptions
from aider.llm.openai_exceptions import OpenAIExceptions


@pytest.fixture
def mock_io():
    return MagicMock()


@pytest.fixture
def mock_stream_handler():
    return MagicMock()


@pytest.fixture
def mock_tool_processor():
    return MagicMock()


@pytest.fixture
def mock_message_builder():
    return MagicMock()


@pytest.fixture
def loop(mock_stream_handler, mock_tool_processor, mock_message_builder, mock_io):
    return AgenticLoop(mock_stream_handler, mock_tool_processor, mock_message_builder, mock_io)


@pytest.fixture
def mock_coder():
    coder = MagicMock()
    coder.main_model = MagicMock()
    coder.main_model.token_count.return_value = 100
    coder.main_model.info = {}
    coder.check_tokens.return_value = True
    coder.verbose = False
    coder.cur_messages = []
    coder.multi_response_content = ""
    coder.partial_response_content = ""
    coder.partial_response_tool_call = []
    coder.num_tool_calls = 0
    coder.max_tool_calls = 10
    # send() must return a generator because run() does yield from coder.send()
    coder.send.return_value = (x for x in [])
    # Ensure process_tool_calls returns False so outer loop breaks by default
    coder.process_tool_calls.return_value = False
    return coder


class TestAgenticLoopRetry:
    """Test retry logic with exponential backoff."""

    def test_api_error_retries_with_backoff(self, loop, mock_coder, mock_io):
        import anthropic
        mock_coder.send.side_effect = [
            anthropic.APIConnectionError(message="conn failed", request=MagicMock()),
            anthropic.APIConnectionError(message="conn failed", request=MagicMock()),
            None,  # success
        ]
        mock_coder.format_messages.return_value = MagicMock(all_messages=lambda: [])

        with patch("aider.agentic_loop.time.sleep") as mock_sleep:
            list(loop.run(mock_coder, inp="hello"))

        assert mock_io.api_error.call_count == 2
        delays = [call[1].get("delay") for call in mock_io.api_error.call_args_list]
        assert delays[0] < delays[1]  # backoff increases

    def test_retry_exhaustion(self, loop, mock_coder, mock_io):
        import anthropic
        mock_coder.send.side_effect = anthropic.APIConnectionError(message="conn failed", request=MagicMock())
        mock_coder.format_messages.return_value = MagicMock(all_messages=lambda: [])

        with patch("aider.agentic_loop.time.sleep") as mock_sleep:
            list(loop.run(mock_coder, inp="hello"))

        mock_io.retry_exhausted.assert_called_once()


class TestAgenticLoopContextWindow:
    """Test ContextWindowExceededError handling."""

    def test_context_window_sets_exhausted(self, loop, mock_coder, mock_io):
        import anthropic
        mock_coder.send.side_effect = anthropic.BadRequestError(
            "context window exceeded", response=MagicMock(request=MagicMock()), body=None
        )
        mock_coder.format_messages.return_value = MagicMock(all_messages=lambda: [])

        list(loop.run(mock_coder, inp="hello"))

        mock_io.token_limit_hit.assert_called_once_with("context_window", 100)
        mock_coder.show_exhausted_error.assert_called_once()


class TestAgenticLoopFinishReasonLength:
    """Test FinishReasonLength handling."""

    def test_finish_reason_length_without_prefill(self, loop, mock_coder, mock_io):
        mock_coder.send.side_effect = FinishReasonLength()
        mock_coder.main_model.info = {"supports_assistant_prefill": False}
        mock_coder.format_messages.return_value = MagicMock(all_messages=lambda: [])

        list(loop.run(mock_coder, inp="hello"))

        mock_io.token_limit_hit.assert_called_once_with("output_limit")
        mock_coder.show_exhausted_error.assert_called_once()

    def test_finish_reason_length_with_prefill(self, loop, mock_coder, mock_io):
        mock_coder.main_model.info = {"supports_assistant_prefill": True}
        mock_coder.get_multi_response_content_in_progress.return_value = "partial"
        # Use cur_messages so that mutations to messages are visible
        mock_coder.cur_messages = [{"role": "user", "content": "hi"}]
        mock_coder.format_messages.return_value = MagicMock(all_messages=lambda: mock_coder.cur_messages)
        # After FinishReasonLength with prefill, loop continues. We need send to succeed
        # on the next iteration to break out cleanly.
        call_count = 0
        def side_effect(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise FinishReasonLength()
            return None
        mock_coder.send.side_effect = side_effect

        list(loop.run(mock_coder, inp="hello"))

        mock_io.token_limit_hit.assert_called_once_with("output_limit")
        # Should have appended assistant prefix message
        assert any(m.get("role") == "assistant" and m.get("prefix") for m in mock_coder.cur_messages)


class TestAgenticLoopKeyboardInterrupt:
    """Test KeyboardInterrupt handling."""

    def test_keyboard_interrupt_appends_message(self, loop, mock_coder, mock_io):
        mock_coder.send.side_effect = KeyboardInterrupt()
        mock_coder.format_messages.return_value = MagicMock(all_messages=lambda: [])
        mock_coder.cur_messages = [{"role": "user", "content": "hello"}]

        list(loop.run(mock_coder, inp="hello"))

        # Should append keyboard interrupt handling to conversation
        contents = [m.get("content", "").lower() for m in mock_coder.cur_messages]
        assert any("interrupted" in c or "keyboard" in c for c in contents)


class TestAgenticLoopGenericException:
    """Test generic exception handling."""

    def test_unexpected_error_returns(self, loop, mock_coder, mock_io):
        mock_coder.send.side_effect = ValueError("unexpected")
        mock_coder.format_messages.return_value = MagicMock(all_messages=lambda: [])

        list(loop.run(mock_coder, inp="hello"))

        mock_io.tool_error.assert_called_once()
        mock_io.retry_exhausted.assert_called_once()


class TestAgenticLoopToolCallLimit:
    """Test max_tool_calls enforcement."""

    def test_max_tool_calls_breaks_loop(self, loop, mock_coder, mock_io):
        mock_coder.num_tool_calls = 10
        mock_coder.max_tool_calls = 10
        mock_coder.format_messages.return_value = MagicMock(all_messages=lambda: [])
        # Simulate a response with tool calls that hits the limit
        mock_coder.partial_response_tool_call = [MagicMock()]
        mock_tool_processor = MagicMock()
        mock_tool_processor.build_tool_call_from_chunks.return_value = MagicMock(choices=[MagicMock(message=MagicMock(tool_calls=[MagicMock()]))])
        loop.tool_processor = mock_tool_processor

        list(loop.run(mock_coder, inp="hello"))

        mock_io.tool_warning.assert_called_once()
        assert mock_coder.num_tool_calls == 0

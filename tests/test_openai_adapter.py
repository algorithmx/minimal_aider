"""
Tests for OpenAI adapter, client, exceptions, and provider detection.
"""

import pytest
from unittest.mock import MagicMock, patch
from dataclasses import dataclass

from aider.llm.openai_adapters import adapt_openai_response, adapt_openai_stream
from aider.llm.openai_client import OllamaClient
from aider.llm.openai_exceptions import OpenAIExceptions, OPENAI_EXCEPTIONS
from aider.llm.models import _detect_provider, PROVIDER_ANTHROPIC, PROVIDER_OPENAI
from aider.llm.adapters import AdapterToolCall


# ---------------------------------------------------------------------------
# Mock helpers — lightweight objects mimicking OpenAI SDK response shapes
# ---------------------------------------------------------------------------

@dataclass
class MockFunction:
    name: str = "test_func"
    arguments: str = '{"key": "value"}'


@dataclass
class MockToolCall:
    id: str = "call_123"
    type: str = "function"
    function: MockFunction = None
    index: int = 0

    def __post_init__(self):
        if self.function is None:
            self.function = MockFunction()


@dataclass
class MockDelta:
    content: str = None
    tool_calls: list = None


@dataclass
class MockChoice:
    message: object = None
    delta: object = None
    finish_reason: str = None


@dataclass
class MockMessage:
    content: str = "Hello!"
    tool_calls: list = None


@dataclass
class MockUsage:
    prompt_tokens: int = 10
    completion_tokens: int = 5


@dataclass
class MockCompletion:
    choices: list = None
    usage: MockUsage = None


@dataclass
class MockStreamChoice:
    delta: object = None
    finish_reason: str = None


@dataclass
class MockChunk:
    choices: list = None


# ---------------------------------------------------------------------------
# TestOpenAIAdapters
# ---------------------------------------------------------------------------


class TestOpenAIAdapters:
    """Tests for adapt_openai_response and adapt_openai_stream."""

    def test_text_response(self):
        msg = MockMessage(content="Hello world", tool_calls=None)
        choice = MockChoice(message=msg, finish_reason="stop")
        completion = MockCompletion(choices=[choice], usage=MockUsage())

        result = adapt_openai_response(completion)

        assert len(result.choices) == 1
        assert result.choices[0].message.content == "Hello world"
        assert result.choices[0].finish_reason == "stop"
        assert result.usage.prompt_tokens == 10
        assert result.usage.completion_tokens == 5

    def test_tool_call_response(self):
        tc = MockToolCall(id="call_abc", function=MockFunction(name="read_file", arguments='{"path": "/tmp/x"}'))
        msg = MockMessage(content=None, tool_calls=[tc])
        choice = MockChoice(message=msg, finish_reason="tool_calls")
        completion = MockCompletion(choices=[choice], usage=MockUsage())

        result = adapt_openai_response(completion)

        assert result.choices[0].finish_reason == "tool_calls"
        tool_calls = result.choices[0].message.tool_calls
        assert len(tool_calls) == 1
        assert isinstance(tool_calls[0], AdapterToolCall)
        assert tool_calls[0].id == "call_abc"
        assert tool_calls[0].function.name == "read_file"

    def test_streaming_text(self):
        chunks = [
            MockChunk(choices=[MockStreamChoice(delta=MockDelta(content="Hi"), finish_reason=None)]),
            MockChunk(choices=[MockStreamChoice(delta=MockDelta(content=" there"), finish_reason=None)]),
            MockChunk(choices=[MockStreamChoice(delta=MockDelta(content=None), finish_reason="stop")]),
        ]

        results = list(adapt_openai_stream(chunks))

        assert len(results) == 3
        assert results[0].choices[0].delta.content == "Hi"
        assert results[1].choices[0].delta.content == " there"
        assert results[2].choices[0].finish_reason == "stop"

    def test_streaming_tool_calls(self):
        tc1 = MockToolCall(index=0, id="call_1", function=MockFunction(name="read", arguments='{"p":'))
        tc2 = MockToolCall(index=0, id=None, function=MockFunction(name=None, arguments='"a"}'))

        chunks = [
            MockChunk(choices=[MockStreamChoice(delta=MockDelta(tool_calls=[tc1]), finish_reason=None)]),
            MockChunk(choices=[MockStreamChoice(delta=MockDelta(tool_calls=[tc2]), finish_reason=None)]),
            MockChunk(choices=[MockStreamChoice(delta=MockDelta(), finish_reason="tool_calls")]),
        ]

        results = list(adapt_openai_stream(chunks))

        # First chunk has tool call with id
        tc_dict = results[0].choices[0].delta.tool_calls[0]
        assert tc_dict["id"] == "call_1"
        assert tc_dict["function"]["name"] == "read"

        # Second chunk continues arguments
        tc_dict2 = results[1].choices[0].delta.tool_calls[0]
        assert tc_dict2["function"]["arguments"] == '"a"}'

    def test_empty_choices(self):
        completion = MockCompletion(choices=[], usage=MockUsage())
        result = adapt_openai_response(completion)
        assert result.choices == []

    def test_none_message(self):
        choice = MockChoice(message=None, finish_reason="stop")
        completion = MockCompletion(choices=[choice], usage=None)
        result = adapt_openai_response(completion)
        assert result.choices[0].message.content is None
        assert result.choices[0].message.tool_calls is None
        assert result.usage is None

    def test_empty_tool_calls(self):
        msg = MockMessage(content="hi", tool_calls=[])
        choice = MockChoice(message=msg, finish_reason="stop")
        completion = MockCompletion(choices=[choice], usage=MockUsage())
        result = adapt_openai_response(completion)
        assert result.choices[0].message.tool_calls is None

    def test_finish_reason_length(self):
        msg = MockMessage(content="truncated")
        choice = MockChoice(message=msg, finish_reason="length")
        completion = MockCompletion(choices=[choice], usage=MockUsage())
        result = adapt_openai_response(completion)
        assert result.choices[0].finish_reason == "length"

    def test_stream_null_function(self):
        # Use a plain object to bypass MockToolCall's __post_init__ default
        tc = type("NullFuncToolCall", (), {"index": 0, "id": "c1", "type": None, "function": None})()
        chunks = [
            MockChunk(choices=[MockStreamChoice(delta=MockDelta(tool_calls=[tc]), finish_reason=None)]),
        ]
        results = list(adapt_openai_stream(chunks))
        assert results[0].choices[0].delta.tool_calls[0]["function"]["name"] is None
        assert results[0].choices[0].delta.tool_calls[0]["function"]["arguments"] is None

    def test_stream_empty_chunks(self):
        results = list(adapt_openai_stream([]))
        assert results == []

    def test_stream_finish_reason_length(self):
        chunks = [
            MockChunk(choices=[MockStreamChoice(delta=MockDelta(content="x"), finish_reason="length")]),
        ]
        results = list(adapt_openai_stream(chunks))
        assert results[0].choices[0].finish_reason == "length"


# ---------------------------------------------------------------------------
# TestOllamaClient
# ---------------------------------------------------------------------------


class TestOllamaClient:
    """Tests for OllamaClient creation and defaults."""

    @patch.dict("os.environ", {}, clear=True)
    def test_creation_defaults(self):
        client = OllamaClient()
        assert client.base_url == "http://localhost:11434/v1"
        assert client.api_key == "ollama"
        assert client.timeout == 600

    def test_creation_custom(self):
        client = OllamaClient(base_url="http://custom:8080/v1", api_key="my-key", timeout=300)
        assert client.base_url == "http://custom:8080/v1"
        assert client.api_key == "my-key"
        assert client.timeout == 300

    def test_clear_client(self):
        client = OllamaClient()
        client._client = MagicMock()
        client.clear_client()
        assert client._client is None

    def test_count_tokens_heuristic(self):
        client = OllamaClient()
        messages = [{"content": "a" * 100}, {"content": "b" * 200}]
        count = client.count_tokens("test-model", messages)
        assert count == 75  # (100 + 200) // 4

    def test_count_tokens_with_system(self):
        client = OllamaClient()
        messages = [{"content": "hello"}]
        count = client.count_tokens("test-model", messages, system="system prompt")
        assert count == (len("hello") + len("system prompt")) // 4


# ---------------------------------------------------------------------------
# TestOpenAIExceptions
# ---------------------------------------------------------------------------


class TestOpenAIExceptions:
    """Tests for OpenAI exception mapping."""

    def test_get_ex_info_unknown(self):
        ex = OpenAIExceptions()
        info = ex.get_ex_info(ValueError("test"))
        assert info.name is None
        assert info.retry is None

    def test_context_window_detection(self):
        """BadRequestError with context_length should map to ContextWindowExceededError."""
        import openai
        ex = OpenAIExceptions()
        # Create a real BadRequestError to test
        try:
            raise openai.BadRequestError(
                message="context_length_exceeded",
                response=MagicMock(),
                body=None,
            )
        except openai.BadRequestError as err:
            info = ex.get_ex_info(err)
            assert info.name == "ContextWindowExceededError"
            assert info.retry is False


# ---------------------------------------------------------------------------
# TestProviderDetection
# ---------------------------------------------------------------------------


class TestProviderDetection:
    """Tests for _detect_provider."""

    def test_ollama_prefix(self):
        assert _detect_provider("ollama/llama3") == PROVIDER_OPENAI

    def test_openai_prefix(self):
        assert _detect_provider("openai/gpt-4") == PROVIDER_OPENAI

    def test_known_ollama_models(self):
        for name in ["llama3", "mistral:7b", "deepseek-coder", "qwen2", "gemma:7b",
                      "phi3", "codellama", "dolphin-mixtral"]:
            assert _detect_provider(name) == PROVIDER_OPENAI, f"{name} should be OpenAI"

    def test_claude_is_anthropic(self):
        assert _detect_provider("claude-sonnet-4-20250514") == PROVIDER_ANTHROPIC

    def test_base_url_localhost(self):
        assert _detect_provider("my-model", base_url="http://localhost:11434/v1") == PROVIDER_OPENAI

    def test_base_url_v1(self):
        assert _detect_provider("my-model", base_url="https://api.example.com/v1/") == PROVIDER_OPENAI

    def test_default_fallback(self):
        assert _detect_provider("unknown-model") == PROVIDER_ANTHROPIC

    def test_base_url_without_v1_is_anthropic(self):
        assert _detect_provider("my-model", base_url="https://api.anthropic.com") == PROVIDER_ANTHROPIC

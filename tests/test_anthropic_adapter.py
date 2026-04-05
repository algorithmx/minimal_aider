"""
Tests for the Anthropic adapter functionality.
"""

import json

import pytest


class TestAdapters:
    def test_adapt_response_text(self):
        """Test adapting a simple text response."""
        from aider.llm_client import adapt_response, AdapterMessage

        # Create a mock Anthropic response
        class MockBlock:
            type = "text"
            text = "Hello, world!"

        class MockUsage:
            input_tokens = 10
            output_tokens = 5
            cache_read_input_tokens = 0
            cache_creation_input_tokens = 0

        class MockResponse:
            content = [MockBlock()]
            stop_reason = "end_turn"
            usage = MockUsage()

        result = adapt_response(MockResponse())
        assert result.choices[0].message.content == "Hello, world!"
        assert result.choices[0].finish_reason == "stop"
        assert result.usage.prompt_tokens == 10
        assert result.usage.completion_tokens == 5

    def test_adapt_response_tool_call(self):
        """Test adapting a tool call response."""
        from aider.llm_client import adapt_response

        class MockBlock:
            type = "tool_use"
            id = "tool_123"
            name = "get_weather"
            input = {"city": "Paris"}

        class MockUsage:
            input_tokens = 20
            output_tokens = 15

        class MockResponse:
            content = [MockBlock()]
            stop_reason = "tool_use"
            usage = MockUsage()

        result = adapt_response(MockResponse())
        assert result.choices[0].finish_reason == "tool_calls"
        assert len(result.choices[0].message.tool_calls) == 1
        assert result.choices[0].message.tool_calls[0].function.name == "get_weather"

    def test_convert_messages(self):
        """Test converting OpenAI-style messages to Anthropic format."""
        from aider.llm_client import convert_messages

        messages = [
            {"role": "system", "content": "You are helpful."},
            {"role": "user", "content": "Hello!"},
            {"role": "assistant", "content": "Hi there!"},
        ]

        system, anthropic_messages = convert_messages(messages)
        assert system == "You are helpful."
        assert len(anthropic_messages) == 2
        assert anthropic_messages[0]["role"] == "user"
        assert anthropic_messages[1]["role"] == "assistant"

    def test_convert_tools(self):
        """Test converting OpenAI-style tools to Anthropic format."""
        from aider.llm_client import convert_tools

        tools = [
            {
                "type": "function",
                "function": {
                    "name": "get_weather",
                    "description": "Get weather for a city",
                    "parameters": {
                        "type": "object",
                        "properties": {"city": {"type": "string"}},
                    },
                },
            }
        ]

        result = convert_tools(tools)
        assert len(result) == 1
        assert result[0]["name"] == "get_weather"
        assert result[0]["input_schema"]["type"] == "object"

    def test_stream_adapter(self):
        """Test the streaming adapter."""
        from aider.llm_client import stream_adapter

        # Create mock stream events
        class TextDelta:
            type = "text_delta"
            text = "Hello"

        class DeltaEvent:
            type = "content_block_delta"
            delta = TextDelta()

        chunks = list(stream_adapter([DeltaEvent()]))
        assert len(chunks) == 1
        assert chunks[0].choices[0].delta.content == "Hello"


class TestExceptions:
    def test_exception_mapping(self):
        """Test that exceptions are properly mapped."""
        from aider.llm_client import AnthropicExceptions

        ae = AnthropicExceptions()
        exc_tuple = ae.exceptions_tuple()
        assert len(exc_tuple) > 0

        # Verify all are exception classes
        for exc_cls in exc_tuple:
            assert issubclass(exc_cls, BaseException)


class TestModel:
    def test_model_creation(self):
        """Test creating a model instance."""
        from aider.llm_client import Model
        from aider.llm.models import ModelInfoManager
        from aider.llm.client import AnthropicClient

        # Create required dependencies
        llm_client = AnthropicClient()
        model_info_provider = ModelInfoManager()

        # Without API key, should still create but report missing key
        model = Model(
            "claude-sonnet-4-20250514",
            llm_client=llm_client,
            model_info_provider=model_info_provider
        )
        assert model.name == "claude-sonnet-4-20250514"
        assert model.edit_format == "diff"

    def test_token_count_heuristic(self):
        """Test token counting fallback."""
        from aider.llm_client import Model
        from aider.llm.models import ModelInfoManager
        from aider.llm.client import AnthropicClient

        # Create required dependencies
        llm_client = AnthropicClient()
        model_info_provider = ModelInfoManager()

        model = Model(
            "claude-sonnet-4-20250514",
            llm_client=llm_client,
            model_info_provider=model_info_provider
        )
        # Should use fallback (~4 chars per token)
        count = model.token_count("Hello world")  # 11 chars
        assert count == 2  # 11 // 4 = 2


class TestSanityCheck:
    def test_valid_messages(self):
        """Test message validation."""
        from aider.llm_client import sanity_check_messages

        messages = [
            {"role": "system", "content": "You are helpful."},
            {"role": "user", "content": "Hello!"},
        ]
        assert sanity_check_messages(messages) is True

    def test_invalid_messages(self):
        """Test message validation catches invalid sequences."""
        from aider.llm_client import sanity_check_messages

        messages = [
            {"role": "user", "content": "Hello!"},
            {"role": "user", "content": "Again!"},  # Invalid: two user messages
        ]
        with pytest.raises(ValueError):
            sanity_check_messages(messages)

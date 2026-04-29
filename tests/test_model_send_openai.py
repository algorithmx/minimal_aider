"""Tests for Model.send_completion_openai — the OpenAI/Ollama transport path."""

import hashlib
import json
from unittest.mock import MagicMock, patch

import pytest

from aider.llm.models import Model, PROVIDER_OPENAI
from aider.llm.adapters import AdapterCompletion, AdapterUsage


@pytest.fixture
def mock_client():
    """Return a mock OpenAI-compatible client."""
    client = MagicMock()
    msg = MagicMock()
    msg.content = "hello"
    msg.tool_calls = None
    choice = MagicMock()
    choice.message = msg
    choice.finish_reason = "stop"
    usage = MagicMock()
    usage.prompt_tokens = 5
    usage.completion_tokens = 3
    completion = MagicMock()
    completion.choices = [choice]
    completion.usage = usage
    client.chat.completions.create.return_value = completion
    return client


@pytest.fixture
def model(mock_client):
    """Return an OpenAI-provider Model with a mocked client."""
    wrapper = MagicMock(get_client=lambda: mock_client)
    m = Model("llama3", provider=PROVIDER_OPENAI, llm_client=wrapper)
    return m


class TestSendCompletionOpenAIKwargs:
    """Test kwargs construction and dispatch."""

    def test_basic_non_streaming(self, model, mock_client):
        hash_obj, res = model.send_completion_openai(
            messages=[{"role": "user", "content": "hi"}],
            functions=None,
            stream=False,
        )
        assert isinstance(res, AdapterCompletion)
        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        assert call_kwargs["model"] == "llama3"
        assert call_kwargs["stream"] is False
        assert "messages" in call_kwargs

    def test_temperature_sent_when_use_temperature_is_true(self, model, mock_client):
        model.use_temperature = True
        model.send_completion_openai(
            messages=[{"role": "user", "content": "hi"}],
            functions=None,
            stream=False,
            temperature=0.7,
        )
        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        assert call_kwargs["temperature"] == 0.7

    def test_temperature_omitted_when_use_temperature_is_false(self, model, mock_client):
        model.use_temperature = False
        model.send_completion_openai(
            messages=[{"role": "user", "content": "hi"}],
            functions=None,
            stream=False,
        )
        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        assert "temperature" not in call_kwargs

    def test_functions_param_injects_single_tool(self, model, mock_client):
        func = {"name": "read_file", "description": "Read a file", "parameters": {"type": "object"}}
        model.send_completion_openai(
            messages=[{"role": "user", "content": "hi"}],
            functions=[func],
            stream=False,
        )
        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        assert call_kwargs["tools"] == [dict(type="function", function=func)]
        assert call_kwargs["tool_choice"] == {"type": "function", "function": {"name": "read_file"}}

    def test_extra_params_filter_anthropic_keys(self, model, mock_client):
        model.extra_params = {"thinking": {"type": "enabled"}, "extra_body": {}, "metadata": {}, "custom_key": "value"}
        model.send_completion_openai(
            messages=[{"role": "user", "content": "hi"}],
            functions=None,
            stream=False,
        )
        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        assert "thinking" not in call_kwargs
        assert "extra_body" not in call_kwargs
        assert "metadata" not in call_kwargs
        assert call_kwargs["custom_key"] == "value"

    def test_tools_conversion_mixed_formats(self, model, mock_client):
        openai_tool = {"type": "function", "function": {"name": "t1", "parameters": {}}}
        anthropic_tool = {"name": "t2", "input_schema": {"type": "object"}}
        model.send_completion_openai(
            messages=[{"role": "user", "content": "hi"}],
            functions=None,
            stream=False,
            tools=[openai_tool, anthropic_tool],
        )
        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        tools = call_kwargs["tools"]
        assert len(tools) == 2
        assert tools[0] == openai_tool
        assert tools[1]["type"] == "function"
        assert tools[1]["function"]["name"] == "t2"

    def test_returns_sha1_hash(self, model, mock_client):
        hash_obj, res = model.send_completion_openai(
            messages=[{"role": "user", "content": "hi"}],
            functions=None,
            stream=False,
        )
        assert isinstance(hash_obj, hashlib.sha1().__class__)

    def test_tool_result_messages_are_normalized_for_openai(self, model, mock_client):
        model.send_completion_openai(
            messages=[
                {"role": "assistant", "content": None, "tool_calls": [{
                    "id": "call-1",
                    "type": "function",
                    "function": {"name": "read_file", "arguments": "{}"},
                }]},
                {"role": "user", "content": [{
                    "type": "tool_result",
                    "tool_use_id": "call-1",
                    "content": "file contents",
                }]},
            ],
            functions=None,
            stream=False,
        )
        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        assert call_kwargs["messages"][0]["role"] == "assistant"
        assert call_kwargs["messages"][1] == {
            "role": "tool",
            "tool_call_id": "call-1",
            "content": "file contents",
        }


class TestSendCompletionOpenAIStreaming:
    """Test streaming branch."""

    def test_streaming_returns_generator(self, model, mock_client):
        def fake_stream():
            yield MagicMock(choices=[MagicMock(delta=MagicMock(content="hi"), finish_reason=None)])
            yield MagicMock(choices=[MagicMock(delta=MagicMock(content=" there"), finish_reason="stop")])

        mock_client.chat.completions.create.return_value = fake_stream()
        hash_obj, res = model.send_completion_openai(
            messages=[{"role": "user", "content": "hi"}],
            functions=None,
            stream=True,
        )
        chunks = list(res)
        assert len(chunks) == 2

    def test_streaming_kwargs(self, model, mock_client):
        def fake_stream():
            yield MagicMock(choices=[MagicMock(delta=MagicMock(content="hi"), finish_reason="stop")])

        mock_client.chat.completions.create.return_value = fake_stream()
        model.send_completion_openai(
            messages=[{"role": "user", "content": "hi"}],
            functions=None,
            stream=True,
        )
        call_kwargs = mock_client.chat.completions.create.call_args.kwargs
        assert call_kwargs["stream"] is True


class TestSendCompletionOpenAISanityCheck:
    """Test AIDER_SANITY_CHECK_TURNS env var."""

    def test_sanity_check_called_when_env_set(self, model, mock_client):
        with patch.dict("os.environ", {"AIDER_SANITY_CHECK_TURNS": "1"}, clear=False):
            with patch("aider.llm.utils.sanity_check_messages") as mock_check:
                model.send_completion_openai(
                    messages=[{"role": "user", "content": "hi"}],
                    functions=None,
                    stream=False,
                )
                mock_check.assert_called_once()

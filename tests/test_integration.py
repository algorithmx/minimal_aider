"""
Integration tests for the Anthropic SDK adapter — requires a live API endpoint.

Set environment variables before running:

    export ANTHROPIC_API_KEY="your-api-key"
    export ANTHROPIC_BASE_URL="https://your-endpoint"   # optional
    export TEST_MODEL="your-model-name"                 # optional, default: claude-sonnet-4-5-20250514

Run with:

    pytest tests/test_integration.py -v
                   # or -s for verbose output
                   # or --tb=short for tracebacks
"""

import json
import os

import httpx
import pytest

# Skip entire module if no API key is configured
pytestmark = pytest.mark.skipif(
    not os.environ.get("ANTHROPIC_API_KEY"),
    reason="ANTHROPIC_API_KEY not set — skipping integration tests",
)


def _get_client():
    import anthropic
    kwargs = {}
    base_url = os.environ.get("ANTHROPIC_BASE_URL")
    if base_url:
        kwargs["base_url"] = base_url
    return anthropic.Anthropic(timeout=30, **kwargs)


def _get_model():
    return os.environ.get("TEST_MODEL", "claude-sonnet-4-5-20250514")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestNonStreaming:
    def test_simple_text(self):
        from aider.anthropic_adapter import adapt_response

        client = _get_client()
        resp = client.messages.create(
            model=_get_model(),
            max_tokens=100,
            messages=[{"role": "user", "content": "Say hello in one sentence."}],
        )
        adapted = adapt_response(resp)
        msg = adapted.choices[0].message
        assert msg.content is not None
        assert len(msg.content) > 0
        assert adapted.choices[0].finish_reason == "stop"
        assert adapted.usage.prompt_tokens > 0
        assert adapted.usage.completion_tokens > 0

    def test_tool_call(self):
        from aider.anthropic_adapter import adapt_response, convert_tools
        client = _get_client()
        tools = convert_tools([{
            "type": "function",
            "function": {
                "name": "get_weather",
                "description": "Get weather for a city",
                "parameters": {
                    "type": "object",
                    "properties": {"city": {"type": "string"}},
                    "required": ["city"],
                },
            },
        }])
        resp = client.messages.create(
            model=_get_model(),
            max_tokens=200,
            messages=[{"role": "user", "content": "What is the weather in Paris?"}],
            tools=tools,
            tool_choice={"type": "tool", "name": "get_weather"},
        )
        adapted = adapt_response(resp)
        assert adapted.choices[0].finish_reason == "tool_calls"
        tc = adapted.choices[0].message.tool_calls[0]
        assert tc.function.name == "get_weather"
        args = json.loads(tc.function.arguments)
        assert "city" in args

    def test_usage_cache_tokens(self):
        from aider.anthropic_adapter import adapt_response
        client = _get_client()
        resp = client.messages.create(
            model=_get_model(),
            max_tokens=50,
            system="You are an assistant.",
            messages=[{"role": "user", "content": "Hi"}],
            extra_headers={"anthropic-beta": "prompt-caching-2024-07-31"},
        )
        adapted = adapt_response(resp)
        usage = adapted.usage
        assert usage.prompt_tokens > 0
        assert usage.completion_tokens >= 0
        # Cache tokens may or may not be present depending on endpoint support
        cr = usage.cache_read_input_tokens or 0
        cw = usage.cache_creation_input_tokens or 0
        print(f"  Cache read: {cr}, Cache write: {cw}")


class TestStreaming:
    def test_text_streaming(self):
        from aider.anthropic_adapter import stream_adapter
        client = _get_client()
        stream = client.messages.create(
            model=_get_model(),
            max_tokens=100,
            messages=[{"role": "user", "content": "Count from 1 to 5, one per line."}],
            stream=True,
        )
        chunks = list(stream_adapter(stream))
        texts = []
        finish_reasons = []
        for chunk in chunks:
            if chunk.choices:
                delta = chunk.choices[0].delta
                if delta.content:
                    texts.append(delta.content)
                if chunk.choices[0].finish_reason:
                    finish_reasons.append(chunk.choices[0].finish_reason)

        full_text = "".join(texts)
        assert len(full_text) > 0
        assert "stop" in finish_reasons or "length" in finish_reasons
        print(f"  Streamed: {full_text!r}")
        print(f"  Finish reasons: {finish_reasons}")


class TestExceptions:
    def test_exception_mapping(self):
        from aider.exceptions import AnthropicExceptions
        ae = AnthropicExceptions()
        exc_tuple = ae.exceptions_tuple()
        assert len(exc_tuple) > 0
        # Verify all are real exception classes
        for exc_cls in exc_tuple:
            assert issubclass(exc_cls, BaseException), f"{exc_cls.__name__} is not a BaseException"
        print(f"  Mapped {len(exc_tuple)} exception classes")

    def test_catch_in_except_clause(self):
        """Verify the exception tuple can be used in an except clause."""
        from aider.exceptions import AnthropicExceptions
        ae = AnthropicExceptions()
        exc_classes = ae.exceptions_tuple()

        # Simulate catching one of our mapped exceptions
        try:
            import anthropic
            raise anthropic.RateLimitError(
                message={"error": "test"},
                response=httpx.Response(429, request=httpx.Request("GET", "http://test")),
                body=None,
            )
        except exc_classes as err:
            info = ae.get_ex_info(err)
            assert info is not None
            assert info.name == "RateLimitError"
            assert info.retry is True
            print(f"  Caught RateLimitError — retry={info.retry}")
        else:
            pytest.fail("Should have caught RateLimitError")


class TestLLM:
    def test_client(self):
        from aider.llm import get_client
        client = get_client(timeout=30)
        assert client is not None

    def test_token_count(self):
        from aider.llm import get_client
        client = get_client(timeout=30)
        count = client.messages.count_tokens(
            model=_get_model(),
            messages=[{"role": "user", "content": "Hello, how are you?"}],
        )
        assert count.input_tokens > 0
        print(f"  Token count: {count.input_tokens}")


class TestEndToEnd:
    def test_aider_main(self):
        """Full end-to-end test through the main entry point."""
        from aider.main import main
        import sys

        old_argv = sys.argv
        try:
            sys.argv = [
                "aider",
                "--model", _get_model(),
                "--message", "What is 2+2? Answer with just the number.",
                "--no-auto-commits",
                "--no-suggest-shell-commands",
                "--chat-language", "en",
            ]
            result = main()
            # main() returns None on success
            assert result is None or result == 0
            print("  End-to-end test passed!")
        finally:
            sys.argv = old_argv

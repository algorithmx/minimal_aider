"""
Integration tests for minimal_aider - requires a live API endpoint.

Set environment variables before running:
    export ANTHROPIC_API_KEY="your-api-key"
    export ANTHROPIC_BASE_URL="https://your-endpoint"   # optional
    export TEST_MODEL="your-model-name"                 # optional

Run with:
    pytest tests/test_integration.py -v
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
    return anthropic.Anthropic(
        timeout=30,
        api_key=os.environ.get("ANTHROPIC_API_KEY"),
        auth_token=None,
        **kwargs,
    )


def _get_model():
    return os.environ.get("TEST_MODEL", "claude-sonnet-4-20250514")


class TestLLMClient:
    def test_simple_text(self):
        """Test simple text completion."""
        from aider.llm import adapt_response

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
        """Test tool calling."""
        from aider.llm import adapt_response, convert_tools

        client = _get_client()
        tools = convert_tools(
            [
                {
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
                }
            ]
        )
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

    def test_streaming(self):
        """Test streaming responses."""
        from aider.llm import stream_adapter

        client = _get_client()
        stream = client.messages.create(
            model=_get_model(),
            max_tokens=100,
            messages=[{"role": "user", "content": "Count from 1 to 5."}],
            stream=True,
        )
        chunks = list(stream_adapter(stream))
        texts = []
        for chunk in chunks:
            if chunk.choices:
                delta = chunk.choices[0].delta
                if delta.content:
                    texts.append(delta.content)

        full_text = "".join(texts)
        assert len(full_text) > 0


class TestCoder:
    def test_coder_creation(self):
        """Test creating a Coder instance."""
        from aider.di import create_coder
        from aider.io import InputOutput
        from aider.llm import Model

        io = InputOutput()
        model = Model(_get_model())

        coder = create_coder(main_model=model, io=io, edit_format="whole", fnames=[])
        assert coder.main_model.name == _get_model()

    def test_coder_with_files(self, tmp_path):
        """Test Coder with files."""
        from aider.di import create_coder
        from aider.io import InputOutput
        from aider.llm import Model

        # Create test files
        test_file = tmp_path / "test.py"
        test_file.write_text("print('hello')")

        io = InputOutput()
        model = Model(_get_model())

        coder = create_coder(
            main_model=model, io=io, edit_format="whole",
            fnames=[str(test_file)], root=str(tmp_path))
        assert len(coder.file_manager.allowed_fnames) == 1


class TestEndToEnd:
    def test_main(self):
        """Test through main entry point."""
        from aider.main import main
        import sys

        old_argv = sys.argv
        try:
            sys.argv = [
                "aider",
                "--model",
                _get_model(),
                "--message",
                "What is 2+2? Answer with just the number.",
            ]
            result = main()
            assert result is None or result == 0
        finally:
            sys.argv = old_argv


def _ollama_available():
    """Check if Ollama is running locally."""
    try:
        import httpx
        resp = httpx.get("http://localhost:11434/api/tags", timeout=2)
        return resp.status_code == 200
    except Exception:
        return False


class TestOllamaEndToEnd:
    """Integration tests for the Ollama/OpenAI transport path."""

    @pytest.mark.skipif(not _ollama_available(), reason="Ollama not running on localhost:11434")
    def test_ollama_simple_text(self):
        """Test simple text completion via Ollama."""
        from aider.llm.openai_adapters import adapt_openai_response
        from aider.llm.openai_client import OllamaClient

        client = OllamaClient()._get_llm_client()
        resp = client.chat.completions.create(
            model="llama3",
            messages=[{"role": "user", "content": "Say hello in one word."}],
            max_tokens=20,
        )
        adapted = adapt_openai_response(resp)
        assert adapted.choices[0].message.content is not None
        assert len(adapted.choices[0].message.content) > 0

    @pytest.mark.skipif(not _ollama_available(), reason="Ollama not running on localhost:11434")
    def test_ollama_streaming(self):
        """Test streaming via Ollama."""
        from aider.llm.openai_adapters import adapt_openai_stream
        from aider.llm.openai_client import OllamaClient

        client = OllamaClient()._get_llm_client()
        stream = client.chat.completions.create(
            model="llama3",
            messages=[{"role": "user", "content": "Count 1 2 3"}],
            max_tokens=20,
            stream=True,
        )
        chunks = list(adapt_openai_stream(stream))
        texts = [c.choices[0].delta.content for c in chunks if c.choices and c.choices[0].delta.content]
        assert len("".join(texts)) > 0

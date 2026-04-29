"""Provider-specific completion clients and factory."""

import hashlib
import json
import os

from aider.llm.provider_detector import PROVIDER_ANTHROPIC, PROVIDER_OPENAI


def _build_temperature_kwargs(model, temperature):
    """Build temperature kwarg if enabled by model settings."""
    kwargs = {}
    if model.use_temperature is not False:
        if temperature is None:
            if isinstance(model.use_temperature, bool):
                temperature = 0
            else:
                temperature = float(model.use_temperature)
        kwargs["temperature"] = temperature
    return kwargs


def _build_tool_kwargs(functions):
    """Build tools and tool_choice kwargs from functions parameter."""
    kwargs = {}
    if functions is not None:
        function = functions[0]
        kwargs["tools"] = [dict(type="function", function=function)]
        kwargs["tool_choice"] = {
            "type": "function",
            "function": {"name": function["name"]},
        }
    return kwargs


def _convert_tools_to_openai(tools):
    """Convert tools from internal/Anthropic format to OpenAI format.

    Internal tools use: {"name": "...", "input_schema": {...}}
    OpenAI expects:     {"type": "function", "function": {"name": "...", "parameters": {...}}}
    """
    if not tools:
        return tools

    result = []
    for tool in tools:
        # Already in OpenAI format
        if tool.get("type") == "function" and "function" in tool:
            result.append(tool)
            continue

        # Internal / Anthropic format — convert
        name = tool.get("name", "")
        description = tool.get("description", "")
        parameters = tool.get(
            "input_schema", tool.get("parameters", {"type": "object", "properties": {}})
        )
        result.append({
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": parameters,
            },
        })
    return result


def _normalize_openai_messages(messages):
    """Translate internal tool-result messages into OpenAI-compatible form."""
    normalized = []
    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")

        if role == "user" and isinstance(content, list):
            tool_results = [
                block
                for block in content
                if isinstance(block, dict) and block.get("type") == "tool_result"
            ]
            if tool_results and len(tool_results) == len(content):
                for block in tool_results:
                    normalized.append({
                        "role": "tool",
                        "tool_call_id": block.get("tool_use_id", ""),
                        "content": block.get("content", ""),
                    })
                continue

        normalized.append(msg)

    return normalized


def _request_uses_prompt_caching(system, messages):
    """Return True if any system block or message content block
    carries a ``cache_control`` marker."""
    if isinstance(system, list):
        for block in system:
            if isinstance(block, dict) and "cache_control" in block:
                return True
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and "cache_control" in block:
                    return True
    return False


class AnthropicCompletionClient:
    """Anthropic API completion pipeline."""

    def __init__(self, client):
        self._client = client

    def send(self, model, messages, functions, stream, temperature=None, tools=None):
        """Send a completion request to the Anthropic API.

        Returns:
            (hash_object, adapted_response_or_generator)
        """
        from aider.llm.adapters import convert_messages, convert_tools, convert_tool_choice
        from aider.llm.adapters import adapt_response, stream_adapter
        from aider.llm.utils import sanity_check_messages

        if os.environ.get("AIDER_SANITY_CHECK_TURNS"):
            sanity_check_messages(messages)

        kwargs = dict(model=model.name, stream=stream, tools=[])
        kwargs.update(_build_temperature_kwargs(model, temperature))
        kwargs.update(_build_tool_kwargs(functions))

        if model.extra_params:
            kwargs.update(model.extra_params)

        if tools:
            kwargs["tools"] = kwargs["tools"] + tools

        key = json.dumps(kwargs, sort_keys=True).encode()
        hash_object = hashlib.sha1(key)

        # Convert to Anthropic format
        system, anthropic_messages = convert_messages(messages)
        model_name = model.name

        api_kwargs = dict(
            model=model_name,
            messages=anthropic_messages,
            stream=stream,
        )

        if system:
            api_kwargs["system"] = system

        max_tokens = kwargs.get("max_tokens", 8192)
        if "max_tokens" in kwargs:
            max_tokens = kwargs["max_tokens"]
        api_kwargs["max_tokens"] = max_tokens

        if "temperature" in kwargs:
            api_kwargs["temperature"] = kwargs["temperature"]

        # Convert tools
        openai_tools = kwargs.get("tools", [])
        anthropic_tools = convert_tools(openai_tools)
        if anthropic_tools:
            api_kwargs["tools"] = anthropic_tools

        tool_choice = kwargs.get("tool_choice")
        if tool_choice:
            api_choice = convert_tool_choice(tool_choice)
            if api_choice:
                api_kwargs["tool_choice"] = api_choice

        for extra_key in ("thinking", "extra_body", "metadata"):
            if extra_key in kwargs:
                api_kwargs[extra_key] = kwargs[extra_key]

        # If any system block or message block carries a cache_control marker
        # the request MUST include the prompt-caching beta header.
        if _request_uses_prompt_caching(system, anthropic_messages):
            api_kwargs["betas"] = ["prompt-caching-2024-07-31"]

        if stream:
            raw_stream = self._client.messages.create(**api_kwargs)
            res = stream_adapter(raw_stream)
        else:
            raw_response = self._client.messages.create(**api_kwargs)
            res = adapt_response(raw_response)

        return hash_object, res


class OpenAICompletionClient:
    """OpenAI-compatible API completion pipeline (including Ollama)."""

    def __init__(self, client):
        self._client = client

    def send(self, model, messages, functions, stream, temperature=None, tools=None):
        """Send a completion request to an OpenAI-compatible API.

        Returns:
            (hash_object, adapted_response_or_generator)
        """
        from aider.llm.openai_adapters import adapt_openai_response, adapt_openai_stream
        from aider.llm.utils import sanity_check_messages

        if os.environ.get("AIDER_SANITY_CHECK_TURNS"):
            sanity_check_messages(messages)

        kwargs = dict(model=model.name, stream=stream)
        kwargs.update(_build_temperature_kwargs(model, temperature))
        kwargs.update(_build_tool_kwargs(functions))

        # Pass through extra_params except Anthropic-specific ones
        if model.extra_params:
            for k, v in model.extra_params.items():
                if k not in ("thinking", "extra_body", "metadata"):
                    kwargs[k] = v

        if tools:
            existing = kwargs.get("tools", [])
            openai_tools = _convert_tools_to_openai(tools)
            kwargs["tools"] = existing + openai_tools

        normalized_messages = _normalize_openai_messages(messages)
        kwargs["messages"] = normalized_messages

        key = json.dumps(kwargs, sort_keys=True).encode()
        hash_object = hashlib.sha1(key)

        if stream:
            raw_stream = self._client.chat.completions.create(**kwargs)
            res = adapt_openai_stream(raw_stream)
        else:
            raw_response = self._client.chat.completions.create(**kwargs)
            res = adapt_openai_response(raw_response)

        return hash_object, res


class CompletionClientFactory:
    """Creates the appropriate completion client for a given provider."""

    def __init__(self):
        self._anthropic_wrapper = None
        self._openai_wrapper = None

    def _get_anthropic_sdk(self):
        if self._anthropic_wrapper is None:
            from aider.llm.client import AnthropicClient
            self._anthropic_wrapper = AnthropicClient()
        return self._anthropic_wrapper.get_client()

    def _get_openai_sdk(self):
        if self._openai_wrapper is None:
            from aider.llm.openai_client import OllamaClient
            self._openai_wrapper = OllamaClient()
        return self._openai_wrapper.get_client()

    def create(self, provider, llm_client_wrapper=None):
        """Create a completion client for the given provider.

        Args:
            provider: PROVIDER_ANTHROPIC or PROVIDER_OPENAI.
            llm_client_wrapper: Optional injected client wrapper (AnthropicClient or OllamaClient).

        Returns:
            AnthropicCompletionClient or OpenAICompletionClient.
        """
        if llm_client_wrapper is not None:
            sdk_client = llm_client_wrapper.get_client()
        elif provider == PROVIDER_OPENAI:
            sdk_client = self._get_openai_sdk()
        else:
            sdk_client = self._get_anthropic_sdk()

        if provider == PROVIDER_OPENAI:
            return OpenAICompletionClient(sdk_client)
        return AnthropicCompletionClient(sdk_client)

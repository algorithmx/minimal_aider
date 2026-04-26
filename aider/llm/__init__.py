"""
LLM integration package.

Provides adapters, client, models, and utilities for interacting with
Anthropic and OpenAI-compatible APIs (including Ollama).
"""

# Adapters
from aider.llm.adapters import (
    STOP_REASON_MAP,
    AdapterChoice,
    AdapterCompletion,
    AdapterDelta,
    AdapterFunctionCall,
    AdapterMessage,
    AdapterStreamChoice,
    AdapterStreamChunk,
    AdapterToolCall,
    AdapterUsage,
    adapt_response,
    build_tool_call_from_chunks,
    convert_messages,
    convert_tool_choice,
    convert_tools,
    stream_adapter,
)

# Client
from aider.llm.client import AnthropicClient, request_timeout

# Exceptions
from aider.llm.exceptions import (
    EXCEPTIONS,
    AnthropicExceptions,
    ExInfo,
)

# Models
from aider.llm.models import (
    DEFAULT_MODEL_NAME,
    MODEL_ALIASES,
    MODEL_SETTINGS,
    RETRY_TIMEOUT,
    Model,
    ModelInfoManager,
    ModelSettings,
    model_info_manager,
    register_models,
)

# Reasoning
from aider.llm.reasoning import (
    REASONING_TAG,
    format_reasoning_content,
    remove_reasoning_content,
    replace_reasoning_tags,
)

# Utils
from aider.llm.utils import sanity_check_messages

# OpenAI/Ollama transport
from aider.llm.openai_client import OllamaClient
from aider.llm.openai_adapters import adapt_openai_response, adapt_openai_stream
from aider.llm.openai_exceptions import OpenAIExceptions, OPENAI_EXCEPTIONS

__all__ = [
    # Adapters
    "STOP_REASON_MAP",
    "AdapterChoice",
    "AdapterCompletion",
    "AdapterDelta",
    "AdapterFunctionCall",
    "AdapterMessage",
    "AdapterStreamChoice",
    "AdapterStreamChunk",
    "AdapterToolCall",
    "AdapterUsage",
    "adapt_response",
    "build_tool_call_from_chunks",
    "convert_messages",
    "convert_tool_choice",
    "convert_tools",
    "stream_adapter",
    # Client
    "AnthropicClient",
    "request_timeout",
    # Exceptions
    "EXCEPTIONS",
    "AnthropicExceptions",
    "ExInfo",
    # Models
    "DEFAULT_MODEL_NAME",
    "MODEL_ALIASES",
    "MODEL_SETTINGS",
    "RETRY_TIMEOUT",
    "Model",
    "ModelInfoManager",
    "ModelSettings",
    "model_info_manager",
    "register_models",
    # Reasoning
    "REASONING_TAG",
    "format_reasoning_content",
    "remove_reasoning_content",
    "replace_reasoning_tags",
    # Utils
    "sanity_check_messages",
    # OpenAI/Ollama transport
    "OllamaClient",
    "adapt_openai_response",
    "adapt_openai_stream",
    "OpenAIExceptions",
    "OPENAI_EXCEPTIONS",
]

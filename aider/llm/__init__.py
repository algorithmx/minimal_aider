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

# Completion clients
from aider.llm.completion_client import (
    AnthropicCompletionClient,
    CompletionClientFactory,
    OpenAICompletionClient,
)

# Config loader
from aider.llm.config_loader import ModelConfigLoader

# Exceptions
from aider.llm.exceptions import (
    EXCEPTIONS,
    AnthropicExceptions,
    ExInfo,
)

# Image processor
from aider.llm.image_processor import ImageProcessor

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

# Provider detector
from aider.llm.provider_detector import (
    PROVIDER_ANTHROPIC,
    PROVIDER_OPENAI,
    ProviderDetector,
)

# Reasoning
from aider.llm.reasoning import (
    REASONING_TAG,
    remove_reasoning_content,
)

# Token counter
from aider.llm.token_counter import TokenCounter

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
    # Completion clients
    "AnthropicCompletionClient",
    "CompletionClientFactory",
    "OpenAICompletionClient",
    # Config loader
    "ModelConfigLoader",
    # Exceptions
    "EXCEPTIONS",
    "AnthropicExceptions",
    "ExInfo",
    # Image processor
    "ImageProcessor",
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
    # Provider detector
    "PROVIDER_ANTHROPIC",
    "PROVIDER_OPENAI",
    "ProviderDetector",
    # Reasoning
    "REASONING_TAG",
    "remove_reasoning_content",
    # Token counter
    "TokenCounter",
    # Utils
    "sanity_check_messages",
    # OpenAI/Ollama transport
    "OllamaClient",
    "adapt_openai_response",
    "adapt_openai_stream",
    "OpenAIExceptions",
    "OPENAI_EXCEPTIONS",
]

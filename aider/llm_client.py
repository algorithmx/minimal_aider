"""
Consolidated LLM client for Anthropic SDK.

This module re-exports all symbols from the new `aider.llm` package.
"""

# Re-export everything from the new llm package
from aider.llm import (  # noqa: F401
    # Adapters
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
    # Client
    AnthropicClient,
    request_timeout,
    # Exceptions
    EXCEPTIONS,
    AnthropicExceptions,
    ExInfo,
    # Models
    DEFAULT_MODEL_NAME,
    MODEL_ALIASES,
    MODEL_SETTINGS,
    RETRY_TIMEOUT,
    Model,
    ModelInfoManager,
    ModelSettings,
    model_info_manager,
    register_models,
    # Reasoning
    REASONING_TAG,
    format_reasoning_content,
    remove_reasoning_content,
    replace_reasoning_tags,
    # Utils
    sanity_check_messages,
    # OpenAI/Ollama
    OllamaClient,
    adapt_openai_response,
    adapt_openai_stream,
    OpenAIExceptions,
    OPENAI_EXCEPTIONS,
)

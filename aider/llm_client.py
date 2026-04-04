"""
Consolidated LLM client for Anthropic SDK.

DEPRECATED: This module is kept for backward compatibility.
Please use `aider.llm` package instead:

    from aider.llm import Model, register_models
    from aider.llm.adapters import adapt_response, convert_messages
    from aider.llm.exceptions import AnthropicExceptions

This module now re-exports all symbols from the new `aider.llm` package.
"""

# Re-export everything from the new llm package for backward compatibility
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
    get_client,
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
)

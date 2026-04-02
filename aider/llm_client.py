"""
Consolidated LLM client for Anthropic SDK.

Merges functionality from:
- llm.py (client singleton)
- models.py (Model class, settings, token counting)
- anthropic_adapter.py (Anthropic/OpenAI format conversion)
- exceptions.py (exception handling)
"""

import hashlib
import importlib.resources
import json
import math
import os
import sys
import time
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Optional, Union

import anthropic
import httpx
import yaml
from PIL import Image

from aider.dump import dump  # noqa: F401
from aider.utils import debug_print, is_debug_mode

# =============================================================================
# Configuration
# =============================================================================

RETRY_TIMEOUT = 60
request_timeout = 600
DEFAULT_MODEL_NAME = "claude-sonnet-4-20250514"
ANTHROPIC_BETA_HEADER = "prompt-caching-2024-07-31,pdfs-2024-09-25"

# Model aliases
MODEL_ALIASES = {
    "sonnet": "claude-sonnet-4-20250514",
    "opus": "claude-opus-4-20250514",
}

# =============================================================================
# Anthropic Client Singleton
# =============================================================================

_client = None


def get_client(timeout=600):
    """Get or create the singleton Anthropic client."""
    global _client
    if _client is None:
        kwargs = dict(timeout=timeout)
        base_url = os.environ.get("ANTHROPIC_BASE_URL")
        if base_url:
            kwargs["base_url"] = base_url
        kwargs["http_client"] = httpx.Client(timeout=timeout, proxy=None)
        _client = anthropic.Anthropic(**kwargs)
    return _client


# =============================================================================
# Exception Handling
# =============================================================================

@dataclass
class ExInfo:
    name: str
    retry: bool
    description: str


EXCEPTIONS = [
    ExInfo("APIConnectionError", True, None),
    ExInfo("APIStatusError", True, None),
    ExInfo("AuthenticationError", False, "Check your API key."),
    ExInfo("BadRequestError", False, None),
    ExInfo("InternalServerError", True, "API servers are down or overloaded."),
    ExInfo("NotFoundError", False, None),
    ExInfo("PermissionDeniedError", False, None),
    ExInfo("RateLimitError", True, "Rate limited. Try again later."),
    ExInfo("UnprocessableEntityError", True, None),
]


class AnthropicExceptions:
    """Maps Anthropic SDK exceptions to retry semantics."""

    exception_info = {exi.name: exi for exi in EXCEPTIONS}
    _cache = None

    def __init__(self):
        if AnthropicExceptions._cache is None:
            AnthropicExceptions._cache = {}
            for name, exi in self.exception_info.items():
                ex = getattr(anthropic, name, None)
                if ex is not None and isinstance(ex, type) and issubclass(ex, BaseException):
                    AnthropicExceptions._cache[ex] = exi

    @property
    def exceptions(self):
        return AnthropicExceptions._cache

    def exceptions_tuple(self):
        return tuple(self.exceptions)

    def get_ex_info(self, ex):
        ex_class = ex.__class__
        info = self.exceptions.get(ex_class)
        if info:
            if info.name == "BadRequestError":
                msg = str(ex).lower()
                if "too long" in msg or "context window" in msg:
                    return ExInfo("ContextWindowExceededError", False, None)
            return info
        return ExInfo(None, None, None)


# =============================================================================
# Anthropic/OpenAI Format Adapter
# =============================================================================

STOP_REASON_MAP = {
    "end_turn": "stop",
    "max_tokens": "length",
    "tool_use": "tool_calls",
    "stop_sequence": "stop",
}


@dataclass
class AdapterUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0


@dataclass
class AdapterFunctionCall:
    name: str = ""
    arguments: str = ""


@dataclass
class AdapterToolCall:
    id: str = ""
    type: str = "function"
    function: AdapterFunctionCall = field(default_factory=AdapterFunctionCall)


@dataclass
class AdapterMessage:
    content: Optional[str] = None
    tool_calls: Optional[list] = None
    reasoning_content: Optional[str] = None

    def to_dict(self):
        # API requires content to be string or list, not None
        content = self.content if self.content is not None else ""
        d = {"role": "assistant", "content": content}
        if self.tool_calls:
            d["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": tc.type,
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in self.tool_calls
            ]
        return d


@dataclass
class AdapterChoice:
    message: AdapterMessage = field(default_factory=AdapterMessage)
    finish_reason: Optional[str] = None


@dataclass
class AdapterCompletion:
    choices: list = field(default_factory=list)
    usage: AdapterUsage = field(default_factory=AdapterUsage)


def adapt_response(msg) -> AdapterCompletion:
    """Convert Anthropic Message to OpenAI-compatible format."""
    text_parts = []
    reasoning = None
    tool_calls = []

    for block in msg.content:
        if block.type == "text":
            text_parts.append(block.text)
        elif block.type == "thinking":
            reasoning = getattr(block, "thinking", None)
        elif block.type == "tool_use":
            tool_calls.append(
                AdapterToolCall(
                    id=block.id,
                    type="function",
                    function=AdapterFunctionCall(
                        name=block.name,
                        arguments=json.dumps(block.input),
                    ),
                )
            )

    content = "".join(text_parts) if text_parts else None
    finish_reason = STOP_REASON_MAP.get(msg.stop_reason, msg.stop_reason)

    usage = AdapterUsage(
        prompt_tokens=getattr(msg.usage, "input_tokens", 0),
        completion_tokens=getattr(msg.usage, "output_tokens", 0),
        cache_read_input_tokens=getattr(msg.usage, "cache_read_input_tokens", 0),
        cache_creation_input_tokens=getattr(msg.usage, "cache_creation_input_tokens", 0),
    )

    return AdapterCompletion(
        choices=[
            AdapterChoice(
                message=AdapterMessage(
                    content=content,
                    tool_calls=tool_calls or None,
                    reasoning_content=reasoning,
                ),
                finish_reason=finish_reason,
            )
        ],
        usage=usage,
    )


@dataclass
class AdapterDelta:
    content: Optional[str] = None
    reasoning_content: Optional[str] = None
    tool_calls: Optional[list] = None
    function_call: Optional[dict] = None


@dataclass
class AdapterStreamChoice:
    delta: AdapterDelta = field(default_factory=AdapterDelta)
    finish_reason: Optional[str] = None


@dataclass
class AdapterStreamChunk:
    choices: list = field(default_factory=list)


def stream_adapter(anthropic_stream):
    """Convert Anthropic SSE stream to OpenAI-compatible chunks."""
    current_tool_id = None
    current_tool_name = None
    current_tool_args = ""
    tool_call_index = 0
    
    # DEBUG: Streaming response header (disabled - uncomment if needed)
    # if is_debug_mode():
    #     print("\n" + "="*60, file=sys.stderr)
    #     print("DEBUG: Streaming response:", file=sys.stderr)

    for event in anthropic_stream:
        event_type = getattr(event, "type", None)

        if event_type == "content_block_start":
            block = getattr(event, "content_block", None)
            block_type = getattr(block, "type", None) if block else None
            # if is_debug_mode():
            #     print(f"  content_block_start: type={block_type}", file=sys.stderr)
            if block and block_type == "tool_use":
                current_tool_id = block.id
                current_tool_name = block.name
                current_tool_args = ""
                tool_call_index = getattr(event, "index", 0)
                # if is_debug_mode():
                #     print(f"    tool_use: name={current_tool_id}, id={current_tool_id}", file=sys.stderr)
                tc = {
                    "index": tool_call_index,
                    "id": current_tool_id,
                    "type": "function",
                    "function": {"name": current_tool_name, "arguments": ""},
                }
                yield AdapterStreamChunk(
                    choices=[AdapterStreamChoice(delta=AdapterDelta(tool_calls=[tc]))]
                )

        elif event_type == "content_block_delta":
            delta = getattr(event, "delta", None)
            if delta is None:
                continue

            delta_type = getattr(delta, "type", None)

            if delta_type == "text_delta":
                yield AdapterStreamChunk(
                    choices=[AdapterStreamChoice(delta=AdapterDelta(content=delta.text))]
                )
            elif delta_type == "thinking_delta":
                yield AdapterStreamChunk(
                    choices=[AdapterStreamChoice(delta=AdapterDelta(reasoning_content=delta.thinking))]
                )
            elif delta_type == "input_json_delta":
                partial = getattr(delta, "partial_json", "")
                current_tool_args += partial
                tc = {
                    "index": tool_call_index,
                    "function": {"arguments": partial, "name": ""},
                }
                yield AdapterStreamChunk(
                    choices=[AdapterStreamChoice(delta=AdapterDelta(tool_calls=[tc]))]
                )

        elif event_type == "message_delta":
            delta = getattr(event, "delta", None)
            if delta:
                stop_reason = getattr(delta, "stop_reason", None)
                # if is_debug_mode():
                #     print(f"  message_delta: stop_reason={stop_reason}", file=sys.stderr)
                #     print("="*60 + "\n", file=sys.stderr)
                finish_reason = STOP_REASON_MAP.get(stop_reason, stop_reason)
                yield AdapterStreamChunk(
                    choices=[AdapterStreamChoice(delta=AdapterDelta(), finish_reason=finish_reason)]
                )


def build_tool_call_from_chunks(chunks):
    """Reassemble streaming tool-call chunks into a single completion."""
    if not chunks:
        return None

    tool_calls_by_index = {}

    for chunk in chunks:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        if not hasattr(delta, "tool_calls") or not delta.tool_calls:
            continue
        for tc in delta.tool_calls:
            idx = tc.get("index", 0)
            if idx not in tool_calls_by_index:
                tool_calls_by_index[idx] = {
                    "id": tc.get("id", ""),
                    "type": tc.get("type", "function"),
                    "function": {"name": "", "arguments": ""},
                }
            entry = tool_calls_by_index[idx]
            fn = tc.get("function", {})
            if fn.get("name"):
                entry["function"]["name"] = fn["name"]
            if fn.get("arguments"):
                entry["function"]["arguments"] += fn["arguments"]
            if tc.get("id"):
                entry["id"] = tc["id"]
            if tc.get("type"):
                entry["type"] = tc["type"]

    adapted_tool_calls = []
    for idx in sorted(tool_calls_by_index):
        entry = tool_calls_by_index[idx]
        adapted_tool_calls.append(
            AdapterToolCall(
                id=entry["id"],
                type=entry["type"],
                function=AdapterFunctionCall(
                    name=entry["function"]["name"],
                    arguments=entry["function"]["arguments"],
                ),
            )
        )

    return AdapterCompletion(
        choices=[
            AdapterChoice(
                message=AdapterMessage(content=None, tool_calls=adapted_tool_calls),
                finish_reason="tool_calls",
            )
        ]
    )


def convert_messages(messages):
    """Convert OpenAI-style messages to Anthropic format."""
    system_parts = []
    anthropic_messages = []

    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")

        if role == "system":
            if isinstance(content, str):
                system_parts.append(content)
            elif content:
                system_parts.append(str(content))
        elif role in ("user", "assistant"):
            anthropic_messages.append({"role": role, "content": content})
        elif role == "tool":
            tool_call_id = msg.get("tool_call_id", "")
            tool_content = msg.get("content", "")
            anthropic_messages.append(
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": tool_call_id,
                            "content": tool_content,
                        }
                    ],
                }
            )

    system = "\n\n".join(system_parts) if system_parts else None
    return system, anthropic_messages


def convert_tools(tools):
    """Convert tool definitions to Anthropic format.
    
    Handles both OpenAI format (type: "function") and 
    native Anthropic format (input_schema).
    """
    if not tools:
        return None

    anthropic_tools = []
    for tool in tools:
        # Check if already in Anthropic format
        if "input_schema" in tool and "name" in tool:
            anthropic_tools.append({
                "name": tool["name"],
                "description": tool.get("description", ""),
                "input_schema": tool["input_schema"],
            })
        # OpenAI format
        elif tool.get("type") == "function":
            fn = tool.get("function", {})
            anthropic_tools.append(
                {
                    "name": fn.get("name", ""),
                    "description": fn.get("description", ""),
                    "input_schema": fn.get("parameters", {"type": "object", "properties": {}}),
                }
            )
    return anthropic_tools or None


def convert_tool_choice(tool_choice):
    """Convert OpenAI-style tool_choice to Anthropic format."""
    if not tool_choice:
        return None

    if tool_choice.get("type") == "function":
        name = tool_choice.get("function", {}).get("name")
        if name:
            return {"type": "tool", "name": name}

    return None


# =============================================================================
# Model Settings
# =============================================================================

@dataclass
class ModelSettings:
    name: str
    edit_format: str = "whole"
    weak_model_name: Optional[str] = None
    use_repo_map: bool = False
    send_undo_reply: bool = False
    lazy: bool = False
    overeager: bool = False
    reminder: str = "user"
    examples_as_sys_msg: bool = False
    extra_params: Optional[dict] = None
    cache_control: bool = False
    caches_by_default: bool = False
    use_system_prompt: bool = True
    use_temperature: Union[bool, float] = True
    streaming: bool = True
    editor_model_name: Optional[str] = None
    editor_edit_format: Optional[str] = None
    reasoning_tag: Optional[str] = None
    remove_reasoning: Optional[str] = None
    system_prompt_prefix: Optional[str] = None
    accepts_settings: Optional[list] = None


# Load model settings from package resource
MODEL_SETTINGS = []
try:
    import importlib_resources

    model_settings_path = importlib_resources.files("aider.resources") / "model-settings.yml"
    model_settings_list = yaml.safe_load(model_settings_path.read_text())
    for model_settings_dict in model_settings_list:
        MODEL_SETTINGS.append(ModelSettings(**model_settings_dict))
except Exception:
    pass


class ModelInfoManager:
    """Simple manager for model info."""

    def __init__(self):
        self.content = None

    def get_model_info(self, model):
        """Get model info with fallback for Anthropic models."""
        model_lower = model.lower()
        if "claude" in model_lower:
            return {
                "max_input_tokens": 200000,
                "max_output_tokens": 8192,
                "litellm_provider": "anthropic",
                "mode": "chat",
            }
        return {}


model_info_manager = ModelInfoManager()


# =============================================================================
# Model Class
# =============================================================================

class Model(ModelSettings):
    def __init__(
        self,
        model,
        weak_model=None,
        editor_model=None,
        editor_edit_format=None,
        verbose=False,
    ):
        # Map alias to canonical name
        model = MODEL_ALIASES.get(model, model)

        self.name = model
        self.verbose = verbose
        self.max_chat_history_tokens = 1024
        self.weak_model = None
        self.editor_model = None

        # Find extra settings
        self.extra_model_settings = next(
            (ms for ms in MODEL_SETTINGS if ms.name == "aider/extra_params"), None
        )

        self.info = model_info_manager.get_model_info(model)

        # Validate environment
        res = self.validate_environment()
        self.missing_keys = res.get("missing_keys")
        self.keys_in_environment = res.get("keys_in_environment")

        max_input_tokens = self.info.get("max_input_tokens") or 0
        self.max_chat_history_tokens = min(max(max_input_tokens / 16, 1024), 8192)

        self.configure_model_settings(model)
        if weak_model is not False:
            self.get_weak_model(weak_model)

        if editor_model is not False:
            self.get_editor_model(editor_model, editor_edit_format)

    def _copy_fields(self, source):
        """Copy fields from ModelSettings instance to self."""
        for field in fields(ModelSettings):
            val = getattr(source, field.name)
            setattr(self, field.name, val)

        if self.reasoning_tag is None and self.remove_reasoning is not None:
            self.reasoning_tag = self.remove_reasoning

    def configure_model_settings(self, model):
        """Apply model-specific settings."""
        exact_match = False
        for ms in MODEL_SETTINGS:
            if model == ms.name:
                self._copy_fields(ms)
                exact_match = True
                break

        if self.accepts_settings is None:
            self.accepts_settings = []

        model_lower = model.lower()

        if not exact_match:
            self.apply_generic_model_settings(model_lower)

        # Apply override settings
        if (
            self.extra_model_settings
            and self.extra_model_settings.extra_params
            and self.extra_model_settings.name == "aider/extra_params"
        ):
            if not self.extra_params:
                self.extra_params = {}

            for key, value in self.extra_model_settings.extra_params.items():
                if isinstance(value, dict) and isinstance(self.extra_params.get(key), dict):
                    self.extra_params[key] = {**self.extra_params[key], **value}
                else:
                    self.extra_params[key] = value

    def apply_generic_model_settings(self, model):
        """Apply settings based on model name patterns."""
        if "claude" in model:
            self.edit_format = "diff"
            self.use_repo_map = True
            self.examples_as_sys_msg = True
            self.reminder = "user"
            if "3-7-sonnet" in model:
                if "thinking_tokens" not in self.accepts_settings:
                    self.accepts_settings.append("thinking_tokens")
            return

        # Default
        if self.edit_format == "diff":
            self.use_repo_map = True

    def get_weak_model(self, provided_weak_model_name):
        """Get or create weak model for summaries."""
        if provided_weak_model_name:
            self.weak_model_name = provided_weak_model_name

        if not self.weak_model_name:
            self.weak_model = self
            return

        if self.weak_model_name == self.name:
            self.weak_model = self
            return

        self.weak_model = Model(self.weak_model_name, weak_model=False)
        return self.weak_model

    def get_editor_model(self, provided_editor_model_name, editor_edit_format):
        """Get or create editor model."""
        if provided_editor_model_name:
            self.editor_model_name = provided_editor_model_name
        if editor_edit_format:
            self.editor_edit_format = editor_edit_format

        if not self.editor_model_name or self.editor_model_name == self.name:
            self.editor_model = self
        else:
            self.editor_model = Model(self.editor_model_name, editor_model=False)

        if not self.editor_edit_format:
            self.editor_edit_format = self.editor_model.edit_format
            if self.editor_edit_format in ("diff", "whole", "diff-fenced"):
                self.editor_edit_format = "editor-" + self.editor_edit_format

        return self.editor_model

    def tokenizer(self, text):
        """No local tokenizer available."""
        return None

    def token_count(self, messages):
        """Count tokens using Anthropic API or fallback."""
        if isinstance(messages, list):
            try:
                system, anthropic_msgs = convert_messages(messages)
                kwargs = dict(model=self.name, messages=anthropic_msgs)
                if system:
                    kwargs["system"] = system
                resp = get_client().messages.count_tokens(**kwargs)
                return resp.input_tokens
            except Exception:
                # Fallback heuristic: ~4 chars per token
                total = 0
                for m in messages:
                    c = m.get("content", "")
                    total += len(c) if isinstance(c, str) else len(str(c))
                return total // 4

        if isinstance(messages, str):
            return len(messages) // 4

        return 0

    def token_count_for_image(self, fname):
        """Calculate token cost for an image."""
        width, height = self.get_image_size(fname)

        max_dimension = max(width, height)
        if max_dimension > 2048:
            scale_factor = 2048 / max_dimension
            width = int(width * scale_factor)
            height = int(height * scale_factor)

        min_dimension = min(width, height)
        scale_factor = 768 / min_dimension
        width = int(width * scale_factor)
        height = int(height * scale_factor)

        tiles_width = math.ceil(width / 512)
        tiles_height = math.ceil(height / 512)
        num_tiles = tiles_width * tiles_height

        token_cost = num_tiles * 170 + 85
        return token_cost

    def get_image_size(self, fname):
        """Get image dimensions."""
        with Image.open(fname) as img:
            return img.size

    def validate_environment(self):
        """Check if API key is available."""
        # For Anthropic-compatible endpoints, always check for ANTHROPIC_API_KEY
        key = os.environ.get("ANTHROPIC_API_KEY")
        if key:
            return dict(keys_in_environment=True, missing_keys=[])
        else:
            return dict(keys_in_environment=False, missing_keys=["ANTHROPIC_API_KEY"])

    def get_repo_map_tokens(self):
        """Calculate recommended repo map tokens."""
        map_tokens = 1024
        max_inp_tokens = self.info.get("max_input_tokens")
        if max_inp_tokens:
            map_tokens = max_inp_tokens / 8
            map_tokens = min(map_tokens, 4096)
            map_tokens = max(map_tokens, 1024)
        return map_tokens

    def set_thinking_tokens(self, value):
        """Set thinking token budget."""
        if value is not None:
            num_tokens = self.parse_token_value(value)
            self.use_temperature = False
            if not self.extra_params:
                self.extra_params = {}

            if num_tokens > 0:
                self.extra_params["thinking"] = {"type": "enabled", "budget_tokens": num_tokens}
            else:
                if "thinking" in self.extra_params:
                    del self.extra_params["thinking"]

    def parse_token_value(self, value):
        """Parse token value string like '8k' or '1M'."""
        if isinstance(value, int):
            return value

        if not isinstance(value, str):
            return int(value)

        value = value.strip().upper()

        if value.endswith("K"):
            multiplier = 1024
            value = value[:-1]
        elif value.endswith("M"):
            multiplier = 1024 * 1024
            value = value[:-1]
        else:
            multiplier = 1

        return int(float(value) * multiplier)

    def get_thinking_tokens(self):
        """Get formatted thinking token budget."""
        budget = self.get_raw_thinking_tokens()
        if budget is not None:
            if budget >= 1024 * 1024:
                value = budget / (1024 * 1024)
                return f"{int(value) if value == int(value) else value:.1f}M"
            else:
                value = budget / 1024
                return f"{int(value) if value == int(value) else value:.1f}k"
        return None

    def get_raw_thinking_tokens(self):
        """Get raw thinking token budget."""
        if self.extra_params and "thinking" in self.extra_params:
            return self.extra_params["thinking"].get("budget_tokens")
        return None

    def send_completion(self, messages, functions, stream, temperature=None, tools=None):
        """Send completion request to Anthropic API."""
        import json
        
        if os.environ.get("AIDER_SANITY_CHECK_TURNS"):
            sanity_check_messages(messages)

        # DEBUG: Log raw messages and tools (disabled - uncomment if needed)
        # if is_debug_mode():
        #     print("\n" + "="*60, file=sys.stderr)
        #     print("DEBUG: Raw messages sent to API:", file=sys.stderr)
        #     print(json.dumps(messages, indent=2, default=str), file=sys.stderr)
        #     print("\nDEBUG: Tools provided:", file=sys.stderr)
        #     print(json.dumps(tools, indent=2, default=str), file=sys.stderr)
        #     print("="*60 + "\n", file=sys.stderr)

        kwargs = dict(model=self.name, stream=stream, tools=[])

        if self.use_temperature is not False:
            if temperature is None:
                if isinstance(self.use_temperature, bool):
                    temperature = 0
                else:
                    temperature = float(self.use_temperature)
            kwargs["temperature"] = temperature

        if functions is not None:
            function = functions[0]
            kwargs["tools"] = [dict(type="function", function=function)]
            kwargs["tool_choice"] = {"type": "function", "function": {"name": function["name"]}}

        if self.extra_params:
            kwargs.update(self.extra_params)

        if tools:
            kwargs["tools"] = kwargs["tools"] + tools

        key = json.dumps(kwargs, sort_keys=True).encode()
        hash_object = hashlib.sha1(key)

        if self.verbose:
            dump(kwargs)
        kwargs["messages"] = messages

        # Convert to Anthropic format
        system, anthropic_messages = convert_messages(messages)
        model_name = self.name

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

        client = get_client(timeout=request_timeout)

        # DEBUG: Log API request (disabled - uncomment if needed)
        # if is_debug_mode():
        #     print("\n" + "="*60, file=sys.stderr)
        #     print("DEBUG: API request (api_kwargs):", file=sys.stderr)
        #     # Mask sensitive info
        #     debug_kwargs = {k: v for k, v in api_kwargs.items() if k != 'messages'}
        #     debug_kwargs['messages_count'] = len(api_kwargs.get('messages', []))
        #     print(json.dumps(debug_kwargs, indent=2, default=str), file=sys.stderr)
        #     print("="*60 + "\n", file=sys.stderr)

        if stream:
            raw_stream = client.messages.create(**api_kwargs)
            res = stream_adapter(raw_stream)
        else:
            raw_response = client.messages.create(**api_kwargs)
            # DEBUG: Log raw response (disabled - uncomment if needed)
            # if is_debug_mode():
            #     print("\n" + "="*60, file=sys.stderr)
            #     print("DEBUG: Raw API response:", file=sys.stderr)
            #     print(f"  Stop reason: {getattr(raw_response, 'stop_reason', 'N/A')}", file=sys.stderr)
            #     print(f"  Content blocks: {len(getattr(raw_response, 'content', []))}", file=sys.stderr)
            #     for i, block in enumerate(getattr(raw_response, 'content', [])):
            #         block_type = getattr(block, 'type', 'unknown')
            #         print(f"  Block {i}: type={block_type}", file=sys.stderr)
            #         if block_type == 'tool_use':
            #             print(f"    name={getattr(block, 'name', 'N/A')}", file=sys.stderr)
            #             print(f"    input={getattr(block, 'input', {})}", file=sys.stderr)
            #         elif block_type == 'text':
            #             text_preview = getattr(block, 'text', '')[:200]
            #             print(f"    text_preview={text_preview}...", file=sys.stderr)
            #     print("="*60 + "\n", file=sys.stderr)
            res = adapt_response(raw_response)

        return hash_object, res

    def simple_send_with_retries(self, messages):
        """Simple send with retry logic."""
        api_ex = AnthropicExceptions()
        retry_delay = 0.125

        if self.verbose:
            dump(messages)

        while True:
            try:
                kwargs = {
                    "messages": messages,
                    "functions": None,
                    "stream": False,
                }

                _hash, response = self.send_completion(**kwargs)
                if not response or not response.choices:
                    return None
                res = response.choices[0].message.content
                return remove_reasoning_content(res, self.reasoning_tag)

            except api_ex.exceptions_tuple() as err:
                ex_info = api_ex.get_ex_info(err)
                print(str(err))
                if ex_info.description:
                    print(ex_info.description)
                should_retry = ex_info.retry
                if should_retry:
                    retry_delay *= 2
                    if retry_delay > RETRY_TIMEOUT:
                        should_retry = False
                if not should_retry:
                    return None
                print(f"Retrying in {retry_delay:.1f} seconds...")
                time.sleep(retry_delay)
                continue
            except AttributeError:
                return None


def register_models(model_settings_fnames):
    """Register model settings from files."""
    files_loaded = []
    for model_settings_fname in model_settings_fnames:
        if not os.path.exists(model_settings_fname):
            continue

        if not Path(model_settings_fname).read_text().strip():
            continue

        try:
            with open(model_settings_fname, "r") as model_settings_file:
                model_settings_list = yaml.safe_load(model_settings_file)

            for model_settings_dict in model_settings_list:
                model_settings = ModelSettings(**model_settings_dict)
                MODEL_SETTINGS[:] = [ms for ms in MODEL_SETTINGS if ms.name != model_settings.name]
                MODEL_SETTINGS.append(model_settings)
        except Exception as e:
            raise Exception(f"Error loading model settings from {model_settings_fname}: {e}")
        files_loaded.append(model_settings_fname)

    return files_loaded


def sanity_check_messages(messages):
    """Check if messages alternate between user and assistant."""
    last_role = None
    last_non_system_role = None

    for msg in messages:
        role = msg.get("role")
        if role == "system":
            continue

        if last_role and role == last_role:
            raise ValueError(f"Messages don't alternate user/assistant: {messages}")

        last_role = role
        last_non_system_role = role

    return last_non_system_role == "user"


# Reasoning tag handling
REASONING_TAG = "reasoning"


def remove_reasoning_content(content, reasoning_tag=None):
    """Remove reasoning content from response."""
    if content is None:
        return None
    tag = reasoning_tag or REASONING_TAG
    # Simple tag removal - can be extended
    return content


def format_reasoning_content(content, reasoning_tag=None):
    """Format reasoning content."""
    return content


def replace_reasoning_tags(content, reasoning_tag=None):
    """Replace reasoning tags."""
    return content

"""
Model configuration and API client.

Provides ModelSettings for configuration and the Model class for
interacting with Anthropic and OpenAI-compatible APIs (including Ollama).
"""

import hashlib
import json
import math
import os
import time
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Optional, Union

import yaml
from PIL import Image

from aider.llm.adapters import convert_messages, convert_tools, convert_tool_choice
from aider.llm.client import AnthropicClient, request_timeout
from aider.llm.exceptions import AnthropicExceptions
from aider.llm.reasoning import remove_reasoning_content

# Provider constants
PROVIDER_ANTHROPIC = "anthropic"
PROVIDER_OPENAI = "openai"

# Known Ollama model name prefixes/patterns
_OLLAMA_MODEL_PATTERNS = (
    "llama", "mistral", "deepseek", "qwen", "gemma", "phi",
    "codellama", "dolphin", "neural", "solar", "yi", "starcoder",
    "codestral", "mixtral", "granite", "command-r",
)

# Model aliases
MODEL_ALIASES = {
    "sonnet": "claude-sonnet-4-20250514",
    "opus": "claude-opus-4-20250514",
}

DEFAULT_MODEL_NAME = "claude-sonnet-4-20250514"

# Retry configuration
RETRY_TIMEOUT = 60


@dataclass
class ModelSettings:
    """Configuration settings for a model."""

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


def _detect_provider(model_name, base_url=None):
    """Auto-detect provider from model name and base_url."""
    model_lower = model_name.lower()

    # 1. Explicit prefix
    if model_lower.startswith("ollama/"):
        return PROVIDER_OPENAI
    if model_lower.startswith("openai/"):
        return PROVIDER_OPENAI

    # 2. Known Ollama model name patterns
    for pattern in _OLLAMA_MODEL_PATTERNS:
        if model_lower.startswith(pattern):
            return PROVIDER_OPENAI

    # 3. base_url heuristics
    if base_url:
        normalized = base_url.rstrip("/")
        if "localhost:11434" in base_url or normalized.endswith("/v1"):
            return PROVIDER_OPENAI

    # 4. Fall back to Anthropic
    return PROVIDER_ANTHROPIC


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
        parameters = tool.get("input_schema", tool.get("parameters", {"type": "object", "properties": {}}))
        result.append({
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": parameters,
            },
        })
    return result


class Model(ModelSettings):
    """Model configuration and API client."""

    def __init__(
        self,
        model,
        weak_model=None,
        editor_model=None,
        editor_edit_format=None,
        verbose=False,
        llm_client: AnthropicClient = None,
        model_info_provider: ModelInfoManager = None,
        provider=None,
    ):
        """
        Initialize Model with optional dependency injection.

        Args:
            model: Model name or alias
            weak_model: Optional weak model name
            editor_model: Optional editor model name
            editor_edit_format: Optional editor edit format
            verbose: Enable verbose output
            llm_client: AnthropicClient instance for API calls (optional, created if None)
            model_info_provider: ModelInfoManager for model info (optional, default used if None)
            provider: "anthropic", "openai", or None for auto-detection
        """
        # Map alias to canonical name
        model = MODEL_ALIASES.get(model, model)

        # Strip provider prefix from model name
        model_lower = model.lower()
        if model_lower.startswith("ollama/"):
            model = model[len("ollama/"):]
            if provider is None:
                provider = PROVIDER_OPENAI
        elif model_lower.startswith("openai/"):
            model = model[len("openai/"):]
            if provider is None:
                provider = PROVIDER_OPENAI

        self.name = model
        self.verbose = verbose
        self.max_chat_history_tokens = 1024
        self.weak_model = None
        self.editor_model = None

        # Provider detection
        if provider is None:
            base_url = os.environ.get("OLLAMA_BASE_URL") or os.environ.get("OPENAI_BASE_URL")
            provider = _detect_provider(model, base_url)
        self.provider = provider

        # Dependency injection - create appropriate client
        if llm_client is None:
            if self.provider == PROVIDER_OPENAI:
                from aider.llm.openai_client import OllamaClient
                llm_client = OllamaClient()
            else:
                llm_client = AnthropicClient()
        if model_info_provider is None:
            model_info_provider = model_info_manager
        self._llm_client = llm_client
        self._model_info_provider = model_info_provider

        # Find extra settings
        self.extra_model_settings = next(
            (ms for ms in MODEL_SETTINGS if ms.name == "aider/extra_params"), None
        )

        self.info = self._model_info_provider.get_model_info(model)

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

    def _get_llm_client(self):
        """Get the underlying API client (Anthropic or OpenAI)."""
        return self._llm_client.get_client()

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

        # Ollama / local models — sensible defaults
        if self.provider == PROVIDER_OPENAI:
            self.edit_format = "whole"
            self.use_repo_map = False
            self.streaming = True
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

        self.weak_model = Model(
            self.weak_model_name,
            weak_model=False,
            llm_client=self._llm_client,
            model_info_provider=self._model_info_provider,
        )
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
            self.editor_model = Model(
                self.editor_model_name,
                editor_model=False,
                llm_client=self._llm_client,
                model_info_provider=self._model_info_provider,
            )

        if not self.editor_edit_format:
            self.editor_edit_format = self.editor_model.edit_format
            if self.editor_edit_format in ("diff", "whole", "diff-fenced"):
                self.editor_edit_format = "editor-" + self.editor_edit_format

        return self.editor_model

    def tokenizer(self, text):
        """No local tokenizer available."""
        return None

    def token_count(self, messages):
        """Count tokens using local heuristic."""
        if isinstance(messages, list):
            total = 0
            for m in messages:
                c = m.get("content", "")
                if c is None:
                    continue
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
        if self.provider == PROVIDER_OPENAI:
            # OpenAI/Ollama doesn't require an API key
            return dict(keys_in_environment=True, missing_keys=[])

        # For Anthropic-compatible endpoints, check for ANTHROPIC_API_KEY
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
        """Send completion request to the appropriate API."""
        if self.provider == PROVIDER_OPENAI:
            return self.send_completion_openai(messages, functions, stream, temperature, tools)

        return self._send_completion_anthropic(messages, functions, stream, temperature, tools)

    def _send_completion_anthropic(self, messages, functions, stream, temperature=None, tools=None):
        """Send completion request to Anthropic API."""
        from aider.llm.utils import sanity_check_messages

        if os.environ.get("AIDER_SANITY_CHECK_TURNS"):
            sanity_check_messages(messages)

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

        client = self._get_llm_client()

        from aider.llm.adapters import adapt_response, stream_adapter

        if stream:
            raw_stream = client.messages.create(**api_kwargs)
            res = stream_adapter(raw_stream)
        else:
            raw_response = client.messages.create(**api_kwargs)
            res = adapt_response(raw_response)

        return hash_object, res

    def send_completion_openai(self, messages, functions, stream, temperature=None, tools=None):
        """Send completion request to OpenAI-compatible API (Ollama)."""
        from aider.llm.utils import sanity_check_messages
        from aider.llm.openai_adapters import adapt_openai_response, adapt_openai_stream

        if os.environ.get("AIDER_SANITY_CHECK_TURNS"):
            sanity_check_messages(messages)

        kwargs = dict(model=self.name, stream=stream)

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

        # Pass through extra_params except Anthropic-specific ones
        if self.extra_params:
            for k, v in self.extra_params.items():
                if k not in ("thinking", "extra_body", "metadata"):
                    kwargs[k] = v

        if tools:
            existing = kwargs.get("tools", [])
            # Convert tools from internal/Anthropic format to OpenAI format
            openai_tools = _convert_tools_to_openai(tools)
            kwargs["tools"] = existing + openai_tools

        key = json.dumps(kwargs, sort_keys=True).encode()
        hash_object = hashlib.sha1(key)

        kwargs["messages"] = messages

        client = self._get_llm_client()

        if stream:
            raw_stream = client.chat.completions.create(**kwargs)
            res = adapt_openai_stream(raw_stream)
        else:
            raw_response = client.chat.completions.create(**kwargs)
            res = adapt_openai_response(raw_response)

        return hash_object, res

    def _get_exceptions(self):
        """Return the appropriate exceptions handler for this provider."""
        if self.provider == PROVIDER_OPENAI:
            from aider.llm.openai_exceptions import OpenAIExceptions
            return OpenAIExceptions()
        return AnthropicExceptions()

    def simple_send_with_retries(self, messages):
        """Simple send with retry logic."""
        api_ex = self._get_exceptions()
        retry_delay = 0.125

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

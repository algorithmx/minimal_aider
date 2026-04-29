"""
Model configuration and API client.

Provides ModelSettings for configuration and the Model class for
interacting with Anthropic and OpenAI-compatible APIs (including Ollama).
"""

import os
from dataclasses import dataclass, field, fields
from typing import Optional, Union

from aider.llm.completion_client import CompletionClientFactory
from aider.llm.config_loader import ModelConfigLoader
from aider.llm.exceptions import AnthropicExceptions
from aider.llm.image_processor import ImageProcessor
from aider.llm.provider_detector import PROVIDER_ANTHROPIC, PROVIDER_OPENAI, ProviderDetector
from aider.llm.token_counter import TokenCounter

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


# Module-level config loader for backward-compatible mutable state
_config_loader = ModelConfigLoader()
_config_loader.load_defaults()
MODEL_SETTINGS = _config_loader._settings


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


class Model:
    """Model configuration and API client facade."""

    def __init__(
        self,
        model,
        weak_model=None,
        editor_model=None,
        editor_edit_format=None,
        verbose=False,
        llm_client=None,
        model_info_provider=None,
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
            llm_client: AnthropicClient or OllamaClient wrapper (optional, created if None)
            model_info_provider: ModelInfoManager for model info (optional, default used if None)
            provider: "anthropic", "openai", or None for auto-detection
        """
        # Map alias to canonical name
        model = MODEL_ALIASES.get(model, model)

        # Strip provider prefix from model name
        clean_name, detected_provider = ProviderDetector.strip_prefix(model)
        if provider is None:
            provider = detected_provider

        # Final provider detection
        if provider is None:
            base_url = os.environ.get("OLLAMA_BASE_URL") or os.environ.get("OPENAI_BASE_URL")
            provider = ProviderDetector.detect(clean_name, base_url)

        self.settings = ModelSettings(name=clean_name)
        self.verbose = verbose
        self.max_chat_history_tokens = 1024
        self.weak_model = None
        self.editor_model = None
        self.provider = provider

        # Apply model-specific settings
        _config_loader.apply_to(self.settings, clean_name, provider)

        # Dependency injection - create appropriate client wrapper
        if llm_client is None:
            if self.provider == PROVIDER_OPENAI:
                from aider.llm.openai_client import OllamaClient
                llm_client = OllamaClient()
            else:
                from aider.llm.client import AnthropicClient
                llm_client = AnthropicClient()
        self._llm_client = llm_client

        factory = CompletionClientFactory()
        self._completion_client = factory.create(provider, llm_client)

        if model_info_provider is None:
            model_info_provider = model_info_manager
        self._model_info_provider = model_info_provider
        self.info = self._model_info_provider.get_model_info(clean_name)

        # Validate environment
        res = self.validate_environment()
        self.missing_keys = res.get("missing_keys")
        self.keys_in_environment = res.get("keys_in_environment")

        max_input_tokens = self.info.get("max_input_tokens") or 0
        self.max_chat_history_tokens = min(max(max_input_tokens / 16, 1024), 8192)

        if weak_model is not False:
            self.get_weak_model(weak_model)

        if editor_model is not False:
            self.get_editor_model(editor_model, editor_edit_format)

    def __getattr__(self, name):
        """Delegate attribute access to underlying settings."""
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self.settings, name)

    def token_count(self, messages):
        """Count tokens using local heuristic."""
        return TokenCounter.count(messages)

    def token_count_for_image(self, fname):
        """Calculate token cost for an image."""
        return ImageProcessor.count_tokens(fname)

    def get_image_size(self, fname):
        """Get image dimensions."""
        return ImageProcessor.get_size(fname)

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
        return self._completion_client.send(
            self, messages, functions, stream, temperature, tools
        )

    def _send_completion_anthropic(self, messages, functions, stream, temperature=None, tools=None):
        """Send completion request to Anthropic API."""
        from aider.llm.completion_client import AnthropicCompletionClient

        client = AnthropicCompletionClient(self._completion_client._client)
        return client.send(self, messages, functions, stream, temperature, tools)

    def send_completion_openai(self, messages, functions, stream, temperature=None, tools=None):
        """Send completion request to OpenAI-compatible API (Ollama)."""
        from aider.llm.completion_client import OpenAICompletionClient

        client = OpenAICompletionClient(self._completion_client._client)
        return client.send(self, messages, functions, stream, temperature, tools)

    def _get_exceptions(self):
        """Return the appropriate exceptions handler for this provider."""
        if self.provider == PROVIDER_OPENAI:
            from aider.llm.openai_exceptions import OpenAIExceptions
            return OpenAIExceptions()
        return AnthropicExceptions()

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


def register_models(model_settings_fnames):
    """Register model settings from files."""
    return _config_loader.register_from_files(model_settings_fnames)


# Backward-compatible re-export
def _detect_provider(model_name, base_url=None):
    """Auto-detect provider from model name and base_url."""
    clean_name, detected = ProviderDetector.strip_prefix(model_name)
    if detected is not None:
        return detected
    return ProviderDetector.detect(clean_name, base_url)

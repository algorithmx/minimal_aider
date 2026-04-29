"""Provider detection from model names and base URLs."""

# Provider constants
PROVIDER_ANTHROPIC = "anthropic"
PROVIDER_OPENAI = "openai"

# Known Ollama model name prefixes/patterns
_OLLAMA_MODEL_PATTERNS = (
    "llama", "mistral", "deepseek", "qwen", "gemma", "phi",
    "codellama", "dolphin", "neural", "solar", "yi", "starcoder",
    "codestral", "mixtral", "granite", "command-r",
)


class ProviderDetector:
    """Auto-detect LLM provider from model name and optional base URL."""

    @staticmethod
    def strip_prefix(model_name: str):
        """Strip provider prefix from model name and detect provider.

        Returns:
            (clean_name, detected_provider_or_none)
        """
        model_lower = model_name.lower()
        if model_lower.startswith("ollama/"):
            return model_name[len("ollama/"):], PROVIDER_OPENAI
        if model_lower.startswith("openai/"):
            return model_name[len("openai/"):], PROVIDER_OPENAI
        return model_name, None

    @staticmethod
    def detect(model_name: str, base_url=None):
        """Auto-detect provider from model name and base_url.

        Args:
            model_name: Canonical model name (prefixes already stripped).
            base_url: Optional API base URL for heuristics.

        Returns:
            PROVIDER_OPENAI or PROVIDER_ANTHROPIC.
        """
        model_lower = model_name.lower()

        # 1. Known Ollama model name patterns
        for pattern in _OLLAMA_MODEL_PATTERNS:
            if model_lower.startswith(pattern):
                return PROVIDER_OPENAI

        # 2. base_url heuristics
        if base_url:
            normalized = base_url.rstrip("/")
            if "localhost:11434" in base_url or normalized.endswith("/v1"):
                return PROVIDER_OPENAI

        # 3. Fall back to Anthropic
        return PROVIDER_ANTHROPIC

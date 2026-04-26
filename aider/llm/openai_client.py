"""
Ollama client using the OpenAI SDK.

Wraps the OpenAI Python SDK to talk to Ollama's OpenAI-compatible
endpoint at localhost:11434/v1.
"""

import os
from typing import Optional

import httpx
import openai


class OllamaClient:
    """
    Ollama client with instance-level state.

    Defaults to Ollama's OpenAI-compatible endpoint at localhost:11434.

    Environment variables:
        OLLAMA_BASE_URL  — base URL (default: http://localhost:11434/v1)
        OLLAMA_API_KEY   — API key (default: "ollama")

    Example:
        client = OllamaClient()
        oai = client.get_client()
    """

    def __init__(
        self,
        timeout: int = 600,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
    ):
        self.timeout = timeout
        self.base_url = base_url or os.environ.get(
            "OLLAMA_BASE_URL", "http://localhost:11434/v1"
        )
        self.api_key = api_key or os.environ.get(
            "OLLAMA_API_KEY", "ollama"
        )
        self._client: Optional[openai.OpenAI] = None

    def get_client(self) -> openai.OpenAI:
        """Get or create the OpenAI SDK client instance."""
        if self._client is None:
            self._client = openai.OpenAI(
                base_url=self.base_url,
                api_key=self.api_key,
                timeout=self.timeout,
                http_client=httpx.Client(timeout=self.timeout, trust_env=False),
            )
        return self._client

    def count_tokens(self, model: str, messages: list, system: Optional[str] = None) -> int:
        """Estimate token count using chars/4 heuristic.

        Ollama does not expose a token-counting endpoint.
        """
        total = 0
        for m in messages:
            c = m.get("content", "")
            if c is None:
                continue
            total += len(c) if isinstance(c, str) else len(str(c))
        if system:
            total += len(system)
        return total // 4

    def clear_client(self) -> None:
        """Clear the cached client instance (useful for testing)."""
        self._client = None

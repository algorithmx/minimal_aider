"""
Anthropic client with configurable instance-level state.

Provides a class-based client for dependency injection:
    from aider.llm.client import AnthropicClient
    client = AnthropicClient(timeout=600, base_url="https://api.example.com")
    anthropic = client.get_client()
"""

import os
from typing import Optional

import anthropic
import httpx

# Default request timeout
request_timeout = 600


class AnthropicClient:
    """
    Configurable Anthropic client with instance-level state.
    
    This class encapsulates all client configuration and state,
    eliminating the need for global variables.
    
    Example:
        client = AnthropicClient(
            timeout=600,
            base_url="https://api.example.com",
            api_key=os.environ.get("ANTHROPIC_API_KEY")
        )
        anthropic = client.get_client()
    """
    
    def __init__(
        self,
        timeout: int = 600,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        http_client: Optional[httpx.Client] = None
    ):
        """
        Initialize the Anthropic client wrapper.
        
        Args:
            timeout: Request timeout in seconds
            base_url: Optional API base URL override
            api_key: Optional API key (defaults to ANTHROPIC_API_KEY env var)
            http_client: Optional custom HTTP client
        """
        self.timeout = timeout
        self.base_url = base_url or os.environ.get("ANTHROPIC_BASE_URL")
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        self._http_client = http_client
        self._client: Optional[anthropic.Anthropic] = None
    
    def get_client(self) -> anthropic.Anthropic:
        """
        Get or create the Anthropic client instance.
        
        Returns:
            Configured Anthropic client
        """
        if self._client is None:
            kwargs = dict(timeout=self.timeout)
            
            if self.base_url:
                kwargs["base_url"] = self.base_url
            
            if self._http_client:
                kwargs["http_client"] = self._http_client
            else:
                kwargs["http_client"] = httpx.Client(timeout=self.timeout, proxy=None)
            
            self._client = anthropic.Anthropic(api_key=self.api_key, auth_token=None, **kwargs)
        
        return self._client
    
    def count_tokens(self, model: str, messages: list, system: Optional[str] = None) -> int:
        """
        Count tokens in messages using the Anthropic API.
        
        Args:
            model: Model name
            messages: List of message dictionaries
            system: Optional system message
            
        Returns:
            Token count
        """
        client = self.get_client()
        kwargs = dict(model=model, messages=messages)
        if system:
            kwargs["system"] = system
        resp = client.messages.count_tokens(**kwargs)
        return resp.input_tokens
    
    def clear_client(self) -> None:
        """Clear the cached client instance (useful for testing)."""
        self._client = None

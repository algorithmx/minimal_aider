"""
Anthropic client singleton.

Provides a singleton instance of the Anthropic client for API communication.
"""

import os

import anthropic
import httpx

# Default request timeout
request_timeout = 600

# Global client instance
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

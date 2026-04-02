import os

import anthropic
import httpx

from aider.dump import dump  # noqa: F401

_client = None


def get_client(timeout=600):
    """Get or create the singleton Anthropic client.

    Configuration is read from environment variables:
      ANTHROPIC_API_KEY   — API authentication key (required)
      ANTHROPIC_BASE_URL  — custom endpoint URL, e.g. "https://open.bigmodel.cn/api/anthropic"
    """
    global _client
    if _client is None:
        kwargs = dict(timeout=timeout)
        base_url = os.environ.get("ANTHROPIC_BASE_URL")
        if base_url:
            kwargs["base_url"] = base_url
        # Provide a plain httpx client so Anthropic doesn't trip over
        # unsupported SOCKS proxies that may be set in the environment.
        kwargs["http_client"] = httpx.Client(timeout=timeout, proxy=None)
        _client = anthropic.Anthropic(**kwargs)
    return _client

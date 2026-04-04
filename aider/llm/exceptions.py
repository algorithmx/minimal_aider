"""
Exception handling for Anthropic SDK.

Provides exception metadata and retry semantics for Anthropic API errors.
"""

from dataclasses import dataclass

import anthropic


@dataclass
class ExInfo:
    """Exception metadata with retry policy."""

    name: str
    retry: bool
    description: str


# Exception definitions with retry policies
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
        """Get the cached exception mapping."""
        return AnthropicExceptions._cache

    def exceptions_tuple(self):
        """Get exceptions as a tuple for catching."""
        return tuple(self.exceptions)

    def get_ex_info(self, ex):
        """Get exception info for a given exception instance."""
        ex_class = ex.__class__
        info = self.exceptions.get(ex_class)
        if info:
            if info.name == "BadRequestError":
                msg = str(ex).lower()
                if "too long" in msg or "context window" in msg:
                    return ExInfo("ContextWindowExceededError", False, None)
            return info
        return ExInfo(None, None, None)

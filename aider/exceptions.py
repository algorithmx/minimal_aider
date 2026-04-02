from dataclasses import dataclass

import anthropic


@dataclass
class ExInfo:
    name: str
    retry: bool
    description: str


# Map Anthropic SDK exception names to retry behavior.
EXCEPTIONS = [
    ExInfo("APIConnectionError", True, None),
    ExInfo("APIStatusError", True, None),
    ExInfo("AuthenticationError", False,
           "The API provider is not able to authenticate you. Check your API key."),
    ExInfo("BadRequestError", False, None),
    ExInfo("InternalServerError", True, "The API provider's servers are down or overloaded."),
    ExInfo("NotFoundError", False, None),
    ExInfo("PermissionDeniedError", False, None),
    ExInfo("RateLimitError", True,
           "The API provider has rate limited you. Try again later or check your quotas."),
    ExInfo("UnprocessableEntityError", True, None),
]

# NOTE: anthropic.Timeout is NOT a BaseException subclass (it's a plain object),
# so we cannot catch it in an `except` clause. Timeout errors come through as
# anthropic.APIConnectionError instead.


class AnthropicExceptions:
    """Maps Anthropic SDK exceptions to retry semantics."""

    exception_info = {exi.name: exi for exi in EXCEPTIONS}
    _cache = None  # class-level cache, loaded once

    def __init__(self):
        if AnthropicExceptions._cache is None:
            AnthropicExceptions._cache = {}
            for name, exi in self.exception_info.items():
                ex = getattr(anthropic, name, None)
                # Only include actual exception classes (BaseException subclasses)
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
            # Special case: BadRequestError with context window message
            if info.name == "BadRequestError":
                msg = str(ex).lower()
                if "too long" in msg or "context window" in msg or "prompt is too long" in msg:
                    return ExInfo("ContextWindowExceededError", False, None)
            return info
        return ExInfo(None, None, None)

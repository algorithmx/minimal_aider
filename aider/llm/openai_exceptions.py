"""
Exception mapping for OpenAI SDK errors.

Translates OpenAI SDK exception types into a unified ExInfo interface
compatible with the retry logic in Model.simple_send_with_retries().
"""

import openai

from aider.llm.exceptions import ExInfo


# Map OpenAI SDK exception class names to retry/label metadata
OPENAI_EXCEPTIONS = {
    "RateLimitError": ExInfo("RateLimitError", retry=True, description="Rate limited — retrying."),
    "AuthenticationError": ExInfo("AuthenticationError", retry=False, description="Authentication failed."),
    "APIConnectionError": ExInfo("APIConnectionError", retry=True, description="Connection error."),
    "APITimeoutError": ExInfo("APITimeoutError", retry=True, description="Request timed out."),
    "InternalServerError": ExInfo("InternalServerError", retry=True, description="Server error."),
    "BadRequestError": ExInfo("BadRequestError", retry=False, description="Bad request."),
}


class OpenAIExceptions:
    """Provides exception info and tuple for OpenAI SDK exceptions."""

    exception_info = OPENAI_EXCEPTIONS
    _cache = None

    def __init__(self):
        if OpenAIExceptions._cache is None:
            OpenAIExceptions._cache = {}
            for name, exi in self.exception_info.items():
                ex = getattr(openai, name, None)
                if ex is not None and isinstance(ex, type) and issubclass(ex, BaseException):
                    OpenAIExceptions._cache[ex] = exi

    @property
    def exceptions(self):
        """Get the cached exception mapping."""
        return OpenAIExceptions._cache

    def exceptions_tuple(self):
        """Get exceptions as a tuple for catching."""
        return tuple(self.exceptions)

    def get_ex_info(self, err):
        """Get ExInfo for an exception instance."""
        # Special case: BadRequestError with context_length → upgrade label
        if isinstance(err, openai.BadRequestError):
            msg = str(err).lower()
            if "context_length" in msg or "context window" in msg or "maximum context" in msg:
                return ExInfo("ContextWindowExceededError", retry=False, description="Context window exceeded.")

        ex_class = err.__class__
        info = self.exceptions.get(ex_class)
        if info:
            return info
        return ExInfo(None, retry=None, description=str(err))

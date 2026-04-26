"""Tests for Model._get_exceptions and provider-specific exception handling."""

from unittest.mock import MagicMock

import pytest

from aider.llm.models import Model, PROVIDER_OPENAI, PROVIDER_ANTHROPIC
from aider.llm.exceptions import AnthropicExceptions
from aider.llm.openai_exceptions import OpenAIExceptions


def _make_openai_err(cls, msg):
    return cls(msg, response=MagicMock(request=MagicMock()), body=None)


def _make_anthropic_err(cls, msg):
    return cls(msg, response=MagicMock(request=MagicMock()), body=None)


class TestModelGetExceptions:
    """Test Model._get_exceptions provider dispatch."""

    def test_openai_provider_returns_openai_exceptions(self):
        model = Model("llama3", provider=PROVIDER_OPENAI)
        assert isinstance(model._get_exceptions(), OpenAIExceptions)

    def test_anthropic_provider_returns_anthropic_exceptions(self):
        model = Model("claude-sonnet-4-20250514", provider=PROVIDER_ANTHROPIC)
        assert isinstance(model._get_exceptions(), AnthropicExceptions)

    def test_default_provider_returns_anthropic_exceptions(self):
        model = Model("claude-sonnet-4-20250514")
        assert isinstance(model._get_exceptions(), AnthropicExceptions)


class TestOpenAIExceptionsContextWindow:
    """Test OpenAIExceptions context-window detection."""

    def test_context_length_upgrades_label(self):
        exc = OpenAIExceptions()
        err = _make_openai_err(pytest.importorskip("openai").BadRequestError, "context_length exceeded")
        info = exc.get_ex_info(err)
        assert info.name == "ContextWindowExceededError"
        assert info.retry is False

    def test_context_window_upgrades_label(self):
        exc = OpenAIExceptions()
        err = _make_openai_err(pytest.importorskip("openai").BadRequestError, "context window too large")
        info = exc.get_ex_info(err)
        assert info.name == "ContextWindowExceededError"

    def test_maximum_context_upgrades_label(self):
        exc = OpenAIExceptions()
        err = _make_openai_err(pytest.importorskip("openai").BadRequestError, "maximum context exceeded")
        info = exc.get_ex_info(err)
        assert info.name == "ContextWindowExceededError"

    def test_rate_limit_is_retryable(self):
        exc = OpenAIExceptions()
        err = _make_openai_err(pytest.importorskip("openai").RateLimitError, "rate limited")
        info = exc.get_ex_info(err)
        assert info.retry is True

    def test_api_connection_is_retryable(self):
        exc = OpenAIExceptions()
        err = pytest.importorskip("openai").APIConnectionError(message="connection failed", request=MagicMock())
        info = exc.get_ex_info(err)
        assert info.retry is True


class TestAnthropicExceptionsContextWindow:
    """Test AnthropicExceptions context-window detection."""

    def test_too_long_upgrades_label(self):
        exc = AnthropicExceptions()
        err = _make_anthropic_err(pytest.importorskip("anthropic").BadRequestError, "message too long")
        info = exc.get_ex_info(err)
        assert info.name == "ContextWindowExceededError"
        assert info.retry is False

    def test_context_window_upgrades_label(self):
        exc = AnthropicExceptions()
        err = _make_anthropic_err(pytest.importorskip("anthropic").BadRequestError, "context window exceeded")
        info = exc.get_ex_info(err)
        assert info.name == "ContextWindowExceededError"

    def test_rate_limit_is_retryable(self):
        exc = AnthropicExceptions()
        err = _make_anthropic_err(pytest.importorskip("anthropic").RateLimitError, "rate limited")
        info = exc.get_ex_info(err)
        assert info.retry is True

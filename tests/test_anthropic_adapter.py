"""
Unit tests for aider.anthropic_adapter — no API key required.
"""

import json
import pytest

from aider.anthropic_adapter import (
    AdapterChoice,
    AdapterCompletion,
    AdapterFunctionCall,
    AdapterMessage,
    AdapterStreamChunk,
    AdapterStreamChoice,
    AdapterDelta,
    AdapterToolCall,
    AdapterUsage,
    adapt_response,
    build_tool_call_from_chunks,
    convert_messages,
    convert_tool_choice,
    convert_tools,
    stream_adapter,
    STOP_REASON_MAP,
)


# ---------------------------------------------------------------------------
# Helpers — lightweight stand-ins for Anthropic SDK objects
# ---------------------------------------------------------------------------


class _Usage:
    def __init__(self, **kw):
        self.input_tokens = kw.get("input_tokens", 0)
        self.output_tokens = kw.get("output_tokens", 0)
        self.cache_read_input_tokens = kw.get("cache_read_input_tokens", 0)
        self.cache_creation_input_tokens = kw.get("cache_creation_input_tokens", 0)


class _TextBlock:
    type = "text"
    def __init__(self, text):
        self.text = text


class _ThinkingBlock:
    type = "thinking"
    def __init__(self, thinking):
        self.thinking = thinking


class _ToolUseBlock:
    type = "tool_use"
    def __init__(self, id, name, input):
        self.id = id
        self.name = name
        self.input = input


class _Message:
    def __init__(self, content, stop_reason="end_turn", **kw):
        self.content = content
        self.stop_reason = stop_reason
        self.usage = _Usage(**kw)


# ---------------------------------------------------------------------------
# Tests — convert_messages
# ---------------------------------------------------------------------------


class TestConvertMessages:
    def test_system_extraction(self):
        msgs = [
            {"role": "system", "content": "You are helpful."},
            {"role": "user", "content": "Hello"},
        ]
        system, out = convert_messages(msgs)
        assert system == "You are helpful."
        assert out == [{"role": "user", "content": "Hello"}]

    def test_multiple_system_merged(self):
        msgs = [
            {"role": "system", "content": "Part 1"},
            {"role": "system", "content": "Part 2"},
            {"role": "user", "content": "Hi"},
        ]
        system, out = convert_messages(msgs)
        assert system == "Part 1\n\nPart 2"
        assert len(out) == 1

    def test_no_system(self):
        msgs = [{"role": "user", "content": "Hi"}]
        system, out = convert_messages(msgs)
        assert system is None
        assert out == msgs

    def test_tool_response_conversion(self):
        msgs = [
            {"role": "tool", "tool_call_id": "toolu_123", "content": "result data"},
        ]
        system, out = convert_messages(msgs)
        assert system is None
        assert out[0]["role"] == "user"
        assert out[0]["content"][0]["type"] == "tool_result"
        assert out[0]["content"][0]["tool_use_id"] == "toolu_123"

    def test_assistant_prefill(self):
        msgs = [
            {"role": "user", "content": "Go"},
            {"role": "assistant", "content": "I will"},
        ]
        system, out = convert_messages(msgs)
        assert out[-1] == {"role": "assistant", "content": "I will"}


# ---------------------------------------------------------------------------
# Tests — convert_tools
# ---------------------------------------------------------------------------


class TestConvertTools:
    def test_basic(self):
        tools = [
            {"type": "function", "function": {
                "name": "get_weather",
                "description": "Get weather",
                "parameters": {"type": "object", "properties": {"city": {"type": "string"}}},
            }}
        ]
        result = convert_tools(tools)
        assert len(result) == 1
        assert result[0]["name"] == "get_weather"
        assert "input_schema" in result[0]
        assert "parameters" not in result[0]

    def test_empty(self):
        assert convert_tools([]) is None
        assert convert_tools(None) is None


# ---------------------------------------------------------------------------
# Tests — convert_tool_choice
# ---------------------------------------------------------------------------


class TestConvertToolChoice:
    def test_function_choice(self):
        result = convert_tool_choice({"type": "function", "function": {"name": "my_tool"}})
        assert result == {"type": "tool", "name": "my_tool"}

    def test_none(self):
        assert convert_tool_choice(None) is None
        assert convert_tool_choice({}) is None
        assert convert_tool_choice({"type": "auto"}) is None


# ---------------------------------------------------------------------------
# Tests — adapt_response (non-streaming)
# ---------------------------------------------------------------------------


class TestAdaptResponse:
    def test_simple_text(self):
        msg = _Message([_TextBlock("Hello!")], "end_turn", input_tokens=10, output_tokens=2)
        r = adapt_response(msg)
        assert r.choices[0].message.content == "Hello!"
        assert r.choices[0].finish_reason == "stop"
        assert r.usage.prompt_tokens == 10
        assert r.usage.completion_tokens == 2

    def test_multiple_text_blocks(self):
        msg = _Message([_TextBlock("Hello"), _TextBlock(" world")], "end_turn")
        r = adapt_response(msg)
        assert r.choices[0].message.content == "Hello world"

    def test_thinking(self):
        msg = _Message(
            [_ThinkingBlock("Let me think..."), _TextBlock("Answer")],
            "end_turn",
        )
        r = adapt_response(msg)
        assert r.choices[0].message.reasoning_content == "Let me think..."
        assert r.choices[0].message.content == "Answer"

    def test_tool_use(self):
        msg = _Message(
            [_ToolUseBlock("toolu_1", "get_weather", {"city": "Paris"})],
            "tool_use",
        )
        r = adapt_response(msg)
        assert r.choices[0].finish_reason == "tool_calls"
        tc = r.choices[0].message.tool_calls[0]
        assert tc.id == "toolu_1"
        assert tc.function.name == "get_weather"
        assert json.loads(tc.function.arguments) == {"city": "Paris"}

    def test_max_tokens(self):
        msg = _Message([_TextBlock("cut")], "max_tokens")
        r = adapt_response(msg)
        assert r.choices[0].finish_reason == "length"

    def test_message_to_dict(self):
        msg = _Message(
            [_ToolUseBlock("toolu_1", "fn", {"x": 1})],
            "tool_use",
        )
        r = adapt_response(msg)
        d = r.choices[0].message.to_dict()
        assert d["role"] == "assistant"
        assert d["tool_calls"][0]["function"]["name"] == "fn"

    def test_usage_cache_tokens(self):
        msg = _Message(
            [_TextBlock("hi")], "end_turn",
            input_tokens=100, output_tokens=5,
            cache_read_input_tokens=50, cache_creation_input_tokens=20,
        )
        r = adapt_response(msg)
        assert r.usage.cache_read_input_tokens == 50
        assert r.usage.cache_creation_input_tokens == 20


# ---------------------------------------------------------------------------
# Tests — stream_adapter (streaming)
# ---------------------------------------------------------------------------


class _StreamEvent:
    def __init__(self, type_, **kw):
        self.type = type_
        for k, v in kw.items():
            setattr(self, k, v)


class _TextDelta:
    type = "text_delta"
    def __init__(self, text):
        self.text = text


class _ThinkingDelta:
    type = "thinking_delta"
    def __init__(self, thinking):
        self.thinking = thinking


class _InputJsonDelta:
    type = "input_json_delta"
    def __init__(self, partial_json):
        self.partial_json = partial_json


class _ContentBlockStart:
    def __init__(self, index, content_block):
        self.index = index
        self.content_block = content_block


class _Delta:
    def __init__(self, stop_reason=None):
        self.stop_reason = stop_reason


class TestStreamAdapter:
    def test_text_streaming(self):
        events = [
            _StreamEvent("content_block_delta", delta=_TextDelta("Hel")),
            _StreamEvent("content_block_delta", delta=_TextDelta("lo")),
            _StreamEvent("message_delta", delta=_Delta(stop_reason="end_turn")),
        ]
        chunks = list(stream_adapter(iter(events)))
        texts = [c.choices[0].delta.content for c in chunks if c.choices[0].delta.content]
        assert texts == ["Hel", "lo"]
        assert chunks[-1].choices[0].finish_reason == "stop"

    def test_thinking_streaming(self):
        events = [
            _StreamEvent("content_block_delta", delta=_ThinkingDelta("hmm")),
            _StreamEvent("content_block_delta", delta=_TextDelta("answer")),
            _StreamEvent("message_delta", delta=_Delta(stop_reason="end_turn")),
        ]
        chunks = list(stream_adapter(iter(events)))
        assert chunks[0].choices[0].delta.reasoning_content == "hmm"
        assert chunks[1].choices[0].delta.content == "answer"

    def test_tool_use_streaming(self):
        events = [
            _StreamEvent("content_block_start", index=0,
                         content_block=_ToolUseBlock("toolu_1", "get_weather", {})),
            _StreamEvent("content_block_delta", delta=_InputJsonDelta('{"ci')),
            _StreamEvent("content_block_delta", delta=_InputJsonDelta('ty":"SF"}')),
            _StreamEvent("message_delta", delta=_Delta(stop_reason="tool_use")),
        ]
        chunks = list(stream_adapter(iter(events)))
        # First chunk: tool call header
        assert chunks[0].choices[0].delta.tool_calls[0]["id"] == "toolu_1"
        assert chunks[0].choices[0].delta.tool_calls[0]["function"]["name"] == "get_weather"
        # JSON fragments
        assert chunks[1].choices[0].delta.tool_calls[0]["function"]["arguments"] == '{"ci'
        assert chunks[2].choices[0].delta.tool_calls[0]["function"]["arguments"] == 'ty":"SF"}'
        # Finish reason
        assert chunks[3].choices[0].finish_reason == "tool_calls"


# ---------------------------------------------------------------------------
# Tests — build_tool_call_from_chunks
# ---------------------------------------------------------------------------


class TestBuildToolCallFromChunks:
    def test_empty(self):
        assert build_tool_call_from_chunks([]) is None
        assert build_tool_call_from_chunks(None) is None

    def test_reassemble_tool_call(self):
        chunks = [
            AdapterStreamChunk(choices=[AdapterStreamChoice(delta=AdapterDelta(tool_calls=[
                {"index": 0, "id": "toolu_1", "type": "function", "function": {"name": "fn", "arguments": ""}}
            ]))]),
            AdapterStreamChunk(choices=[AdapterStreamChoice(delta=AdapterDelta(tool_calls=[
                {"index": 0, "function": {"arguments": '{"a":', "name": ""}}
            ]))]),
            AdapterStreamChunk(choices=[AdapterStreamChoice(delta=AdapterDelta(tool_calls=[
                {"index": 0, "function": {"arguments": '1}', "name": ""}}
            ]))]),
        ]
        result = build_tool_call_from_chunks(chunks)
        assert result is not None
        tc = result.choices[0].message.tool_calls[0]
        assert tc.id == "toolu_1"
        assert tc.function.name == "fn"
        assert tc.function.arguments == '{"a":1}'
        assert result.choices[0].finish_reason == "tool_calls"


# ---------------------------------------------------------------------------
# Tests — STOP_REASON_MAP completeness
# ---------------------------------------------------------------------------


class TestStopReasonMap:
    def test_all_reasons_mapped(self):
        assert STOP_REASON_MAP["end_turn"] == "stop"
        assert STOP_REASON_MAP["max_tokens"] == "length"
        assert STOP_REASON_MAP["tool_use"] == "tool_calls"
        assert STOP_REASON_MAP["stop_sequence"] == "stop"

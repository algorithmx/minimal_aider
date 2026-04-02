"""
Adapts between Anthropic SDK responses and the OpenAI-compatible format
that the rest of the aider codebase expects.
"""

import json
from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# Stop-reason mapping: Anthropic -> OpenAI
# ---------------------------------------------------------------------------

STOP_REASON_MAP = {
    "end_turn": "stop",
    "max_tokens": "length",
    "tool_use": "tool_calls",
    "stop_sequence": "stop",
}


# ---------------------------------------------------------------------------
# Non-streaming response adapter classes
# ---------------------------------------------------------------------------


@dataclass
class AdapterUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0


@dataclass
class AdapterFunctionCall:
    name: str = ""
    arguments: str = ""


@dataclass
class AdapterToolCall:
    id: str = ""
    type: str = "function"
    function: AdapterFunctionCall = field(default_factory=AdapterFunctionCall)


@dataclass
class AdapterMessage:
    content: Optional[str] = None
    tool_calls: Optional[list] = None
    reasoning_content: Optional[str] = None

    def to_dict(self):
        d = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            d["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": tc.type,
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in self.tool_calls
            ]
        return d


@dataclass
class AdapterChoice:
    message: AdapterMessage = field(default_factory=AdapterMessage)
    finish_reason: Optional[str] = None


@dataclass
class AdapterCompletion:
    choices: list = field(default_factory=list)
    usage: AdapterUsage = field(default_factory=AdapterUsage)


def adapt_response(msg) -> AdapterCompletion:
    """Convert an Anthropic Message object to an OpenAI-compatible AdapterCompletion."""
    text_parts = []
    reasoning = None
    tool_calls = []

    for block in msg.content:
        if block.type == "text":
            text_parts.append(block.text)
        elif block.type == "thinking":
            reasoning = getattr(block, "thinking", None)
        elif block.type == "tool_use":
            tool_calls.append(
                AdapterToolCall(
                    id=block.id,
                    type="function",
                    function=AdapterFunctionCall(
                        name=block.name,
                        arguments=json.dumps(block.input),
                    ),
                )
            )

    content = "".join(text_parts) if text_parts else None
    finish_reason = STOP_REASON_MAP.get(msg.stop_reason, msg.stop_reason)

    usage = AdapterUsage(
        prompt_tokens=getattr(msg.usage, "input_tokens", 0),
        completion_tokens=getattr(msg.usage, "output_tokens", 0),
        cache_read_input_tokens=getattr(msg.usage, "cache_read_input_tokens", 0),
        cache_creation_input_tokens=getattr(msg.usage, "cache_creation_input_tokens", 0),
    )

    return AdapterCompletion(
        choices=[
            AdapterChoice(
                message=AdapterMessage(
                    content=content,
                    tool_calls=tool_calls or None,
                    reasoning_content=reasoning,
                ),
                finish_reason=finish_reason,
            )
        ],
        usage=usage,
    )


# ---------------------------------------------------------------------------
# Streaming response adapter classes
# ---------------------------------------------------------------------------


@dataclass
class AdapterDelta:
    content: Optional[str] = None
    reasoning_content: Optional[str] = None
    tool_calls: Optional[list] = None
    function_call: Optional[dict] = None


@dataclass
class AdapterStreamChoice:
    delta: AdapterDelta = field(default_factory=AdapterDelta)
    finish_reason: Optional[str] = None


@dataclass
class AdapterStreamChunk:
    choices: list = field(default_factory=list)


def _empty_chunk():
    return AdapterStreamChunk(choices=[AdapterStreamChoice(delta=AdapterDelta())])


def stream_adapter(anthropic_stream):
    """
    Convert an Anthropic SSE stream into OpenAI-compatible AdapterStreamChunk objects.

    Yields chunks that base_coder.show_send_output_stream() can iterate over,
    accessing chunk.choices[0].delta.content, .reasoning_content, .tool_calls, etc.
    """
    current_tool_id = None
    current_tool_name = None
    current_tool_args = ""
    tool_call_index = 0

    for event in anthropic_stream:
        event_type = getattr(event, "type", None)

        if event_type == "content_block_start":
            block = getattr(event, "content_block", None)
            if block and getattr(block, "type", None) == "tool_use":
                current_tool_id = block.id
                current_tool_name = block.name
                current_tool_args = ""
                tool_call_index = getattr(event, "index", 0)
                # Yield a chunk with the new tool call header
                tc = {
                    "index": tool_call_index,
                    "id": current_tool_id,
                    "type": "function",
                    "function": {"name": current_tool_name, "arguments": ""},
                }
                yield AdapterStreamChunk(
                    choices=[
                        AdapterStreamChoice(
                            delta=AdapterDelta(tool_calls=[tc]),
                        )
                    ]
                )

        elif event_type == "content_block_delta":
            delta = getattr(event, "delta", None)
            if delta is None:
                continue

            delta_type = getattr(delta, "type", None)

            if delta_type == "text_delta":
                yield AdapterStreamChunk(
                    choices=[
                        AdapterStreamChoice(
                            delta=AdapterDelta(content=delta.text),
                        )
                    ]
                )

            elif delta_type == "thinking_delta":
                yield AdapterStreamChunk(
                    choices=[
                        AdapterStreamChoice(
                            delta=AdapterDelta(reasoning_content=delta.thinking),
                        )
                    ]
                )

            elif delta_type == "input_json_delta":
                partial = getattr(delta, "partial_json", "")
                current_tool_args += partial
                tc = {
                    "index": tool_call_index,
                    "function": {"arguments": partial, "name": ""},
                }
                yield AdapterStreamChunk(
                    choices=[
                        AdapterStreamChoice(
                            delta=AdapterDelta(tool_calls=[tc]),
                        )
                    ]
                )

        elif event_type == "message_delta":
            delta = getattr(event, "delta", None)
            if delta:
                stop_reason = getattr(delta, "stop_reason", None)
                finish_reason = STOP_REASON_MAP.get(stop_reason, stop_reason)
                yield AdapterStreamChunk(
                    choices=[
                        AdapterStreamChoice(
                            delta=AdapterDelta(),
                            finish_reason=finish_reason,
                        )
                    ]
                )


# ---------------------------------------------------------------------------
# Stream chunk builder
# ---------------------------------------------------------------------------


def build_tool_call_from_chunks(chunks):
    """
    Reassemble accumulated streaming tool-call chunks into a single
    AdapterCompletion, matching the OpenAI stream_chunk_builder interface.
    """
    if not chunks:
        return None

    tool_calls_by_index = {}

    for chunk in chunks:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        if not hasattr(delta, "tool_calls") or not delta.tool_calls:
            continue
        for tc in delta.tool_calls:
            idx = tc.get("index", 0)
            if idx not in tool_calls_by_index:
                tool_calls_by_index[idx] = {
                    "id": tc.get("id", ""),
                    "type": tc.get("type", "function"),
                    "function": {"name": "", "arguments": ""},
                }
            entry = tool_calls_by_index[idx]
            fn = tc.get("function", {})
            if fn.get("name"):
                entry["function"]["name"] = fn["name"]
            if fn.get("arguments"):
                entry["function"]["arguments"] += fn["arguments"]
            if tc.get("id"):
                entry["id"] = tc["id"]
            if tc.get("type"):
                entry["type"] = tc["type"]

    adapted_tool_calls = []
    for idx in sorted(tool_calls_by_index):
        entry = tool_calls_by_index[idx]
        adapted_tool_calls.append(
            AdapterToolCall(
                id=entry["id"],
                type=entry["type"],
                function=AdapterFunctionCall(
                    name=entry["function"]["name"],
                    arguments=entry["function"]["arguments"],
                ),
            )
        )

    return AdapterCompletion(
        choices=[
            AdapterChoice(
                message=AdapterMessage(
                    content=None,
                    tool_calls=adapted_tool_calls,
                ),
                finish_reason="tool_calls",
            )
        ]
    )


# ---------------------------------------------------------------------------
# Message conversion helpers (OpenAI format -> Anthropic format)
# ---------------------------------------------------------------------------


def convert_messages(messages):
    """
    Convert an OpenAI-style message list to Anthropic format.

    Returns (system, anthropic_messages) where `system` is a string or None
    and `anthropic_messages` is a list of Anthropic-compatible message dicts.
    """
    system_parts = []
    anthropic_messages = []

    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")

        if role == "system":
            if isinstance(content, str):
                system_parts.append(content)
            elif content:
                system_parts.append(str(content))
        elif role in ("user", "assistant"):
            anthropic_messages.append({"role": role, "content": content})
        elif role == "tool":
            # OpenAI tool response -> Anthropic tool_result content block
            tool_call_id = msg.get("tool_call_id", "")
            tool_content = msg.get("content", "")
            anthropic_messages.append(
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": tool_call_id,
                            "content": tool_content,
                        }
                    ],
                }
            )

    system = "\n\n".join(system_parts) if system_parts else None
    return system, anthropic_messages


def convert_tools(tools):
    """
    Convert OpenAI-style tool definitions to Anthropic format.

    OpenAI: {"type": "function", "function": {"name": ..., "description": ..., "parameters": ...}}
    Anthropic: {"name": ..., "description": ..., "input_schema": ...}
    """
    if not tools:
        return None

    anthropic_tools = []
    for tool in tools:
        if tool.get("type") == "function":
            fn = tool.get("function", {})
            anthropic_tools.append(
                {
                    "name": fn.get("name", ""),
                    "description": fn.get("description", ""),
                    "input_schema": fn.get("parameters", {"type": "object", "properties": {}}),
                }
            )
    return anthropic_tools or None


def convert_tool_choice(tool_choice):
    """
    Convert OpenAI-style tool_choice to Anthropic format.

    OpenAI: {"type": "function", "function": {"name": "X"}}
    Anthropic: {"type": "tool", "name": "X"}
    """
    if not tool_choice:
        return None

    if tool_choice.get("type") == "function":
        name = tool_choice.get("function", {}).get("name")
        if name:
            return {"type": "tool", "name": name}

    return None

"""
Anthropic/OpenAI format adapters.

Converts between Anthropic SDK response formats and OpenAI-compatible formats
for streaming and non-streaming responses.
"""

import json
from dataclasses import dataclass, field
from typing import Optional


# Mapping of Anthropic stop reasons to OpenAI finish reasons
STOP_REASON_MAP = {
    "end_turn": "stop",
    "max_tokens": "length",
    "tool_use": "tool_calls",
    "stop_sequence": "stop",
}


@dataclass
class AdapterUsage:
    """Token usage information."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0


@dataclass
class AdapterFunctionCall:
    """Function call within a tool call."""

    name: str = ""
    arguments: str = ""


@dataclass
class AdapterToolCall:
    """Tool call representation."""

    id: str = ""
    type: str = "function"
    function: AdapterFunctionCall = field(default_factory=AdapterFunctionCall)


@dataclass
class AdapterMessage:
    """Message in OpenAI-compatible format."""

    content: Optional[str] = None
    tool_calls: Optional[list] = None
    reasoning_content: Optional[str] = None

    def to_dict(self):
        """Convert to dictionary for API compatibility."""
        # API requires content to be string or list, not None
        content = self.content if self.content is not None else ""
        d = {"role": "assistant", "content": content}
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
    """Response choice containing message."""

    message: AdapterMessage = field(default_factory=AdapterMessage)
    finish_reason: Optional[str] = None


@dataclass
class AdapterCompletion:
    """Complete response with choices and usage."""

    choices: list = field(default_factory=list)
    usage: AdapterUsage = field(default_factory=AdapterUsage)


@dataclass
class AdapterDelta:
    """Streaming delta for incremental content."""

    content: Optional[str] = None
    reasoning_content: Optional[str] = None
    tool_calls: Optional[list] = None
    function_call: Optional[dict] = None


@dataclass
class AdapterStreamChoice:
    """Streaming choice with delta."""

    delta: AdapterDelta = field(default_factory=AdapterDelta)
    finish_reason: Optional[str] = None


@dataclass
class AdapterStreamChunk:
    """Streaming chunk containing choices."""

    choices: list = field(default_factory=list)


def adapt_response(msg) -> AdapterCompletion:
    """Convert Anthropic Message to OpenAI-compatible format."""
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


def stream_adapter(anthropic_stream):
    """Convert Anthropic SSE stream to OpenAI-compatible chunks."""
    current_tool_id = None
    current_tool_name = None
    current_tool_args = ""
    tool_call_index = 0

    for event in anthropic_stream:
        event_type = getattr(event, "type", None)

        if event_type == "content_block_start":
            block = getattr(event, "content_block", None)
            block_type = getattr(block, "type", None) if block else None
            if block and block_type == "tool_use":
                current_tool_id = block.id
                current_tool_name = block.name
                current_tool_args = ""
                tool_call_index = getattr(event, "index", 0)
                tc = {
                    "index": tool_call_index,
                    "id": current_tool_id,
                    "type": "function",
                    "function": {"name": current_tool_name, "arguments": ""},
                }
                yield AdapterStreamChunk(
                    choices=[AdapterStreamChoice(delta=AdapterDelta(tool_calls=[tc]))]
                )

        elif event_type == "content_block_delta":
            delta = getattr(event, "delta", None)
            if delta is None:
                continue

            delta_type = getattr(delta, "type", None)

            if delta_type == "text_delta":
                yield AdapterStreamChunk(
                    choices=[AdapterStreamChoice(delta=AdapterDelta(content=delta.text))]
                )
            elif delta_type == "thinking_delta":
                yield AdapterStreamChunk(
                    choices=[AdapterStreamChoice(delta=AdapterDelta(reasoning_content=delta.thinking))]
                )
            elif delta_type == "input_json_delta":
                partial = getattr(delta, "partial_json", "")
                current_tool_args += partial
                tc = {
                    "index": tool_call_index,
                    "function": {"arguments": partial, "name": ""},
                }
                yield AdapterStreamChunk(
                    choices=[AdapterStreamChoice(delta=AdapterDelta(tool_calls=[tc]))]
                )

        elif event_type == "message_delta":
            delta = getattr(event, "delta", None)
            if delta:
                stop_reason = getattr(delta, "stop_reason", None)
                finish_reason = STOP_REASON_MAP.get(stop_reason, stop_reason)
                yield AdapterStreamChunk(
                    choices=[AdapterStreamChoice(delta=AdapterDelta(), finish_reason=finish_reason)]
                )


def build_tool_call_from_chunks(chunks):
    """Reassemble streaming tool-call chunks into a single completion."""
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
                message=AdapterMessage(content=None, tool_calls=adapted_tool_calls),
                finish_reason="tool_calls",
            )
        ]
    )


def _is_cache_marked_block(block):
    """Return True if *block* is a dict containing a ``cache_control`` key."""
    return isinstance(block, dict) and "cache_control" in block


def _has_cache_control(content):
    """Return True if *content* (str or list) carries a cache_control marker."""
    if isinstance(content, list):
        return any(_is_cache_marked_block(b) for b in content)
    return False


def convert_messages(messages):
    """Convert OpenAI-style messages to Anthropic format.

    When message content is already a list of content blocks (e.g. after
    ``ChatChunks.add_cache_control_headers`` has run) the list is passed
    through untouched so that ``cache_control`` markers survive.

    Returns ``(system, anthropic_messages)`` where *system* may be a str
    (no caching) or a list of content-block dicts (with cache markers).
    """
    system_text_parts = []
    system_block_lists = []
    anthropic_messages = []
    i = 0

    while i < len(messages):
        msg = messages[i]
        role = msg.get("role")
        content = msg.get("content")

        if role == "system":
            if isinstance(content, str):
                system_text_parts.append(content)
            elif isinstance(content, list):
                # Content-block array — preserve for cache_control
                system_text_parts.append(None)
                system_block_lists.append(content)
            elif content:
                system_text_parts.append(str(content))
            i += 1

        elif role == "assistant":
            # Collect tool_calls — may be in this message OR in a
            # consecutive next assistant message (see AgentRuntime
            # double-append bug: append_assistant_reply + process_tool_calls).
            tool_call_defs = msg.get("tool_calls")

            # Merge consecutive assistant messages
            next_idx = i + 1
            while next_idx < len(messages) and messages[next_idx].get("role") == "assistant":
                next_tool_calls = messages[next_idx].get("tool_calls")
                if next_tool_calls:
                    tool_call_defs = next_tool_calls
                next_idx += 1
            i = next_idx  # Skip merged assistant messages

            anthropic_messages.append(
                _assistant_msg_to_anthropic(content, tool_call_defs))

        elif role == "user":
            anthropic_messages.append({"role": role, "content": content})
            i += 1

        elif role == "tool":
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
            i += 1

        else:
            i += 1

    # Assemble system parameter
    if system_block_lists:
        system = []
        block_idx = 0
        for part in system_text_parts:
            if part is None:
                system.extend(system_block_lists[block_idx])
                block_idx += 1
            else:
                system.append({"type": "text", "text": part})
    elif system_text_parts:
        system = "\n\n".join(system_text_parts)
    else:
        system = None

    return system, anthropic_messages


def _assistant_msg_to_anthropic(content, tool_call_defs):
    """Build an Anthropic-format assistant message from text content and
    optional OpenAI-format *tool_call_defs*.

    Returns a dict with ``role: "assistant"`` and ``content`` that is
    either a plain string (text-only) or a list of content blocks
    (text + tool_use blocks).
    """
    text = content or ""

    if not tool_call_defs:
        return {"role": "assistant", "content": text}

    blocks = []
    if text.strip():
        blocks.append({"type": "text", "text": text})

    for tc in tool_call_defs:
        fn = tc.get("function", {})
        tool_name = fn.get("name", "")
        args_str = fn.get("arguments", "{}")
        try:
            tool_input = json.loads(args_str) if isinstance(args_str, str) else args_str
        except json.JSONDecodeError:
            tool_input = {}

        blocks.append({
            "type": "tool_use",
            "id": tc.get("id", ""),
            "name": tool_name,
            "input": tool_input,
        })

    if not blocks:
        return {"role": "assistant", "content": text}

    return {"role": "assistant", "content": blocks}


def convert_tools(tools):
    """Convert tool definitions to Anthropic format.

    Handles both OpenAI format (type: "function") and
    native Anthropic format (input_schema).
    """
    if not tools:
        return None

    anthropic_tools = []
    for tool in tools:
        # Check if already in Anthropic format
        if "input_schema" in tool and "name" in tool:
            anthropic_tools.append({
                "name": tool["name"],
                "description": tool.get("description", ""),
                "input_schema": tool["input_schema"],
            })
        # OpenAI format
        elif tool.get("type") == "function":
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
    """Convert OpenAI-style tool_choice to Anthropic format.
    
    Also supports passing through Anthropic-native formats:
    - {"type": "auto"} - Model decides (default)
    - {"type": "any"} - Force at least one tool call
    - {"type": "tool", "name": "..."} - Force specific tool
    - {"type": "none"} - Disable tool calling
    """
    if not tool_choice:
        return None

    tool_type = tool_choice.get("type")
    
    # Handle Anthropic-native formats (pass through)
    if tool_type in ("auto", "any", "none"):
        return {"type": tool_type}
    
    if tool_type == "tool":
        # Already in Anthropic format
        name = tool_choice.get("name")
        if name:
            return {"type": "tool", "name": name}
        return {"type": "any"}  # Fallback
    
    # Convert OpenAI format: {"type": "function", "function": {"name": "..."}}
    if tool_type == "function":
        name = tool_choice.get("function", {}).get("name")
        if name:
            return {"type": "tool", "name": name}
    
    # Convert OpenAI's "required" to Anthropic's "any"
    if tool_type == "required":
        return {"type": "any"}

    return None

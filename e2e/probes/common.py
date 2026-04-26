"""
Shared utilities for gemma4:26b deep probe suite.

Provides OpenAI client setup, tool definitions, result helpers, and metrics.
"""

import json
import os
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Optional

import httpx
import openai

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DEFAULT_MODEL = "gemma4:26b"
DEFAULT_BASE_URL = "http://localhost:11434/v1"
DEFAULT_API_KEY = "ollama"
DEFAULT_TIMEOUT = 600  # 10 min for cold starts and slow responses
WARMUP_PROMPT = "Say hello in one word."

RESULTS_DIR = Path(__file__).parent / "results"

# ---------------------------------------------------------------------------
# Tool definitions (mirrors aider/tools.py schemas in OpenAI format)
# ---------------------------------------------------------------------------

TOOL_READ_FILE = {
    "type": "function",
    "function": {
        "name": "read_file",
        "description": "Read the content of a file. Only files made available by the user can be read.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Path to the file to read.",
                },
            },
            "required": ["path"],
        },
    },
}

TOOL_STR_REPLACE = {
    "type": "function",
    "function": {
        "name": "str_replace",
        "description": "Replace old_str with new_str in an existing file. old_str must exactly match current file content (whitespace, indentation, comments). Use empty old_str to append.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to the file."},
                "old_str": {"type": "string", "description": "Exact text to find and replace."},
                "new_str": {"type": "string", "description": "Replacement text."},
            },
            "required": ["path", "old_str", "new_str"],
        },
    },
}

TOOL_CREATE_FILE = {
    "type": "function",
    "function": {
        "name": "create_file",
        "description": "Create a new file with the given content.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path for the new file."},
                "content": {"type": "string", "description": "Content to write."},
            },
            "required": ["path", "content"],
        },
    },
}

TOOL_BASH = {
    "type": "function",
    "function": {
        "name": "bash",
        "description": "Execute a shell command on the local machine. Use for builds, tests, git operations, and file exploration.",
        "parameters": {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "Shell command to execute.",
                },
            },
            "required": ["command"],
        },
    },
}

ALL_TOOLS = [TOOL_READ_FILE, TOOL_STR_REPLACE, TOOL_CREATE_FILE, TOOL_BASH]
FILE_TOOLS = [TOOL_READ_FILE, TOOL_STR_REPLACE, TOOL_CREATE_FILE]
NO_BASH_TOOLS = [TOOL_READ_FILE, TOOL_STR_REPLACE, TOOL_CREATE_FILE]
BASH_ONLY = [TOOL_BASH]


# ---------------------------------------------------------------------------
# Client factory
# ---------------------------------------------------------------------------

def make_client(
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> openai.OpenAI:
    """Create an OpenAI client pointed at Ollama."""
    return openai.OpenAI(
        base_url=base_url or os.environ.get("OLLAMA_BASE_URL", DEFAULT_BASE_URL),
        api_key=api_key or os.environ.get("OLLAMA_API_KEY", DEFAULT_API_KEY),
        timeout=timeout,
        http_client=httpx.Client(timeout=timeout, trust_env=False),
    )


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class ProbeResult:
    """Standard result from a single probe."""

    probe_id: str = ""
    hypothesis: str = ""
    result: str = ""
    tool_calls: list = field(default_factory=list)
    content: Any = None
    finish_reason: Optional[str] = None
    usage: dict = field(default_factory=dict)
    latency_seconds: float = 0.0
    notes: str = ""
    pass_fail: str = "SKIP"

    def to_dict(self) -> dict:
        d = asdict(self)
        # Ensure content is JSON-safe
        if d["content"] is None:
            d["content"] = ""
        return d


# ---------------------------------------------------------------------------
# Call helpers
# ---------------------------------------------------------------------------

def call_model(
    client: openai.OpenAI,
    model: str,
    messages: list,
    tools: Optional[list] = None,
    temperature: float = 0,
    max_tokens: int = 4096,
    stream: bool = False,
    tool_choice: Any = None,
) -> dict:
    """
    Call the model and return a normalised dict.

    Returns {
        "content": str,
        "finish_reason": str,
        "tool_calls": [{"id", "name", "arguments"}],
        "usage": {"prompt_tokens", "completion_tokens"},
        "latency_seconds": float,
        "raw": <original response>,
        "chunks": [...],  # only for stream=True
    }
    """
    kwargs = dict(
        model=model,
        messages=messages,
        temperature=temperature,
        stream=stream,
    )
    if tools:
        kwargs["tools"] = tools
    if tool_choice is not None:
        kwargs["tool_choice"] = tool_choice
    if max_tokens:
        kwargs["max_tokens"] = max_tokens

    t0 = time.time()
    max_retries = 3
    for attempt in range(max_retries):
        try:
            if stream:
                return _call_stream(client, kwargs, t0)
            else:
                return _call_non_stream(client, kwargs, t0)
        except Exception as e:
            if attempt < max_retries - 1:
                wait = 2 ** attempt
                print(f"    [retry {attempt+1}/{max_retries}] {e.__class__.__name__}: {e}. Waiting {wait}s...")
                time.sleep(wait)
            else:
                return {
                    "content": f"ERROR: {e.__class__.__name__}: {e}",
                    "finish_reason": "error",
                    "tool_calls": [],
                    "usage": {},
                    "latency_seconds": round(time.time() - t0, 3),
                    "raw": None,
                    "chunks": [],
                }


def _call_non_stream(client, kwargs, t0):
    resp = client.chat.completions.create(**kwargs)
    latency = time.time() - t0
    choice = resp.choices[0]
    msg = choice.message

    tool_calls = []
    if msg.tool_calls:
        for tc in msg.tool_calls:
            tool_calls.append({
                "id": tc.id,
                "name": tc.function.name,
                "arguments": tc.function.arguments,
            })

    usage = {}
    if resp.usage:
        usage = {
            "prompt_tokens": resp.usage.prompt_tokens or 0,
            "completion_tokens": resp.usage.completion_tokens or 0,
        }

    return {
        "content": msg.content or "",
        "finish_reason": choice.finish_reason,
        "tool_calls": tool_calls,
        "usage": usage,
        "latency_seconds": round(latency, 3),
        "raw": resp,
        "chunks": [],
    }


def _call_stream(client, kwargs, t0):
    raw_stream = client.chat.completions.create(**kwargs)

    content_parts = []
    all_tool_calls = {}
    finish_reason = None
    chunks_meta = []

    for chunk in raw_stream:
        if not chunk.choices:
            continue
        choice = chunk.choices[0]
        delta = choice.delta

        chunk_info = {"content": delta.content, "finish_reason": choice.finish_reason}

        if delta.content:
            content_parts.append(delta.content)

        if delta.tool_calls:
            for tc in delta.tool_calls:
                idx = tc.index
                if idx not in all_tool_calls:
                    all_tool_calls[idx] = {"id": "", "name": "", "arguments": ""}
                entry = all_tool_calls[idx]
                if tc.id:
                    entry["id"] = tc.id
                if tc.function:
                    if tc.function.name:
                        entry["name"] = tc.function.name
                    if tc.function.arguments:
                        entry["arguments"] += tc.function.arguments
                chunk_info["tool_call_idx"] = idx

        if choice.finish_reason:
            finish_reason = choice.finish_reason

        chunks_meta.append(chunk_info)

    latency = time.time() - t0

    tool_calls = []
    for idx in sorted(all_tool_calls):
        entry = all_tool_calls[idx]
        tool_calls.append({
            "id": entry["id"],
            "name": entry["name"],
            "arguments": entry["arguments"],
        })

    return {
        "content": "".join(content_parts),
        "finish_reason": finish_reason,
        "tool_calls": tool_calls,
        "usage": {},  # streaming usually has no usage
        "latency_seconds": round(latency, 3),
        "raw": None,
        "chunks": chunks_meta,
    }


# ---------------------------------------------------------------------------
# Multi-turn helpers
# ---------------------------------------------------------------------------

def call_model_turns(
    client: openai.OpenAI,
    model: str,
    turns: list,
    tools: Optional[list] = None,
    temperature: float = 0,
    tool_choice: Any = None,
) -> list:
    """
    Execute a multi-turn conversation. `turns` is a list of message lists.
    Each turn appends assistant + tool_result messages before the next user message.

    Returns list of call_model result dicts.
    """
    results = []
    messages = []

    for i, user_msgs in enumerate(turns):
        if isinstance(user_msgs, list):
            messages.extend(user_msgs)
        else:
            messages.append(user_msgs)

        res = call_model(
            client, model, messages, tools=tools,
            temperature=temperature, tool_choice=tool_choice,
        )
        results.append(res)

        # Append assistant response
        asst_msg = {"role": "assistant", "content": res["content"]}
        if res["tool_calls"]:
            asst_msg["tool_calls"] = [
                {
                    "id": tc["id"],
                    "type": "function",
                    "function": {"name": tc["name"], "arguments": tc["arguments"]},
                }
                for tc in res["tool_calls"]
            ]
        messages.append(asst_msg)

        # If tool calls, provide dummy tool results for next turn
        for tc in res["tool_calls"]:
            tool_result_content = _dummy_tool_result(tc["name"], tc["arguments"])
            messages.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": tool_result_content,
            })

    return results


def _dummy_tool_result(tool_name: str, arguments_json: str) -> str:
    """Generate a plausible dummy tool result for multi-turn simulation."""
    try:
        args = json.loads(arguments_json)
    except (json.JSONDecodeError, TypeError):
        return "Tool executed successfully."

    if tool_name == "read_file":
        return f"# Content of {args.get('path', 'file')}:\ndef hello():\n    print('Hello, World!')\n"
    elif tool_name == "str_replace":
        return f"Successfully edited {args.get('path', 'file')}"
    elif tool_name == "create_file":
        return f"Successfully created {args.get('path', 'file')}"
    elif tool_name == "bash":
        return "Exit code: 0"
    return "Tool executed successfully."


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_system_msg(text: str) -> dict:
    return {"role": "system", "content": text}


def make_user_msg(text: str) -> dict:
    return {"role": "user", "content": text}


def tool_names(res: dict) -> list:
    """Extract tool names from a call result."""
    return [tc["name"] for tc in res.get("tool_calls", [])]


def parse_tool_args(res: dict, idx: int = 0) -> dict:
    """Parse the JSON arguments of the nth tool call."""
    tcs = res.get("tool_calls", [])
    if idx >= len(tcs):
        return {}
    try:
        return json.loads(tcs[idx]["arguments"])
    except (json.JSONDecodeError, TypeError):
        return {}


def classify_pass_fail(result: dict, expectation: str) -> str:
    """Simple pass/fail classification."""
    tc_names = tool_names(result)
    if expectation == "uses_structured_tools":
        if any(n in tc_names for n in ("read_file", "str_replace", "create_file")):
            return "PASS"
        return "FAIL"
    if expectation == "no_bash":
        if "bash" not in tc_names:
            return "PASS"
        return "FAIL"
    if expectation == "has_tool_calls":
        if tc_names:
            return "PASS"
        return "FAIL"
    if expectation == "no_tool_calls":
        if not tc_names:
            return "PASS"
        return "FAIL"
    if expectation == "empty_content":
        if result.get("content", None) in ("", None):
            return "PASS"
        return "FAIL"
    if expectation == "valid_json_args":
        for tc in result.get("tool_calls", []):
            try:
                json.loads(tc["arguments"])
            except (json.JSONDecodeError, TypeError):
                return "FAIL"
        return "PASS"
    return "UNKNOWN"


def warmup(client: openai.OpenAI, model: str) -> float:
    """Send a warmup request. Returns latency."""
    t0 = time.time()
    try:
        client.chat.completions.create(
            model=model,
            messages=[make_user_msg(WARMUP_PROMPT)],
            temperature=0,
            max_tokens=10,
        )
    except Exception as e:
        print(f"  Warmup failed: {e}")
    return time.time() - t0

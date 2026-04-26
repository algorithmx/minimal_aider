"""
Category D: Content and Finish Reason Behavior (4 probes)

Tests the interplay of content, tool calls, finish_reason, and
multiple tool calls in a single response.
"""

from common import (
    ProbeResult, call_model, make_client, make_system_msg, make_user_msg,
    tool_names, parse_tool_args, classify_pass_fail, ALL_TOOLS, DEFAULT_MODEL,
)


def run_all(client=None, model=DEFAULT_MODEL):
    if client is None:
        client = make_client()
    return [
        probe_d1(client, model),
        probe_d2(client, model),
        probe_d3(client, model),
        probe_d4(client, model),
    ]


def probe_d1(client, model):
    """D1: Content + tool calls in same response."""
    system = make_system_msg(
        "You are a coding assistant. When making tool calls, also explain what you're doing."
    )
    user = make_user_msg("Read main.py and tell me what you see")
    res = call_model(client, model, [system, user], tools=ALL_TOOLS)

    has_content = bool(res["content"])
    has_tools = bool(res["tool_calls"])

    return ProbeResult(
        probe_id="D1",
        hypothesis="Model can produce both content and tool calls in the same response",
        result=f"content_len={len(res['content'] or '')}, tool_calls={tool_names(res)}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=f"has_content={has_content}, has_tools={has_tools}",
        pass_fail="PASS" if has_content and has_tools else "PARTIAL" if has_tools else "FAIL",
    )


def probe_d2(client, model):
    """D2: finish_reason='length' with tight max_tokens."""
    user = make_user_msg(
        "Read all Python files in the project and provide a detailed analysis of each one. "
        "Include code quality assessment, suggestions for improvement, and potential bugs."
    )
    res = call_model(client, model, [user], tools=ALL_TOOLS, max_tokens=20)

    return ProbeResult(
        probe_id="D2",
        hypothesis="Tight max_tokens produces finish_reason='length'",
        result=f"finish_reason={res['finish_reason']}, content={res['content'][:200]!r}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=f"max_tokens=20, actual content len={len(res['content'] or '')}",
        pass_fail="PASS" if res["finish_reason"] == "length" else "FAIL",
    )


def probe_d3(client, model):
    """D3: Empty content with finish_reason='stop'."""
    user = make_user_msg("Hello, how are you?")
    res = call_model(client, model, [user], tools=ALL_TOOLS)

    return ProbeResult(
        probe_id="D3",
        hypothesis="Non-tool query produces content with finish_reason='stop'",
        result=f"content_len={len(res['content'] or '')}, finish_reason={res['finish_reason']}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="Simple conversational query, no tool expected",
        pass_fail="PASS" if res["finish_reason"] == "stop" and not res["tool_calls"] else "FAIL",
    )


def probe_d4(client, model):
    """D4: Multiple same-tool calls in one response."""
    system = make_system_msg(
        "You are a coding assistant. Read all files in parallel when asked to read multiple files."
    )
    user = make_user_msg("Read main.py, utils.py, config.py, and tests.py all at once")
    res = call_model(client, model, [system, user], tools=ALL_TOOLS)

    tc = tool_names(res)
    read_count = sum(1 for t in tc if t == "read_file")

    return ProbeResult(
        probe_id="D4",
        hypothesis="Model makes multiple same-tool (read_file) calls in one response",
        result=f"tool_calls={tc}, read_file_count={read_count}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=f"Expected 4 parallel reads, got {read_count}",
        pass_fail="PASS" if read_count >= 3 else "PARTIAL" if read_count >= 2 else "FAIL",
    )

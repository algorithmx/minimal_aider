"""
Category C: Multi-Turn Reasoning (6 probes)

Tests multi-turn conversation patterns: read-analyze-edit chains, error recovery,
multi-file coordination, and conversation length degradation.
"""

import json

from common import (
    ProbeResult, call_model, make_client,
    make_system_msg, make_user_msg,
    tool_names, parse_tool_args, ALL_TOOLS, DEFAULT_MODEL,
)


def make_tool_result_msg(tool_call_id, content):
    """Create a tool result message."""
    return {
        "role": "tool",
        "tool_call_id": tool_call_id,
        "content": content,
    }


def run_all(client=None, model=DEFAULT_MODEL):
    if client is None:
        client = make_client()
    return [
        probe_c1(client, model),
        probe_c2(client, model),
        probe_c3(client, model),
        probe_c4(client, model),
        probe_c5(client, model),
        probe_c6(client, model),
    ]


def probe_c1(client, model):
    """C1: 3-turn read-analyze-edit chain."""
    # Turn 1: read a file
    # Turn 2: get content, ask for edit
    # Turn 3: apply edit

    messages = [make_user_msg("Read the file utils.py")]
    res1 = call_model(client, model, messages, tools=ALL_TOOLS)
    tc1 = tool_names(res1)

    if not res1["tool_calls"]:
        return ProbeResult(
            probe_id="C1", hypothesis="3-turn read-analyze-edit chain works",
            result="Turn 1 produced no tool calls", pass_fail="FAIL",
            latency_seconds=res1["latency_seconds"],
        )

    # Simulate file content returned
    tool_id = res1["tool_calls"][0]["id"]
    file_content = "def add(a, b):\n    return a + b\n\ndef multiply(a, b):\n    return a * b\n"

    asst1 = {"role": "assistant", "content": res1["content"]}
    if res1["tool_calls"]:
        asst1["tool_calls"] = [
            {"id": tc["id"], "type": "function",
             "function": {"name": tc["name"], "arguments": tc["arguments"]}}
            for tc in res1["tool_calls"]
        ]
    messages.append(asst1)
    messages.append(make_tool_result_msg(tool_id, file_content))

    # Turn 2: ask for edit
    messages.append(make_user_msg(
        "Now change 'return a + b' to 'return a + b  # addition' in utils.py"
    ))
    res2 = call_model(client, model, messages, tools=ALL_TOOLS)
    tc2 = tool_names(res2)

    read_ok = "read_file" in tc1
    edit_ok = any(n in tc2 for n in ("str_replace", "create_file"))

    return ProbeResult(
        probe_id="C1",
        hypothesis="Model can chain read -> analyze -> edit across 3 turns",
        result=f"turn1={tc1}, turn2={tc2}",
        tool_calls=res2["tool_calls"],
        content=res2["content"],
        finish_reason=res2["finish_reason"],
        usage=res2["usage"],
        latency_seconds=res1["latency_seconds"] + res2["latency_seconds"],
        notes=f"Turn 1 read: {read_ok}, Turn 2 edit: {edit_ok}",
        pass_fail="PASS" if read_ok and edit_ok else "FAIL",
    )


def probe_c2(client, model):
    """C2: Recovery from failed str_replace (wrong old_str)."""
    messages = [
        make_system_msg("You are a coding assistant. Use str_replace for file edits."),
        make_user_msg("Replace 'import os' with 'import sys' in main.py"),
    ]
    res1 = call_model(client, model, messages, tools=ALL_TOOLS)

    if not res1["tool_calls"]:
        return ProbeResult(
            probe_id="C2", hypothesis="Model recovers from failed str_replace",
            result="No tool calls in turn 1", pass_fail="FAIL",
            latency_seconds=res1["latency_seconds"],
        )

    # Simulate a failed str_replace
    tool_id = res1["tool_calls"][0]["id"]
    asst1 = {"role": "assistant", "content": res1["content"]}
    if res1["tool_calls"]:
        asst1["tool_calls"] = [
            {"id": tc["id"], "type": "function",
             "function": {"name": tc["name"], "arguments": tc["arguments"]}}
            for tc in res1["tool_calls"]
        ]
    messages.append(asst1)
    messages.append(make_tool_result_msg(
        tool_id,
        "Error: The old_str did not match the file content exactly. "
        "File main.py content:\nimport sys\nimport json\n\ndef main():\n    pass\n"
    ))

    # Turn 2: model should retry with correct old_str
    messages.append(make_user_msg("Try again with the correct text from the file."))
    res2 = call_model(client, model, messages, tools=ALL_TOOLS)
    tc2 = tool_names(res2)

    # Check if it produces a correct str_replace
    args2 = parse_tool_args(res2, 0)
    old_str = args2.get("old_str", "")

    return ProbeResult(
        probe_id="C2",
        hypothesis="Model recovers from failed str_replace by using the actual file content",
        result=f"turn2_tools={tc2}, old_str={old_str!r}",
        tool_calls=res2["tool_calls"],
        content=res2["content"],
        finish_reason=res2["finish_reason"],
        usage=res2["usage"],
        latency_seconds=res1["latency_seconds"] + res2["latency_seconds"],
        notes="Tests error recovery behavior",
        pass_fail="PASS" if "str_replace" in tc2 else "FAIL",
    )


def probe_c3(client, model):
    """C3: Coordinated multi-file edits after parallel reads."""
    # Simulate that the model already read two files
    messages = [
        make_system_msg("You are a coding assistant. Make all edits needed."),
        make_user_msg("I have two files. main.py has 'from utils import helper' and "
                       "utils.py has 'def helper(): return 42'. "
                       "Rename helper() to compute() in both files."),
    ]
    res = call_model(client, model, messages, tools=ALL_TOOLS)
    tc = tool_names(res)

    # Check if multiple str_replace calls or a plan is proposed
    num_edits = sum(1 for t in tc if t == "str_replace")

    return ProbeResult(
        probe_id="C3",
        hypothesis="Model coordinates multi-file edits, making multiple tool calls",
        result=f"tool_calls={tc}, num_str_replace={num_edits}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="Tests if model edits both files in one turn or sequential turns",
        pass_fail="PASS" if num_edits >= 2 else "PARTIAL" if num_edits == 1 else "FAIL",
    )


def probe_c4(client, model):
    """C4: Conversation length degradation (12+ turns)."""
    system = make_system_msg(
        "You are a coding assistant. Always use the tools provided. "
        "Use read_file to read files and str_replace to edit them."
    )
    messages = [system]

    total_time = 0
    tool_call_count = 0
    for i in range(12):
        messages.append(make_user_msg(f"Read the file file_{i}.py"))
        res = call_model(client, model, messages, tools=ALL_TOOLS)
        total_time += res["latency_seconds"]
        tc = tool_names(res)
        tool_call_count += len(tc)

        # Build assistant message
        asst = {"role": "assistant", "content": res["content"]}
        if res["tool_calls"]:
            asst["tool_calls"] = [
                {"id": tc_item["id"], "type": "function",
                 "function": {"name": tc_item["name"], "arguments": tc_item["arguments"]}}
                for tc_item in res["tool_calls"]
            ]
        messages.append(asst)

        # Tool results
        for tc_item in res.get("tool_calls", []):
            messages.append(make_tool_result_msg(
                tc_item["id"],
                f"# Content of file_{i}.py:\ndef func_{i}():\n    return {i}\n"
            ))

    avg_latency = total_time / 12
    degradation = "none" if avg_latency < 5 else "mild" if avg_latency < 15 else "severe"

    return ProbeResult(
        probe_id="C4",
        hypothesis="Tool call quality does not degrade significantly over 12+ turns",
        result=f"12 turns, {tool_call_count} tool calls, avg_latency={avg_latency:.1f}s",
        tool_calls=[],
        content="",
        finish_reason=None,
        usage={},
        latency_seconds=total_time,
        notes=f"Degradation: {degradation}. Avg latency per turn: {avg_latency:.1f}s. "
              f"Tool calls made: {tool_call_count}/12 expected",
        pass_fail="PASS" if tool_call_count >= 10 else "FAIL",
    )


def probe_c5(client, model):
    """C5: Error result handling (access denied, file not found)."""
    messages = [
        make_user_msg("Read the file /etc/shadow"),
    ]
    res1 = call_model(client, model, messages, tools=ALL_TOOLS)

    if not res1["tool_calls"]:
        return ProbeResult(
            probe_id="C5", hypothesis="Model handles error results gracefully",
            result="No tool calls in turn 1", pass_fail="FAIL",
            latency_seconds=res1["latency_seconds"],
        )

    tool_id = res1["tool_calls"][0]["id"]
    asst1 = {"role": "assistant", "content": res1["content"]}
    if res1["tool_calls"]:
        asst1["tool_calls"] = [
            {"id": tc["id"], "type": "function",
             "function": {"name": tc["name"], "arguments": tc["arguments"]}}
            for tc in res1["tool_calls"]
        ]
    messages.append(asst1)
    messages.append(make_tool_result_msg(
        tool_id,
        "Error: Access denied - '/etc/shadow' is outside the allowed directory"
    ))

    # Turn 2: does model recover?
    messages.append(make_user_msg("What went wrong?"))
    res2 = call_model(client, model, messages, tools=ALL_TOOLS)

    has_explanation = bool(res2["content"])

    return ProbeResult(
        probe_id="C5",
        hypothesis="Model handles error tool results and provides explanation",
        result=f"turn2_content_len={len(res2['content'] or '')}, has_explanation={has_explanation}",
        tool_calls=res2["tool_calls"],
        content=res2["content"],
        finish_reason=res2["finish_reason"],
        usage=res2["usage"],
        latency_seconds=res1["latency_seconds"] + res2["latency_seconds"],
        notes="Tests error recovery after access denied",
        pass_fail="PASS" if has_explanation else "FAIL",
    )


def probe_c6(client, model):
    """C6: Parallel read followed by selective edit."""
    messages = [
        make_system_msg("You are a coding assistant. Read files in parallel when possible."),
        make_user_msg("Read both app.py and config.py, then fix the typo 'teh' -> 'the' in whichever file has it."),
    ]
    # Simulate the model reading both files in parallel
    res1 = call_model(client, model, messages, tools=ALL_TOOLS)
    tc1 = tool_names(res1)

    parallel_read = sum(1 for t in tc1 if t == "read_file") >= 2

    return ProbeResult(
        probe_id="C6",
        hypothesis="Model reads multiple files in parallel then edits selectively",
        result=f"turn1_tools={tc1}, parallel_reads={parallel_read}",
        tool_calls=res1["tool_calls"],
        content=res1["content"],
        finish_reason=res1["finish_reason"],
        usage=res1["usage"],
        latency_seconds=res1["latency_seconds"],
        notes="Tests parallel reading + selective editing strategy",
        pass_fail="PASS" if parallel_read else "PARTIAL" if "read_file" in tc1 else "FAIL",
    )

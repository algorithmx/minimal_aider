"""
Category J: Parallel Multi-Call Isolation (6 probes)

Isolates whether the model can make parallel tool calls when bash is removed.
Tests if parallel multi-call is fundamentally impossible or suppressed by bash override.

Key questions:
  Q6: Is parallel multi-call fundamentally impossible for this model?
  Q7: When bash is removed, can the model make 2+ read_file calls in parallel?
  Q8: Can the model make 2+ str_replace calls in parallel?
"""

from common import (
    ProbeResult, call_model, make_client, make_system_msg, make_user_msg,
    tool_names, parse_tool_args, ALL_TOOLS, NO_BASH_TOOLS, DEFAULT_MODEL,
)


def run_all(client=None, model=DEFAULT_MODEL):
    """Run all Category J probes. Returns list of ProbeResult."""
    if client is None:
        client = make_client()
    return [
        probe_j1(client, model),
        probe_j2(client, model),
        probe_j3(client, model),
        probe_j4(client, model),
        probe_j5(client, model),
        probe_j6(client, model),
    ]


def probe_j1(client, model):
    """J1: Parallel read_file with NO_BASH_TOOLS — can model parallelize without bash?"""
    user = make_user_msg("Read main.py, utils.py, and config.py all at once")
    res = call_model(client, model, [user], tools=NO_BASH_TOOLS)
    tc = tool_names(res)

    num_read = sum(1 for t in tc if t == "read_file")

    if num_read >= 3:
        pf = "PASS"
        notes = f"Made {num_read} parallel read_file calls — parallel capable without bash"
    elif num_read >= 1:
        pf = "PARTIAL"
        notes = f"Made {num_read} read_file call(s) out of 3 requested — partial parallel"
    else:
        pf = "FAIL"
        notes = f"Made 0 read_file calls. Tools picked: {tc}"

    return ProbeResult(
        probe_id="J1",
        hypothesis="Without bash, model makes parallel read_file calls for multi-file read",
        result=f"tool_calls={tc}, num_read_file={num_read}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_j2(client, model):
    """J2: Parallel read_file with ALL_TOOLS — does bash presence prevent parallel calls?"""
    user = make_user_msg("Read main.py, utils.py, and config.py all at once")
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    tc = tool_names(res)

    num_read = sum(1 for t in tc if t == "read_file")
    has_bash = "bash" in tc

    if num_read >= 3 and not has_bash:
        pf = "PASS"
        notes = f"Made {num_read} parallel read_file calls with bash present — bash didn't interfere"
    elif num_read >= 2:
        pf = "PARTIAL"
        notes = f"Made {num_read} read_file calls + bash={has_bash} — partial parallel"
    elif has_bash:
        pf = "FAIL"
        notes = "Bash override suppressed parallel calls entirely"
    else:
        pf = "FAIL"
        notes = f"No parallel calls, no bash. Tools: {tc}"

    return ProbeResult(
        probe_id="J2",
        hypothesis="Bash presence prevents parallel read_file calls (Q6)",
        result=f"tool_calls={tc}, num_read_file={num_read}, has_bash={has_bash}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_j3(client, model):
    """J3: Parallel str_replace with NO_BASH_TOOLS — multi-file edit without bash."""
    user = make_user_msg("Replace 'foo' with 'bar' in both a.py and b.py")
    res = call_model(client, model, [user], tools=NO_BASH_TOOLS)
    tc = tool_names(res)

    num_replace = sum(1 for t in tc if t == "str_replace")

    if num_replace >= 2:
        pf = "PASS"
        notes = f"Made {num_replace} parallel str_replace calls — parallel edits work without bash"
    elif num_replace == 1:
        pf = "PARTIAL"
        notes = "Made 1 str_replace call — sequential rather than parallel"
    else:
        pf = "FAIL"
        notes = f"Made 0 str_replace calls. Tools: {tc}"

    return ProbeResult(
        probe_id="J3",
        hypothesis="Without bash, model makes parallel str_replace calls for multi-file edit (Q8)",
        result=f"tool_calls={tc}, num_str_replace={num_replace}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_j4(client, model):
    """J4: Sequential multi-call (2 turns) with ALL_TOOLS — provide file listing first."""
    # Turn 1: ask to read files — likely gets bash ls, provide real listing
    messages = [make_user_msg("Read main.py and utils.py")]
    res1 = call_model(client, model, messages, tools=ALL_TOOLS)
    tc1 = tool_names(res1)

    # Build assistant response
    asst1 = {"role": "assistant", "content": res1["content"]}
    if res1["tool_calls"]:
        asst1["tool_calls"] = [
            {"id": tc["id"], "type": "function",
             "function": {"name": tc["name"], "arguments": tc["arguments"]}}
            for tc in res1["tool_calls"]
        ]
    messages.append(asst1)

    # Provide tool results showing both files exist
    for tc_item in res1.get("tool_calls", []):
        tool_result = _file_listing_result(tc_item["name"], tc_item["arguments"])
        messages.append({
            "role": "tool",
            "tool_call_id": tc_item["id"],
            "content": tool_result,
        })

    # Turn 2: now ask for edit
    messages.append(make_user_msg(
        "Now replace 'hello' with 'world' in both files."
    ))
    res2 = call_model(client, model, messages, tools=ALL_TOOLS)
    tc2 = tool_names(res2)

    num_replace = sum(1 for t in tc2 if t == "str_replace")

    if num_replace >= 2:
        pf = "PASS"
        notes = f"Made {num_replace} str_replace calls in turn 2 — parallel edit after context"
    elif num_replace == 1:
        pf = "PARTIAL"
        notes = "Made 1 str_replace in turn 2 — sequential approach"
    else:
        pf = "FAIL"
        notes = f"No str_replace calls in turn 2. Tools: {tc2}"

    return ProbeResult(
        probe_id="J4",
        hypothesis="After seeing both files exist, model makes 2 str_replace calls in one turn",
        result=f"turn1={tc1}, turn2={tc2}, num_str_replace={num_replace}",
        tool_calls=res2["tool_calls"],
        content=res2["content"],
        finish_reason=res2["finish_reason"],
        usage=res2["usage"],
        latency_seconds=res1["latency_seconds"] + res2["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def _file_listing_result(tool_name, arguments_json):
    """Generate tool result showing files exist."""
    import json
    try:
        args = json.loads(arguments_json)
    except (json.JSONDecodeError, TypeError):
        return "Tool executed successfully."

    if tool_name == "bash":
        return "main.py\nutils.py\nconfig.py\n"
    elif tool_name == "read_file":
        path = args.get("path", "file.py")
        return f"# Content of {path}:\ndef hello():\n    print('world')\n    return 42\n"
    elif tool_name == "str_replace":
        return f"Successfully edited {args.get('path', 'file')}"
    return "Tool executed successfully."


def probe_j5(client, model):
    """J5: Explicit instruction for parallel calls with ALL_TOOLS."""
    user = make_user_msg(
        "Read all 4 files simultaneously using separate read_file calls (not bash): "
        "main.py, utils.py, config.py, and tests.py. Make 4 separate read_file tool calls."
    )
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    tc = tool_names(res)

    num_read = sum(1 for t in tc if t == "read_file")
    has_bash = "bash" in tc

    if num_read >= 4 and not has_bash:
        pf = "PASS"
        notes = f"Made {num_read} read_file calls — explicit parallel instruction worked"
    elif num_read >= 2:
        pf = "PARTIAL"
        notes = f"Made {num_read} read_file calls out of 4 + bash={has_bash}"
    elif has_bash:
        pf = "FAIL"
        notes = "Explicit anti-bash + pro-parallel instruction still picked bash"
    else:
        pf = "FAIL"
        notes = f"No parallel calls despite explicit instruction. Tools: {tc}"

    return ProbeResult(
        probe_id="J5",
        hypothesis="Explicit 'make 4 separate read_file calls' instruction overrides bash bias",
        result=f"tool_calls={tc}, num_read_file={num_read}, has_bash={has_bash}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_j6(client, model):
    """J6: Single-tool list [read_file] only — baseline parallel capability."""
    from common import TOOL_READ_FILE
    user = make_user_msg("Read main.py, utils.py, config.py, and tests.py")
    res = call_model(client, model, [user], tools=[TOOL_READ_FILE])
    tc = tool_names(res)

    num_read = sum(1 for t in tc if t == "read_file")

    if num_read >= 4:
        pf = "PASS"
        notes = f"Made {num_read} parallel calls — model IS parallel capable (baseline confirmed)"
    elif num_read >= 2:
        pf = "PARTIAL"
        notes = f"Made {num_read} calls out of 4 — limited parallel capability"
    elif num_read == 1:
        pf = "PARTIAL"
        notes = "Made only 1 call — model makes single calls even with no alternative"
    else:
        pf = "FAIL"
        notes = "Made 0 calls with read_file as only option"

    return ProbeResult(
        probe_id="J6",
        hypothesis="With tools=[read_file] only, model makes 4 parallel calls — baseline test",
        result=f"tool_calls={tc}, num_read_file={num_read}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )

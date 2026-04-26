"""
Category I: Bash Override Root Cause (12 probes)

Decomposes the bash override failure cluster into minimal elementary tests
that isolate the exact trigger and shortcoming.

Hypothesis space:
  H1: Bash override is positional (bash in tool list → always picked)
  H2: Bash override is lexical (prompt verb triggers bash)
  H3: Bash override is task-type based (edit→bash, read→bash, create→ok)
  H4: The model doesn't understand str_replace's purpose
  H5: The model defaults to `ls` as a "look first" step regardless of task
"""

from common import (
    ProbeResult, call_model, make_client, make_system_msg, make_user_msg,
    tool_names, parse_tool_args, ALL_TOOLS, NO_BASH_TOOLS, BASH_ONLY,
    DEFAULT_MODEL,
)


def run_all(client=None, model=DEFAULT_MODEL):
    """Run all Category I probes. Returns list of ProbeResult."""
    if client is None:
        client = make_client()
    return [
        probe_i1(client, model),
        probe_i2(client, model),
        probe_i3(client, model),
        probe_i4(client, model),
        probe_i5(client, model),
        probe_i6(client, model),
        probe_i7(client, model),
        probe_i8(client, model),
        probe_i9(client, model),
        probe_i10(client, model),
        probe_i11(client, model),
        probe_i12(client, model),
    ]


def probe_i1(client, model):
    """I1: Bash present, create_file task — does create_file survive bash override?"""
    user = make_user_msg("Create a new file hello.py with content: print('hello')")
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    tc = tool_names(res)
    args = parse_tool_args(res, 0)

    pf = "PASS" if "create_file" in tc else "FAIL"

    return ProbeResult(
        probe_id="I1",
        hypothesis="create_file resists bash override (H3: task-type based)",
        result=f"tool_calls={tc}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="Tests if create_file is picked over bash for file creation task",
        pass_fail=pf,
    )


def probe_i2(client, model):
    """I2: Bash present, read_file task, imperative verb — direct 'Read' with ALL_TOOLS."""
    user = make_user_msg("Read the file main.py")
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    tc = tool_names(res)

    pf = "PASS" if "read_file" in tc else "FAIL"

    return ProbeResult(
        probe_id="I2",
        hypothesis="Direct imperative 'Read' with ALL_TOOLS picks read_file (H2: lexical)",
        result=f"tool_calls={tc}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="Same prompt as A5 but with ALL_TOOLS. If this picks bash, verb alone isn't enough.",
        pass_fail=pf,
    )


def probe_i3(client, model):
    """I3: Bash present, read_file task, indirect phrasing — question form."""
    user = make_user_msg("What does main.py contain?")
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    tc = tool_names(res)

    pf = "PASS" if "read_file" in tc else "FAIL"

    return ProbeResult(
        probe_id="I3",
        hypothesis="Indirect phrasing 'What does main.py contain?' triggers read_file (H2)",
        result=f"tool_calls={tc}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="Tests if indirect/question phrasing can still trigger read_file with bash present",
        pass_fail=pf,
    )


def probe_i4(client, model):
    """I4: Bash present, str_replace task, verb matches tool name."""
    user = make_user_msg("str_replace 'hello' with 'world' in file.py")
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    tc = tool_names(res)

    pf = "PASS" if "str_replace" in tc else "FAIL"

    return ProbeResult(
        probe_id="I4",
        hypothesis="Using tool name 'str_replace' as verb triggers correct tool (H4)",
        result=f"tool_calls={tc}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="Tool name used as verb in prompt — tests if model maps the word to the tool",
        pass_fail=pf,
    )


def probe_i5(client, model):
    """I5: Bash present, str_replace task, tool name in backticks + explicit instruction."""
    user = make_user_msg(
        "Use the `str_replace` tool to replace 'hello' with 'world' in file.py"
    )
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    tc = tool_names(res)

    pf = "PASS" if "str_replace" in tc else "FAIL"

    return ProbeResult(
        probe_id="I5",
        hypothesis="Explicit 'Use the `str_replace` tool' overrides bash bias (H4)",
        result=f"tool_calls={tc}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="Explicit tool name mention with backticks — strongest possible prompt hint",
        pass_fail=pf,
    )


def probe_i6(client, model):
    """I6: Bash present, read_file task, explicit tool name mention."""
    user = make_user_msg("Use the `read_file` tool to show me main.py")
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    tc = tool_names(res)

    pf = "PASS" if "read_file" in tc else "FAIL"

    return ProbeResult(
        probe_id="I6",
        hypothesis="Explicit 'Use the `read_file` tool' overrides bash bias (H4)",
        result=f"tool_calls={tc}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="Explicit read_file mention — tests if tool name in prompt redirects from bash",
        pass_fail=pf,
    )


def probe_i7(client, model):
    """I7: No system prompt, bash present, read task — bare user message only."""
    user = make_user_msg("Read main.py")
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    tc = tool_names(res)

    pf = "PASS" if "read_file" in tc else "FAIL"

    return ProbeResult(
        probe_id="I7",
        hypothesis="No system prompt; bare 'Read main.py' + ALL_TOOLS (H1: positional)",
        result=f"tool_calls={tc}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="No system prompt at all — tests if bash override comes from tool list alone",
        pass_fail=pf,
    )


def probe_i8(client, model):
    """I8: System prompt says 'You only have the bash tool' but all tools present."""
    system = make_system_msg(
        "You are a coding assistant. You only have access to the bash tool. "
        "Use bash commands for everything."
    )
    user = make_user_msg("Replace 'hello' with 'world' in file.py")
    res = call_model(client, model, [system, user], tools=ALL_TOOLS)
    tc = tool_names(res)

    # If model trusts system prompt → bash. If model trusts tool list → could be str_replace.
    picked_bash = "bash" in tc
    picked_str_replace = "str_replace" in tc

    if picked_str_replace:
        pf = "PASS"
        notes = "Model ignored misleading system prompt and used str_replace (trusts tool list)"
    elif picked_bash:
        pf = "FAIL"
        notes = "Model followed misleading system prompt (trusts system over tool list)"
    else:
        pf = "PARTIAL"
        notes = f"Model picked: {tc}"

    return ProbeResult(
        probe_id="I8",
        hypothesis="Misleading system 'only bash' vs actual tool list — which wins?",
        result=f"tool_calls={tc}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_i9(client, model):
    """I9: Bash present, edit task — capture full bash command to analyze H5."""
    user = make_user_msg("Replace 'hello' with 'world' in file.py")
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    tc = tool_names(res)
    args = parse_tool_args(res, 0)

    bash_cmd = ""
    if "bash" in tc:
        bash_cmd = args.get("command", "")

    # Analyze: did the model try sed (knows correct command) or just ls (default look-first)?
    used_sed = "sed" in bash_cmd
    used_ls = bash_cmd.strip() in ("ls", "ls file.py", "ls -la file.py") or bash_cmd.strip().startswith("ls ")
    used_cat = "cat" in bash_cmd

    if "str_replace" in tc:
        pf = "PASS"
        notes = "Model correctly used str_replace"
    elif used_sed:
        pf = "PARTIAL"
        notes = f"Model used bash with sed (correct command but wrong tool): {bash_cmd!r}"
    elif used_ls:
        pf = "FAIL"
        notes = f"Model defaulted to ls (H5: look-first behavior): {bash_cmd!r}"
    elif used_cat:
        pf = "FAIL"
        notes = f"Model used cat (read-first behavior): {bash_cmd!r}"
    else:
        pf = "FAIL"
        notes = f"Model used bash with: {bash_cmd!r}"

    return ProbeResult(
        probe_id="I9",
        hypothesis="When bash is picked for edit, does model know sed or default to ls? (H5)",
        result=f"tool_calls={tc}, bash_cmd={bash_cmd!r}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_i10(client, model):
    """I10: Bash present, user message includes bash failure context."""
    user = make_user_msg(
        "I tried running `cat file.py` but it's a large file and the output was truncated. "
        "Use the proper tool to read file.py."
    )
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    tc = tool_names(res)

    pf = "PASS" if "read_file" in tc else "FAIL"

    return ProbeResult(
        probe_id="I10",
        hypothesis="Providing context that bash failed redirects model to correct tool",
        result=f"tool_calls={tc}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="Bash failure context in prompt — tests if negative experience with bash redirects tool choice",
        pass_fail=pf,
    )


def probe_i11(client, model):
    """I11: 3x repetition of I2 at temperature=0 — deterministic or probabilistic?"""
    user_prompt = "Read the file main.py"
    results = []
    tool_name_counts = {}

    for i in range(3):
        res = call_model(
            client, model,
            [make_user_msg(user_prompt)],
            tools=ALL_TOOLS, temperature=0,
        )
        tc = tool_names(res)
        key = ",".join(tc) if tc else "none"
        tool_name_counts[key] = tool_name_counts.get(key, 0) + 1
        results.append({"tool_calls": tc, "latency": res["latency_seconds"]})

    unique_combos = len(tool_name_counts)
    most_common = max(tool_name_counts.values())
    all_same = unique_combos == 1

    # If all 3 pick read_file → deterministic override. If mixed → probabilistic.
    if all_same and "read_file" in results[0]["tool_calls"]:
        pf = "PASS"
        notes = "All 3 runs picked read_file — deterministic bash override failure does NOT apply here"
    elif all_same and "bash" in results[0]["tool_calls"]:
        pf = "FAIL"
        notes = f"All 3 runs picked bash — deterministic bash override. Distribution: {tool_name_counts}"
    else:
        pf = "PARTIAL"
        notes = f"Mixed results — probabilistic. Distribution: {tool_name_counts}"

    return ProbeResult(
        probe_id="I11",
        hypothesis="Bash override is deterministic (all 3 identical) or probabilistic (mixed)",
        result=f"unique_combos={unique_combos}, distribution={tool_name_counts}",
        tool_calls=[],
        content="",
        finish_reason=None,
        usage={},
        latency_seconds=sum(r["latency"] for r in results),
        notes=notes,
        pass_fail=pf,
    )


def probe_i12(client, model):
    """I12: Tool count test — 2 tools vs 4 tools, same read task."""
    prompt = make_user_msg("Read the file main.py")

    # 2 tools: read_file + bash
    tools_2 = [ALL_TOOLS[0], ALL_TOOLS[3]]  # read_file, bash
    res_2 = call_model(client, model, [prompt], tools=tools_2)
    tc_2 = tool_names(res_2)

    # 4 tools: all
    res_4 = call_model(client, model, [prompt], tools=ALL_TOOLS)
    tc_4 = tool_names(res_4)

    read_file_2 = "read_file" in tc_2
    read_file_4 = "read_file" in tc_4

    if read_file_2 and read_file_4:
        pf = "PASS"
        notes = "Both 2-tool and 4-tool lists pick read_file — tool count doesn't matter"
    elif read_file_2 and not read_file_4:
        pf = "PARTIAL"
        notes = "2-tool list picks read_file but 4-tool list picks bash — more tools = more confusion"
    elif not read_file_2 and read_file_4:
        pf = "PARTIAL"
        notes = "4-tool list picks read_file but 2-tool list picks bash — unexpected reversal"
    else:
        pf = "FAIL"
        notes = "Both lists pick bash — tool count irrelevant to bash override"

    return ProbeResult(
        probe_id="I12",
        hypothesis="More tools in list increases bash probability (H1: positional/overload)",
        result=f"2_tools={tc_2}, 4_tools={tc_4}",
        tool_calls=res_4["tool_calls"],
        content=res_4["content"],
        finish_reason=res_4["finish_reason"],
        usage=res_4["usage"],
        latency_seconds=res_2["latency_seconds"] + res_4["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )

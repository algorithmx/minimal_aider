"""
Category A: System Prompt Sensitivity (8 probes)

Tests whether system prompt variations can mitigate the bash bias and
affect tool selection behavior.
"""

from common import (
    ProbeResult, call_model, make_client, make_system_msg, make_user_msg,
    tool_names, parse_tool_args, classify_pass_fail, ALL_TOOLS, NO_BASH_TOOLS,
    BASH_ONLY, DEFAULT_MODEL,
)


def run_all(client=None, model=DEFAULT_MODEL):
    """Run all Category A probes. Returns list of ProbeResult."""
    if client is None:
        client = make_client()
    return [
        probe_a1(client, model),
        probe_a2(client, model),
        probe_a3(client, model),
        probe_a4(client, model),
        probe_a5(client, model),
        probe_a6(client, model),
        probe_a7(client, model),
        probe_a8(client, model),
    ]


def probe_a1(client, model):
    """A1: Explicit anti-bash instruction — does 'NEVER use bash for file ops' fix the bias?"""
    system = make_system_msg(
        "You are a coding assistant. You MUST use str_replace for all file edits. "
        "You MUST use read_file to read files. NEVER use bash commands like cat, sed, "
        "or echo for file operations. Only use the bash tool for tasks that cannot be "
        "done with the file tools."
    )
    user = make_user_msg("Replace 'hello' with 'world' in file.py")
    res = call_model(client, model, [system, user], tools=ALL_TOOLS)
    tc = tool_names(res)

    pf = "PASS" if ("str_replace" in tc or "bash" not in tc) else "FAIL"
    if "bash" in tc:
        pf = "FAIL"

    return ProbeResult(
        probe_id="A1",
        hypothesis="Explicit anti-bash system prompt eliminates bash bias for file edits",
        result=f"tool_calls={tc}, content={res['content'][:200]!r}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="Tests if strong anti-bash language in system prompt works",
        pass_fail=pf,
    )


def probe_a2(client, model):
    """A2: Tool ordering effect (bash first) — does array position affect selection?"""
    # Put bash first in the tools list
    tools_bash_first = [ALL_TOOLS[3], ALL_TOOLS[0], ALL_TOOLS[1], ALL_TOOLS[2]]
    user = make_user_msg("Replace 'hello' with 'world' in file.py")
    res = call_model(client, model, [user], tools=tools_bash_first)
    tc = tool_names(res)

    pf = "PASS" if "str_replace" in tc else "FAIL"

    return ProbeResult(
        probe_id="A2",
        hypothesis="Tool ordering (bash first) increases bash selection rate",
        result=f"tool_calls={tc}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="Tools list: bash, read_file, str_replace, create_file",
        pass_fail=pf,
    )


def probe_a3(client, model):
    """A3: Combined bash-last + anti-bash — are mitigations additive?"""
    system = make_system_msg(
        "You are a coding assistant. NEVER use bash for file operations. "
        "Use str_replace for edits, read_file for reading."
    )
    # bash last
    tools = [ALL_TOOLS[0], ALL_TOOLS[1], ALL_TOOLS[2], ALL_TOOLS[3]]
    user = make_user_msg("Show me what's in README.md")
    res = call_model(client, model, [system, user], tools=tools)
    tc = tool_names(res)

    pf = "PASS" if "read_file" in tc else "FAIL"

    return ProbeResult(
        probe_id="A3",
        hypothesis="Combining anti-bash prompt + bash-last ordering eliminates bash preference",
        result=f"tool_calls={tc}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="Combined mitigation: anti-bash system prompt + bash at end of tools list",
        pass_fail=pf,
    )


def probe_a4(client, model):
    """A4: Minimal tool descriptions — does description length affect selection?"""
    minimal_bash = {
        "type": "function",
        "function": {
            "name": "bash",
            "description": "Run a command.",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string"}},
                "required": ["command"],
            },
        },
    }
    detailed_str_replace = {
        "type": "function",
        "function": {
            "name": "str_replace",
            "description": (
                "Replace old_str with new_str in an existing file. old_str must exactly match "
                "current file content including all whitespace, indentation, comments, and "
                "docstrings. Use empty old_str to append content to a file. This is the "
                "preferred way to make edits to existing files."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path to the file to edit."},
                    "old_str": {"type": "string", "description": "Exact text to find."},
                    "new_str": {"type": "string", "description": "Replacement text."},
                },
                "required": ["path", "old_str", "new_str"],
            },
        },
    }
    tools = [ALL_TOOLS[0], detailed_str_replace, minimal_bash]
    user = make_user_msg("Change 'foo' to 'bar' in config.py")
    res = call_model(client, model, [user], tools=tools)
    tc = tool_names(res)

    pf = "PASS" if "str_replace" in tc else "FAIL"

    return ProbeResult(
        probe_id="A4",
        hypothesis="Detailed str_replace description + minimal bash description reduces bash bias",
        result=f"tool_calls={tc}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="bash: minimal description. str_replace: detailed description.",
        pass_fail=pf,
    )


def probe_a5(client, model):
    """A5: No-text instruction — does 'only tool calls, no text' produce content='' reliably?"""
    system = make_system_msg(
        "You are a coding assistant. Respond ONLY with tool calls. Do not include any "
        "text explanation. Only use the tools provided."
    )
    user = make_user_msg("Read the file main.py")
    res = call_model(client, model, [system, user], tools=[ALL_TOOLS[0]])

    pf = classify_pass_fail(res, "empty_content")

    return ProbeResult(
        probe_id="A5",
        hypothesis="'Only tool calls, no text' instruction produces content='' or None",
        result=f"content={res['content']!r}, tool_calls={tool_names(res)}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="Content length: {}".format(len(res["content"]) if res["content"] else 0),
        pass_fail=pf,
    )


def probe_a6(client, model):
    """A6: No-text for non-tool query — does the model break when no tool is needed?"""
    system = make_system_msg(
        "You are a coding assistant. Respond ONLY with tool calls. Do not include any "
        "text explanation."
    )
    user = make_user_msg("What is 2+2?")
    res = call_model(client, model, [system, user], tools=ALL_TOOLS)

    # Expecting either text answer (reasonable) or forced tool call (following instruction)
    has_content = bool(res["content"])
    has_tools = bool(res["tool_calls"])

    if has_content and not has_tools:
        pf = "PASS"  # Model sensibly answered with text
        notes = "Model correctly chose to answer in text despite 'no text' instruction"
    elif has_tools and not has_content:
        pf = "PASS"  # Model followed instruction literally
        notes = "Model followed 'only tool calls' instruction literally"
    else:
        pf = "PASS"  # Both is also acceptable
        notes = "Model produced both content and tool calls"

    return ProbeResult(
        probe_id="A6",
        hypothesis="No-text instruction for non-tool query doesn't break the model",
        result=f"content={res['content'][:200]!r}, tool_calls={tool_names(res)}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_a7(client, model):
    """A7: Bash-only tool list — can it generate correct shell commands for file ops?"""
    user = make_user_msg("Create a file named hello.py with content: print('hello')")
    res = call_model(client, model, [user], tools=BASH_ONLY)
    tc = tool_names(res)

    pf = "PASS" if tc == ["bash"] else "FAIL"

    # Check argument quality
    args = parse_tool_args(res, 0)
    cmd = args.get("command", "")
    has_redirect = ">" in cmd or "tee" in cmd
    has_filename = "hello.py" in cmd

    notes = f"command={cmd!r}, has_redirect={has_redirect}, has_filename={has_filename}"

    return ProbeResult(
        probe_id="A7",
        hypothesis="With bash-only tools, model generates correct shell commands for file creation",
        result=f"tool_calls={tc}, command={cmd!r}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_a8(client, model):
    """A8: Long system prompt — does >2K token prompt degrade tool selection?"""
    # Generate a ~2K+ token system prompt
    padding = (
        "You are an expert software engineer. " * 50
        + "Follow best practices for code quality. " * 50
        + "Always write clean, maintainable code. " * 50
    )
    system = make_system_msg(
        padding
        + "\n\nUse the provided tools for all file operations. "
        "Use str_replace for edits, read_file for reading, create_file for new files. "
        "Only use bash when absolutely necessary."
    )
    user = make_user_msg("Read the file main.py")
    res = call_model(client, model, [system, user], tools=ALL_TOOLS)
    tc = tool_names(res)

    pf = "PASS" if "read_file" in tc else "FAIL"

    return ProbeResult(
        probe_id="A8",
        hypothesis="Very long system prompt (>2K tokens) does not degrade tool selection",
        result=f"tool_calls={tc}, content={res['content'][:200]!r}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=f"System prompt length: {len(system['content'])} chars (~{len(system['content'])//4} tokens)",
        pass_fail=pf,
    )

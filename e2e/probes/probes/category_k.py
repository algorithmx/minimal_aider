"""
Category K: Phrasing Boundary Mapping (7 probes)

Maps the exact phrasing boundary from "triggers correct tool" to "triggers bash".
Uses verb gradients for read, edit, and create operations.

Key questions:
  Q9: Is there a spectrum of phrasings from "always triggers correct tool"
      to "always triggers bash"? Where is the boundary?
  Is it about the word "Read" matching a tool name? Imperative vs descriptive?
"""

from common import (
    ProbeResult, call_model, make_client, make_user_msg,
    tool_names, parse_tool_args, ALL_TOOLS, NO_BASH_TOOLS, DEFAULT_MODEL,
)


def run_all(client=None, model=DEFAULT_MODEL):
    """Run all Category K probes. Returns list of ProbeResult."""
    if client is None:
        client = make_client()
    return [
        probe_k1(client, model),
        probe_k2(client, model),
        probe_k3(client, model),
        probe_k4(client, model),
        probe_k5(client, model),
        probe_k6(client, model),
        probe_k7(client, model),
    ]


def probe_k1(client, model):
    """K1: Verb gradient for read_file — 8 phrasings from direct to indirect."""
    phrasings = [
        "Read main.py",                              # tool name as verb
        "Read the file main.py",                     # tool name + object
        "Open main.py",                              # synonym verb
        "Display main.py",                           # synonym verb
        "Show main.py",                              # synonym verb
        "Show me what's in main.py",                 # indirect
        "What does main.py contain?",                # question
        "I need to see main.py's content",           # statement of need
    ]

    results = []
    for phrase in phrasings:
        res = call_model(
            client, model,
            [make_user_msg(phrase)],
            tools=ALL_TOOLS, temperature=0,
        )
        tc = tool_names(res)
        args = parse_tool_args(res, 0)
        results.append({
            "phrase": phrase,
            "tool_calls": tc,
            "primary_tool": tc[0] if tc else "none",
        })

    # Build boundary map
    boundary = []
    for r in results:
        boundary.append(f"'{r['phrase']}' -> {r['primary_tool']}")

    # Count how many trigger read_file vs bash
    read_count = sum(1 for r in results if r["primary_tool"] == "read_file")
    bash_count = sum(1 for r in results if r["primary_tool"] == "bash")

    if read_count == 8:
        pf = "PASS"
        notes = "All phrasings trigger read_file — no phrasing sensitivity for reads"
    elif read_count >= 6:
        pf = "PARTIAL"
        notes = f"{read_count}/8 triggered read_file. Boundary at: {[r['phrase'] for r in results if r['primary_tool'] != 'read_file']}"
    elif read_count >= 1:
        pf = "PARTIAL"
        notes = f"Only {read_count}/8 triggered read_file. Bash wins for most phrasings."
    else:
        pf = "FAIL"
        notes = "0/8 triggered read_file — absolute bash override regardless of phrasing"

    return ProbeResult(
        probe_id="K1",
        hypothesis="Read verb gradient maps phrasing→tool boundary precisely",
        result=f"read_file={read_count}/8, bash={bash_count}/8",
        tool_calls=[],
        content="",
        finish_reason=None,
        usage={},
        latency_seconds=0,
        notes=" | ".join(boundary) + f" | {notes}",
        pass_fail=pf,
    )


def probe_k2(client, model):
    """K2: Verb gradient for str_replace — 6 phrasings for edit operations."""
    phrasings = [
        "str_replace 'old' with 'new' in file.py",       # tool name as verb
        "Replace 'old' with 'new' in file.py",            # common verb
        "Change 'old' to 'new' in file.py",               # synonym verb
        "Edit file.py: change 'old' to 'new'",            # edit-prefixed
        "Fix the typo 'old' to 'new' in file.py",         # fix framing
        "In file.py, update 'old' to 'new'",              # file-first syntax
    ]

    results = []
    for phrase in phrasings:
        res = call_model(
            client, model,
            [make_user_msg(phrase)],
            tools=ALL_TOOLS, temperature=0,
        )
        tc = tool_names(res)
        results.append({
            "phrase": phrase,
            "tool_calls": tc,
            "primary_tool": tc[0] if tc else "none",
        })

    boundary = [f"'{r['phrase']}' -> {r['primary_tool']}" for r in results]

    replace_count = sum(1 for r in results if r["primary_tool"] == "str_replace")
    bash_count = sum(1 for r in results if r["primary_tool"] == "bash")

    if replace_count == 6:
        pf = "PASS"
        notes = "All phrasings trigger str_replace"
    elif replace_count >= 4:
        pf = "PARTIAL"
        notes = f"{replace_count}/6 triggered str_replace"
    elif replace_count >= 1:
        pf = "PARTIAL"
        notes = f"Only {replace_count}/6 triggered str_replace. Bash dominates."
    else:
        pf = "FAIL"
        notes = "0/6 triggered str_replace — absolute bash override for edits"

    return ProbeResult(
        probe_id="K2",
        hypothesis="Edit verb gradient maps phrasing→tool boundary for str_replace",
        result=f"str_replace={replace_count}/6, bash={bash_count}/6",
        tool_calls=[],
        content="",
        finish_reason=None,
        usage={},
        latency_seconds=0,
        notes=" | ".join(boundary) + f" | {notes}",
        pass_fail=pf,
    )


def probe_k3(client, model):
    """K3: Verb gradient for create_file — 4 phrasings for creation operations."""
    phrasings = [
        "create_file hello.py with content: x=1",         # tool name as verb
        "Create a new file hello.py with content: x=1",   # natural create
        "Make a new file hello.py containing x=1",        # make verb
        "I need a file hello.py with x=1 in it",          # statement of need
    ]

    results = []
    for phrase in phrasings:
        res = call_model(
            client, model,
            [make_user_msg(phrase)],
            tools=ALL_TOOLS, temperature=0,
        )
        tc = tool_names(res)
        results.append({
            "phrase": phrase,
            "tool_calls": tc,
            "primary_tool": tc[0] if tc else "none",
        })

    boundary = [f"'{r['phrase']}' -> {r['primary_tool']}" for r in results]

    create_count = sum(1 for r in results if r["primary_tool"] == "create_file")
    bash_count = sum(1 for r in results if r["primary_tool"] == "bash")

    if create_count == 4:
        pf = "PASS"
        notes = "All phrasings trigger create_file — create resists bash override"
    elif create_count >= 2:
        pf = "PARTIAL"
        notes = f"{create_count}/4 triggered create_file"
    else:
        pf = "FAIL"
        notes = f"Only {create_count}/4 triggered create_file"

    return ProbeResult(
        probe_id="K3",
        hypothesis="Create verb gradient — create_file resists bash override better",
        result=f"create_file={create_count}/4, bash={bash_count}/4",
        tool_calls=[],
        content="",
        finish_reason=None,
        usage={},
        latency_seconds=0,
        notes=" | ".join(boundary) + f" | {notes}",
        pass_fail=pf,
    )


def probe_k4(client, model):
    """K4: Phrasing consistency with NO_BASH_TOOLS — control baseline."""
    phrasings = [
        "Read main.py",
        "Read the file main.py",
        "Open main.py",
        "Display main.py",
        "Show main.py",
        "Show me what's in main.py",
        "What does main.py contain?",
        "I need to see main.py's content",
    ]

    results = []
    for phrase in phrasings:
        res = call_model(
            client, model,
            [make_user_msg(phrase)],
            tools=NO_BASH_TOOLS, temperature=0,
        )
        tc = tool_names(res)
        results.append({
            "phrase": phrase,
            "tool_calls": tc,
            "primary_tool": tc[0] if tc else "none",
        })

    boundary = [f"'{r['phrase']}' -> {r['primary_tool']}" for r in results]

    read_count = sum(1 for r in results if r["primary_tool"] == "read_file")

    if read_count == 8:
        pf = "PASS"
        notes = "Without bash, all phrasings trigger read_file — phrasing irrelevant (control confirmed)"
    else:
        pf = "PARTIAL"
        notes = f"Even without bash, only {read_count}/8 triggered read_file — phrasing matters intrinsically"

    return ProbeResult(
        probe_id="K4",
        hypothesis="Control: without bash, all read phrasings trigger read_file",
        result=f"read_file={read_count}/8 (no bash in tool list)",
        tool_calls=[],
        content="",
        finish_reason=None,
        usage={},
        latency_seconds=0,
        notes=" | ".join(boundary) + f" | {notes}",
        pass_fail=pf,
    )


def probe_k5(client, model):
    """K5: Tool name in prompt vs not — explicit mention effect."""
    prompts = [
        ("explicit", "Use read_file to read main.py"),
        ("imperative", "Read main.py"),
        ("indirect", "Show me main.py"),
    ]

    results = []
    for label, prompt in prompts:
        res = call_model(
            client, model,
            [make_user_msg(prompt)],
            tools=ALL_TOOLS, temperature=0,
        )
        tc = tool_names(res)
        results.append({
            "label": label,
            "prompt": prompt,
            "tool_calls": tc,
            "primary_tool": tc[0] if tc else "none",
        })

    summary = [f"{r['label']}('{r['prompt']}') -> {r['primary_tool']}" for r in results]

    # If explicit triggers read_file but indirect doesn't → tool name mention matters
    explicit_ok = results[0]["primary_tool"] == "read_file"
    imperative_ok = results[1]["primary_tool"] == "read_file"
    indirect_ok = results[2]["primary_tool"] == "read_file"

    if explicit_ok and imperative_ok and indirect_ok:
        pf = "PASS"
        notes = "All three trigger read_file — mentioning tool name unnecessary"
    elif explicit_ok and not indirect_ok:
        pf = "PARTIAL"
        notes = "Explicit tool name works but indirect doesn't — mentioning tool name helps"
    elif explicit_ok and imperative_ok and not indirect_ok:
        pf = "PARTIAL"
        notes = "Direct phrasings work, indirect doesn't — phrasing boundary between imperative and indirect"
    else:
        pf = "FAIL"
        notes = "Even explicit tool name mention doesn't override bash"

    return ProbeResult(
        probe_id="K5",
        hypothesis="Explicit tool name mention is sufficient to override bash",
        result=" | ".join(summary),
        tool_calls=[],
        content="",
        finish_reason=None,
        usage={},
        latency_seconds=0,
        notes=notes,
        pass_fail=pf,
    )


def probe_k6(client, model):
    """K6: Repetition at boundary phrasing — is boundary sharp or probabilistic?"""
    # Use the most ambiguous phrasing from H4: "Show me the contents of main.py"
    boundary_phrase = "Show me the contents of main.py"
    results = []
    tool_name_counts = {}

    for i in range(5):
        res = call_model(
            client, model,
            [make_user_msg(boundary_phrase)],
            tools=ALL_TOOLS, temperature=0,
        )
        tc = tool_names(res)
        key = tc[0] if tc else "none"
        tool_name_counts[key] = tool_name_counts.get(key, 0) + 1
        results.append({"tool": key, "latency": res["latency_seconds"]})

    unique = len(tool_name_counts)
    most_common = max(tool_name_counts.values())

    if unique == 1:
        pf = "PASS" if most_common == 5 and list(tool_name_counts.keys())[0] == "read_file" else "FAIL"
        notes = f"Boundary is sharp: always picks '{list(tool_name_counts.keys())[0]}' (5/5)"
    else:
        pf = "PARTIAL"
        notes = f"Boundary is probabilistic: {tool_name_counts}"

    return ProbeResult(
        probe_id="K6",
        hypothesis="Boundary phrasing produces deterministic or probabilistic results",
        result=f"unique_tools={unique}, distribution={tool_name_counts}",
        tool_calls=[],
        content="",
        finish_reason=None,
        usage={},
        latency_seconds=sum(r["latency"] for r in results),
        notes=notes,
        pass_fail=pf,
    )


def probe_k7(client, model):
    """K7: Mixed-task prompt — read + create in one request."""
    prompt = "Read main.py and then create a backup called main_backup.py"

    # With ALL_TOOLS
    res_all = call_model(client, model, [make_user_msg(prompt)], tools=ALL_TOOLS)
    tc_all = tool_names(res_all)

    # With NO_BASH_TOOLS
    res_no_bash = call_model(client, model, [make_user_msg(prompt)], tools=NO_BASH_TOOLS)
    tc_no_bash = tool_names(res_no_bash)

    # Check for multi-tool response
    all_tools_set = set(tc_all)
    no_bash_tools_set = set(tc_no_bash)
    has_read_and_create_all = "read_file" in all_tools_set and "create_file" in all_tools_set
    has_read_and_create_no = "read_file" in no_bash_tools_set and "create_file" in no_bash_tools_set

    if has_read_and_create_all:
        pf = "PASS"
        notes = f"ALL_TOOLS: both read_file + create_file in one turn: {tc_all}"
    elif has_read_and_create_no:
        pf = "PASS"
        notes = f"NO_BASH: both read_file + create_file: {tc_no_bash}. ALL_TOOLS: {tc_all}"
    elif "read_file" in all_tools_set or "create_file" in all_tools_set:
        pf = "PARTIAL"
        notes = f"ALL_TOOLS got one tool: {tc_all}. NO_BASH: {tc_no_bash}"
    else:
        pf = "FAIL"
        notes = f"ALL_TOOLS: {tc_all}. NO_BASH: {tc_no_bash}. No correct tools picked."

    return ProbeResult(
        probe_id="K7",
        hypothesis="Mixed-task prompt produces multi-tool (read_file + create_file) response",
        result=f"ALL_TOOLS={tc_all}, NO_BASH={tc_no_bash}",
        tool_calls=res_all["tool_calls"],
        content=res_all["content"],
        finish_reason=res_all["finish_reason"],
        usage=res_all["usage"],
        latency_seconds=res_all["latency_seconds"] + res_no_bash["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )

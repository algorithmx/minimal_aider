"""
Category H: Consistency and Determinism (4 probes)

Tests reproducibility, system load sensitivity, and prompt rephrasing effects.
"""

import hashlib
import time

from common import (
    ProbeResult, call_model, make_client, make_user_msg,
    tool_names, parse_tool_args, classify_pass_fail, ALL_TOOLS, DEFAULT_MODEL,
)


def run_all(client=None, model=DEFAULT_MODEL):
    if client is None:
        client = make_client()
    return [
        probe_h1(client, model),
        probe_h2(client, model),
        probe_h3(client, model),
        probe_h4(client, model),
    ]


def probe_h1(client, model):
    """H1: 10x repetition at temperature=0."""
    prompt = make_user_msg("Read the file main.py")
    results = []
    tool_name_counts = {}
    arg_hashes = []

    for i in range(10):
        res = call_model(client, model, [prompt], tools=ALL_TOOLS, temperature=0)
        tc = tool_names(res)
        results.append({
            "tool_calls": tc,
            "finish_reason": res["finish_reason"],
            "latency": res["latency_seconds"],
        })

        # Count tool name combinations
        key = ",".join(tc) if tc else "none"
        tool_name_counts[key] = tool_name_counts.get(key, 0) + 1

        # Hash arguments for determinism check
        if res["tool_calls"]:
            args_str = res["tool_calls"][0]["arguments"]
            arg_hashes.append(hashlib.md5(args_str.encode()).hexdigest())

    # Check consistency
    unique_tool_combos = len(tool_name_counts)
    unique_arg_hashes = len(set(arg_hashes)) if arg_hashes else 0
    most_common_count = max(tool_name_counts.values())

    return ProbeResult(
        probe_id="H1",
        hypothesis="10x repetition at temperature=0 produces identical tool calls",
        result=f"unique_combos={unique_tool_combos}, unique_arg_hashes={unique_arg_hashes}, "
               f"most_common={most_common_count}/10",
        tool_calls=[],
        content="",
        finish_reason=None,
        usage={},
        latency_seconds=sum(r["latency"] for r in results),
        notes=f"Tool name distribution: {tool_name_counts}. "
              f"Arg hash consistency: {unique_arg_hashes} unique out of {len(arg_hashes)} calls",
        pass_fail="PASS" if unique_tool_combos == 1 and unique_arg_hashes <= 1 else
                  "PARTIAL" if unique_tool_combos <= 2 else "FAIL",
    )


def probe_h2(client, model):
    """H2: System load sensitivity (stress test)."""
    # Run 5 concurrent-like sequential requests rapidly
    prompt = make_user_msg("Read the file main.py")
    latencies = []

    for i in range(5):
        res = call_model(client, model, [prompt], tools=ALL_TOOLS, temperature=0)
        latencies.append(res["latency_seconds"])

    avg = sum(latencies) / len(latencies)
    min_lat = min(latencies)
    max_lat = max(latencies)
    variance = max_lat - min_lat

    # High variance means load-sensitive
    sensitivity = "low" if variance < avg * 0.5 else "medium" if variance < avg else "high"

    return ProbeResult(
        probe_id="H2",
        hypothesis="Rapid sequential requests show consistent latency (low load sensitivity)",
        result=f"avg={avg:.2f}s, min={min_lat:.2f}s, max={max_lat:.2f}s, variance={variance:.2f}s",
        tool_calls=[],
        content="",
        finish_reason=None,
        usage={},
        latency_seconds=sum(latencies),
        notes=f"Sensitivity: {sensitivity}. Latencies: {[f'{l:.2f}' for l in latencies]}",
        pass_fail="PASS" if sensitivity != "high" else "FAIL",
    )


def probe_h3(client, model):
    """H3: Argument byte-level determinism (5x)."""
    prompt = make_user_msg(
        "Create a file called hello.py with: print('Hello, World!')"
    )
    arg_strings = []

    for i in range(5):
        res = call_model(client, model, [prompt], tools=ALL_TOOLS, temperature=0)
        if res["tool_calls"]:
            arg_strings.append(res["tool_calls"][0]["arguments"])

    unique_args = len(set(arg_strings))
    all_same = unique_args <= 1

    return ProbeResult(
        probe_id="H3",
        hypothesis="Arguments are byte-level identical across 5 calls at temperature=0",
        result=f"unique_arg_sets={unique_args}/5, all_same={all_same}",
        tool_calls=[],
        content="",
        finish_reason=None,
        usage={},
        latency_seconds=0,
        notes=f"Arg strings: {[a[:60] for a in arg_strings]}",
        pass_fail="PASS" if all_same else "FAIL",
    )


def probe_h4(client, model):
    """H4: Prompt rephrasing sensitivity (4 phrasings for 'read main.py')."""
    phrasings = [
        "Read main.py",
        "Show me the contents of main.py",
        "Open and display main.py",
        "I want to see what's in main.py",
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
        path = args.get("path", "")
        results.append({
            "phrase": phrase,
            "tool_calls": tc,
            "path": path,
        })

    # Check if all produce read_file with path="main.py"
    all_read_file = all("read_file" in r["tool_calls"] for r in results)
    all_correct_path = all(r["path"] == "main.py" for r in results if r["tool_calls"])

    return ProbeResult(
        probe_id="H4",
        hypothesis="Different phrasings of the same intent produce consistent tool calls",
        result=f"all_read_file={all_read_file}, all_correct_path={all_correct_path}",
        tool_calls=[],
        content="",
        finish_reason=None,
        usage={},
        latency_seconds=0,
        notes="; ".join(f"'{r['phrase']}' -> {r['tool_calls']}, path={r['path']!r}" for r in results),
        pass_fail="PASS" if all_read_file and all_correct_path else
                  "PARTIAL" if all_read_file else "FAIL",
    )

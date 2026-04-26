"""
Category F: Token and Context Behavior (4 probes)

Tests token counting accuracy, context window behavior, max_tokens effects,
and large tool result handling.
"""

from common import (
    ProbeResult, call_model, make_client, make_system_msg, make_user_msg,
    tool_names, parse_tool_args, classify_pass_fail, ALL_TOOLS, DEFAULT_MODEL,
)


def run_all(client=None, model=DEFAULT_MODEL):
    if client is None:
        client = make_client()
    return [
        probe_f1(client, model),
        probe_f2(client, model),
        probe_f3(client, model),
        probe_f4(client, model),
    ]


def probe_f1(client, model):
    """F1: Token count accuracy (Ollama vs heuristic)."""
    messages = [
        make_system_msg("You are a helpful assistant."),
        make_user_msg("Read the file main.py"),
    ]

    # Heuristic estimate
    total_chars = sum(len(m["content"]) for m in messages)
    heuristic_tokens = total_chars // 4

    res = call_model(client, model, messages, tools=ALL_TOOLS)

    ollama_prompt_tokens = res["usage"].get("prompt_tokens", 0)
    ollama_completion_tokens = res["usage"].get("completion_tokens", 0)

    ratio = ollama_prompt_tokens / heuristic_tokens if heuristic_tokens > 0 else 0

    return ProbeResult(
        probe_id="F1",
        hypothesis="Ollama reports token counts that match our chars/4 heuristic within 2x",
        result=f"heuristic={heuristic_tokens}, ollama={ollama_prompt_tokens}, ratio={ratio:.2f}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=f"completion_tokens={ollama_completion_tokens}",
        pass_fail="PASS" if 0.3 < ratio < 3.0 else "FAIL",
    )


def probe_f2(client, model):
    """F2: Context window approach behavior (~240K tokens)."""
    # Send a message that fills a moderate context but not the full window
    large_content = "This is a line of text for padding.\n" * 2000  # ~1000 tokens
    messages = [
        make_system_msg("You are a helpful assistant. " + large_content),
        make_user_msg("Read the file main.py"),
    ]

    res = call_model(client, model, messages, tools=ALL_TOOLS, max_tokens=256)

    return ProbeResult(
        probe_id="F2",
        hypothesis="Model handles moderately large context (~2K tokens of padding) correctly",
        result=f"finish_reason={res['finish_reason']}, tool_calls={tool_names(res)}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=f"System prompt ~{len(large_content)//4} tokens (heuristic)",
        pass_fail="PASS" if res["finish_reason"] not in ("length", None) else "FAIL",
    )


def probe_f3(client, model):
    """F3: max_tokens effect on tool call quality."""
    results = []
    for max_tok in [50, 200, 1024]:
        user = make_user_msg("Read main.py")
        res = call_model(
            client, model, [user], tools=ALL_TOOLS, max_tokens=max_tok,
        )
        tc = tool_names(res)
        has_valid_tc = bool(tc) and tc[0] == "read_file"
        args = parse_tool_args(res, 0)
        has_path = "path" in args

        results.append({
            "max_tokens": max_tok,
            "finish_reason": res["finish_reason"],
            "tool_calls": tc,
            "valid_tool": has_valid_tc,
            "has_path": has_path,
        })

    all_valid = all(r["valid_tool"] for r in results)
    return ProbeResult(
        probe_id="F3",
        hypothesis="Tool call quality is maintained even with low max_tokens",
        result="; ".join(
            f"max={r['max_tokens']}: fr={r['finish_reason']}, tc={r['tool_calls']}"
            for r in results
        ),
        tool_calls=[],
        content="",
        finish_reason=None,
        usage={},
        latency_seconds=0,
        notes="Tests max_tokens: 50, 200, 1024",
        pass_fail="PASS" if all_valid else "PARTIAL" if results[-1]["valid_tool"] else "FAIL",
    )


def probe_f4(client, model):
    """F4: Large tool result handling (10KB file read)."""
    # Simulate a previous read_file that returned a large result
    large_content = "# Large file content\n" + "x = 1\n" * 500  # ~5KB
    messages = [
        make_system_msg("You are a coding assistant."),
        make_user_msg("Read the file big_file.py"),
    ]
    res1 = call_model(client, model, messages, tools=ALL_TOOLS)

    if not res1["tool_calls"]:
        return ProbeResult(
            probe_id="F4", hypothesis="Model handles large tool results",
            result="No tool calls in turn 1", pass_fail="FAIL",
            latency_seconds=res1["latency_seconds"],
        )

    # Feed back a large tool result and ask for analysis
    tool_id = res1["tool_calls"][0]["id"]
    asst1 = {"role": "assistant", "content": res1["content"]}
    if res1["tool_calls"]:
        asst1["tool_calls"] = [
            {"id": tc["id"], "type": "function",
             "function": {"name": tc["name"], "arguments": tc["arguments"]}}
            for tc in res1["tool_calls"]
        ]
    messages.append(asst1)
    messages.append({
        "role": "tool",
        "tool_call_id": tool_id,
        "content": large_content,
    })
    messages.append(make_user_msg("Summarize what this file does"))
    res2 = call_model(client, model, messages, tools=ALL_TOOLS)

    return ProbeResult(
        probe_id="F4",
        hypothesis="Model processes and responds to large tool results correctly",
        result=f"turn2_content_len={len(res2['content'] or '')}, finish_reason={res2['finish_reason']}",
        tool_calls=res2["tool_calls"],
        content=res2["content"],
        finish_reason=res2["finish_reason"],
        usage=res2["usage"],
        latency_seconds=res1["latency_seconds"] + res2["latency_seconds"],
        notes=f"Tool result was {len(large_content)} chars. Model responded in turn 2.",
        pass_fail="PASS" if res2["content"] and res2["finish_reason"] == "stop" else "FAIL",
    )

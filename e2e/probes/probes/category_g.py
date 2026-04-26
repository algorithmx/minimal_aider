"""
Category G: Streaming Deep Dive (4 probes)

Tests streaming behavior: chunk counts, tool call ID consistency,
content+tool_calls in same chunk, and timing patterns.
"""

import time

from common import (
    ProbeResult, call_model, make_client, make_system_msg, make_user_msg,
    tool_names, parse_tool_args, classify_pass_fail, ALL_TOOLS, DEFAULT_MODEL,
)


def run_all(client=None, model=DEFAULT_MODEL):
    if client is None:
        client = make_client()
    return [
        probe_g1(client, model),
        probe_g2(client, model),
        probe_g3(client, model),
        probe_g4(client, model),
    ]


def probe_g1(client, model):
    """G1: Chunk count for parallel vs single tool calls."""
    # Single tool call
    res_single = call_model(
        client, model,
        [make_user_msg("Read main.py")],
        tools=ALL_TOOLS, stream=True,
    )
    single_chunks = len(res_single["chunks"])

    # Parallel tool calls
    res_parallel = call_model(
        client, model,
        [make_user_msg("Read main.py, utils.py, and config.py all at once")],
        tools=ALL_TOOLS, stream=True,
    )
    parallel_chunks = len(res_parallel["chunks"])
    parallel_tools = len(res_parallel["tool_calls"])

    return ProbeResult(
        probe_id="G1",
        hypothesis="Parallel tool calls produce more chunks than single tool calls",
        result=f"single={single_chunks} chunks, parallel={parallel_chunks} chunks ({parallel_tools} tools)",
        tool_calls=res_parallel["tool_calls"],
        content="",
        finish_reason=res_parallel["finish_reason"],
        usage={},
        latency_seconds=res_single["latency_seconds"] + res_parallel["latency_seconds"],
        notes=f"Single: {single_chunks} chunks. Parallel ({parallel_tools} tools): {parallel_chunks} chunks.",
        pass_fail="PASS",  # informational
    )


def probe_g2(client, model):
    """G2: Tool call ID consistency across stream reconstruction."""
    res = call_model(
        client, model,
        [make_system_msg("Read both main.py and utils.py."),
         make_user_msg("Read main.py and utils.py")],
        tools=ALL_TOOLS, stream=True,
    )

    # Check that all tool calls have non-empty IDs
    ids_ok = all(tc["id"] for tc in res["tool_calls"])
    # Check that IDs are unique
    ids = [tc["id"] for tc in res["tool_calls"]]
    unique_ids = len(set(ids)) == len(ids)

    return ProbeResult(
        probe_id="G2",
        hypothesis="Stream-reconstructed tool calls have consistent, unique IDs",
        result=f"num_calls={len(res['tool_calls'])}, ids_ok={ids_ok}, unique={unique_ids}",
        tool_calls=res["tool_calls"],
        content="",
        finish_reason=res["finish_reason"],
        usage={},
        latency_seconds=res["latency_seconds"],
        notes=f"IDs: {ids}",
        pass_fail="PASS" if ids_ok and unique_ids else "FAIL",
    )


def probe_g3(client, model):
    """G3: Content + tool_calls in same chunk."""
    system = make_system_msg(
        "You are a coding assistant. Explain what you're doing while calling tools."
    )
    user = make_user_msg("Read main.py and explain what the file contains")
    res = call_model(client, model, [system, user], tools=ALL_TOOLS, stream=True)

    # Check chunks for content + tool calls co-occurring
    mixed_chunks = 0
    for chunk in res["chunks"]:
        has_content = bool(chunk.get("content"))
        has_tc = "tool_call_idx" in chunk
        if has_content and has_tc:
            mixed_chunks += 1

    has_final_content = bool(res["content"])
    has_final_tools = bool(res["tool_calls"])

    return ProbeResult(
        probe_id="G3",
        hypothesis="Content and tool_calls can arrive in the same stream chunk",
        result=f"mixed_chunks={mixed_chunks}, final_content={has_final_content}, final_tools={has_final_tools}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage={},
        latency_seconds=res["latency_seconds"],
        notes=f"Total chunks: {len(res['chunks'])}",
        pass_fail="PASS",  # informational
    )


def probe_g4(client, model):
    """G4: Chunk arrival timing pattern (burst vs trickle)."""
    res = call_model(
        client, model,
        [make_user_msg("Read main.py")],
        tools=ALL_TOOLS, stream=True,
    )

    num_chunks = len(res["chunks"])
    total_time = res["latency_seconds"]
    avg_inter_chunk = total_time / num_chunks if num_chunks > 1 else 0

    # Classify pattern
    if avg_inter_chunk < 0.05:
        pattern = "burst"
    elif avg_inter_chunk < 0.2:
        pattern = "mixed"
    else:
        pattern = "trickle"

    return ProbeResult(
        probe_id="G4",
        hypothesis="Stream chunks arrive in a burst pattern (most arrive together)",
        result=f"chunks={num_chunks}, total_time={total_time:.2f}s, avg_inter={avg_inter_chunk:.3f}s, pattern={pattern}",
        tool_calls=res["tool_calls"],
        content="",
        finish_reason=res["finish_reason"],
        usage={},
        latency_seconds=total_time,
        notes=f"Pattern: {pattern}. {num_chunks} chunks in {total_time:.2f}s",
        pass_fail="PASS",  # informational
    )

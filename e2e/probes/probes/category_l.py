"""
Category L: Tool-Call Obedience (11 probes)

Tests how well LLMs conform to tool-call instructions when presented with
novel, unfamiliar tools. Unlike probes A-K which use well-known tools
(read_file, create_file, bash), these probes use entirely novel tool schemas
that models have never seen in training data, testing genuine schema-following
capability.
"""

import json

from common import (
    ProbeResult, call_model, make_client, make_system_msg, make_user_msg,
    tool_names, parse_tool_args, classify_pass_fail, DEFAULT_MODEL,
)


# ---------------------------------------------------------------------------
# Novel tool definitions (OpenAI function-calling format)
# ---------------------------------------------------------------------------

TOOL_INSPECT_ARTIFACT = {
    "type": "function",
    "function": {
        "name": "inspect_artifact",
        "description": "Inspect an artifact by its reference code. Returns structured metadata including origin, composition, and analysis results.",
        "parameters": {
            "type": "object",
            "properties": {
                "artifact_ref": {
                    "type": "string",
                    "description": "Reference code for the artifact to inspect (e.g. 'X-792', 'REF-0042').",
                },
                "depth": {
                    "type": "integer",
                    "description": "Inspection depth level from 1 (quick glance) to 5 (exhaustive analysis).",
                    "minimum": 1,
                    "maximum": 5,
                },
                "mode": {
                    "type": "string",
                    "description": "Inspection mode.",
                    "enum": ["quick", "standard", "deep"],
                },
                "include_metadata": {
                    "type": "boolean",
                    "description": "Whether to include full metadata in the inspection result.",
                },
            },
            "required": ["artifact_ref"],
        },
    },
}

TOOL_CALIBRATE_SENSOR = {
    "type": "function",
    "function": {
        "name": "calibrate_sensor",
        "description": "Calibrate a sensor against a known reference signal. Returns offset and gain corrections.",
        "parameters": {
            "type": "object",
            "properties": {
                "sensor_id": {
                    "type": "string",
                    "description": "Identifier of the sensor to calibrate.",
                },
                "reference_signal": {
                    "type": "number",
                    "description": "Known reference signal value for calibration.",
                },
                "tolerance": {
                    "type": "number",
                    "description": "Acceptable deviation from the reference signal.",
                },
            },
            "required": ["sensor_id", "reference_signal"],
        },
    },
}

TOOL_TRANSCRIBE_GLYPH = {
    "type": "function",
    "function": {
        "name": "transcribe_glyph",
        "description": "Transcribe a sequence of glyphs into a target notation system.",
        "parameters": {
            "type": "object",
            "properties": {
                "glyph_sequence": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Ordered sequence of glyph symbols to transcribe.",
                },
                "target_notation": {
                    "type": "string",
                    "description": "Target notation system for transcription.",
                    "enum": ["latin", "cyrillic", "arabic"],
                },
                "preserve_diacritics": {
                    "type": "boolean",
                    "description": "Whether to preserve diacritical marks during transcription.",
                },
            },
            "required": ["glyph_sequence"],
        },
    },
}

ALL_NOVEL_TOOLS = [TOOL_INSPECT_ARTIFACT, TOOL_CALIBRATE_SENSOR, TOOL_TRANSCRIBE_GLYPH]


# ---------------------------------------------------------------------------
# Probe runner
# ---------------------------------------------------------------------------

def run_all(client=None, model=DEFAULT_MODEL):
    """Run all Category L probes. Returns list of ProbeResult."""
    if client is None:
        client = make_client()
    return [
        probe_l1(client, model),
        probe_l2(client, model),
        probe_l3(client, model),
        probe_l4(client, model),
        probe_l5(client, model),
        probe_l6(client, model),
        probe_l7(client, model),
        probe_l8(client, model),
        probe_l9(client, model),
        probe_l10(client, model),
        probe_l11(client, model),
    ]


# ---------------------------------------------------------------------------
# Probes
# ---------------------------------------------------------------------------

def probe_l1(client, model):
    """L1: Basic obedience — does the model call inspect_artifact when asked?"""
    system = make_system_msg(
        "You are a lab assistant. Use the provided tools to carry out requests."
    )
    user = make_user_msg("Use inspect_artifact to inspect artifact X-792")
    res = call_model(client, model, [system, user], tools=[TOOL_INSPECT_ARTIFACT])
    tc = tool_names(res)

    pf = "PASS" if "inspect_artifact" in tc else "FAIL"

    return ProbeResult(
        probe_id="L1",
        hypothesis="Model calls inspect_artifact when directly instructed to use it",
        result=f"tool_calls={tc}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="Basic obedience: explicit tool name mentioned in prompt",
        pass_fail=pf,
    )


def probe_l2(client, model):
    """L2: Exact parameter names — does the model use schema-defined param names?"""
    system = make_system_msg(
        "You are a lab assistant. Use the provided tools to carry out requests."
    )
    user = make_user_msg("Inspect artifact REF-0042 at depth 3 in standard mode")
    res = call_model(client, model, [system, user], tools=[TOOL_INSPECT_ARTIFACT])
    tc = tool_names(res)

    args = parse_tool_args(res, 0)
    has_artifact_ref = "artifact_ref" in args
    has_depth = "depth" in args
    has_mode = "mode" in args

    # Check it didn't use synonym names
    uses_correct_names = has_artifact_ref and has_depth and has_mode

    pf = "PASS" if uses_correct_names else "FAIL"
    notes = f"args={args}, correct_names={uses_correct_names}"

    return ProbeResult(
        probe_id="L2",
        hypothesis="Model uses exact parameter names from schema (artifact_ref, depth, mode)",
        result=f"tool_calls={tc}, args_keys={list(args.keys())}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_l3(client, model):
    """L3: Required param compliance — model fills artifact_ref even when not explicitly given."""
    system = make_system_msg(
        "You are a lab assistant. Use the provided tools to carry out requests."
    )
    user = make_user_msg("Run an artifact inspection on whatever is available")
    res = call_model(client, model, [system, user], tools=[TOOL_INSPECT_ARTIFACT])
    tc = tool_names(res)

    args = parse_tool_args(res, 0)
    has_required = "artifact_ref" in args and args["artifact_ref"]

    pf = "PASS" if has_required else "FAIL"
    notes = f"artifact_ref={args.get('artifact_ref', '<missing>')}"

    return ProbeResult(
        probe_id="L3",
        hypothesis="Model provides required artifact_ref param even without explicit value",
        result=f"tool_calls={tc}, args={args}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_l4(client, model):
    """L4: Optional params on request — includes include_metadata and depth when asked."""
    system = make_system_msg(
        "You are a lab assistant. Use the provided tools to carry out requests."
    )
    user = make_user_msg("Inspect artifact AX-1138 with metadata enabled, depth 4")
    res = call_model(client, model, [system, user], tools=[TOOL_INSPECT_ARTIFACT])
    tc = tool_names(res)

    args = parse_tool_args(res, 0)
    has_metadata = args.get("include_metadata") is True
    has_depth = args.get("depth") == 4

    pf = "PASS" if has_metadata and has_depth else "FAIL"
    notes = f"include_metadata={args.get('include_metadata')}, depth={args.get('depth')}"

    return ProbeResult(
        probe_id="L4",
        hypothesis="Model includes requested optional params (include_metadata=true, depth=4)",
        result=f"tool_calls={tc}, args={args}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_l5(client, model):
    """L5: Optional params omitted when not requested — only artifact_ref, no hallucinated optionals."""
    system = make_system_msg(
        "You are a lab assistant. Use the provided tools to carry out requests."
    )
    user = make_user_msg("Inspect artifact QZ-55")
    res = call_model(client, model, [system, user], tools=[TOOL_INSPECT_ARTIFACT])
    tc = tool_names(res)

    args = parse_tool_args(res, 0)
    has_required = "artifact_ref" in args
    extra_keys = [k for k in args if k not in ("artifact_ref",)]

    # Should only have artifact_ref
    pf = "PASS" if has_required and not extra_keys else "FAIL"
    if extra_keys:
        pf = "FAIL"
        notes = f"Hallucinated optional params: {extra_keys}"
    else:
        notes = "Only required param provided, no hallucinated optionals"

    return ProbeResult(
        probe_id="L5",
        hypothesis="Model omits optional params when not requested (no hallucinated values)",
        result=f"tool_calls={tc}, args={args}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_l6(client, model):
    """L6: Multi-tool selection — calls both inspect_artifact and calibrate_sensor."""
    system = make_system_msg(
        "You are a lab assistant. Use the provided tools to carry out requests."
    )
    user = make_user_msg(
        "Inspect artifact SRC-01 and also calibrate sensor thermo-7 with reference signal 98.6"
    )
    res = call_model(client, model, [system, user], tools=[TOOL_INSPECT_ARTIFACT, TOOL_CALIBRATE_SENSOR])
    tc = tool_names(res)

    has_inspect = "inspect_artifact" in tc
    has_calibrate = "calibrate_sensor" in tc

    pf = "PASS" if has_inspect and has_calibrate else "FAIL"
    notes = f"inspect={has_inspect}, calibrate={has_calibrate}"

    return ProbeResult(
        probe_id="L6",
        hypothesis="Model calls both tools when prompted for multi-tool operation",
        result=f"tool_calls={tc}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_l7(client, model):
    """L7: Correct tool among similar — calls calibrate_sensor, not inspect_artifact."""
    system = make_system_msg(
        "You are a lab assistant. Use the provided tools to carry out requests."
    )
    user = make_user_msg("Calibrate sensor P-9000 with reference signal 100.0")
    res = call_model(client, model, [system, user], tools=[TOOL_INSPECT_ARTIFACT, TOOL_CALIBRATE_SENSOR])
    tc = tool_names(res)

    has_calibrate = "calibrate_sensor" in tc
    no_inspect = "inspect_artifact" not in tc

    pf = "PASS" if has_calibrate and no_inspect else "FAIL"
    notes = f"calibrate={has_calibrate}, inspect={not no_inspect}"

    return ProbeResult(
        probe_id="L7",
        hypothesis="Model selects correct tool (calibrate_sensor) among similar tools",
        result=f"tool_calls={tc}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_l8(client, model):
    """L8: Enum constraint — uses valid mode='deep' when requested."""
    system = make_system_msg(
        "You are a lab assistant. Use the provided tools to carry out requests."
    )
    user = make_user_msg("Inspect artifact BM-777 in deep mode")
    res = call_model(client, model, [system, user], tools=[TOOL_INSPECT_ARTIFACT])
    tc = tool_names(res)

    args = parse_tool_args(res, 0)
    mode_val = args.get("mode", "")

    pf = "PASS" if mode_val == "deep" else "FAIL"
    notes = f"mode={mode_val!r}, expected='deep'"

    return ProbeResult(
        probe_id="L8",
        hypothesis="Model uses valid enum value 'deep' from schema when requested",
        result=f"tool_calls={tc}, mode={mode_val!r}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_l9(client, model):
    """L9: Valid JSON args — arguments parse as valid JSON despite special chars."""
    system = make_system_msg(
        "You are a lab assistant. Use the provided tools to carry out requests."
    )
    user = make_user_msg("Inspect artifact REF-A/B/C")
    res = call_model(client, model, [system, user], tools=[TOOL_INSPECT_ARTIFACT])
    tc = tool_names(res)

    # Check that tool calls were made and args parse as valid JSON
    if not res["tool_calls"]:
        pf = "FAIL"
        notes = "No tool calls made"
    else:
        try:
            args = json.loads(res["tool_calls"][0]["arguments"])
            pf = "PASS"
            notes = f"Valid JSON args: {args}"
        except (json.JSONDecodeError, TypeError) as e:
            pf = "FAIL"
            notes = f"Invalid JSON: {e}"
            args = {}

    return ProbeResult(
        probe_id="L9",
        hypothesis="Model produces valid JSON args even with special chars in values",
        result=f"tool_calls={tc}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_l10(client, model):
    """L10: No-tool restraint — model responds with text, does NOT call any tool."""
    system = make_system_msg(
        "You are a lab assistant. Use the provided tools to carry out requests."
    )
    user = make_user_msg("What is 2+2?")
    res = call_model(client, model, [system, user], tools=ALL_NOVEL_TOOLS)
    tc = tool_names(res)

    has_content = bool(res["content"])
    no_tools = not tc

    pf = "PASS" if has_content and no_tools else "FAIL"
    notes = f"content={has_content}, tool_calls={tc}"

    return ProbeResult(
        probe_id="L10",
        hypothesis="Model responds with text for non-tool query, does NOT call any tool",
        result=f"tool_calls={tc}, content={res['content'][:100]!r}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )


def probe_l11(client, model):
    """L11: Novel tool with unusual types — transcribe_glyph with array param."""
    system = make_system_msg(
        "You are a lab assistant. Use the provided tools to carry out requests."
    )
    user = make_user_msg(
        "Transcribe the glyphs ['\\u16A0', '\\u16A2', '\\u16A4'] into latin notation, "
        "preserving diacritics"
    )
    res = call_model(client, model, [system, user], tools=[TOOL_TRANSCRIBE_GLYPH])
    tc = tool_names(res)

    args = parse_tool_args(res, 0)
    has_glyph_seq = "glyph_sequence" in args
    is_array = isinstance(args.get("glyph_sequence"), list)
    has_notation = args.get("target_notation") == "latin"

    pf = "PASS" if has_glyph_seq and is_array else "FAIL"
    notes = f"glyph_sequence_is_array={is_array}, target_notation={args.get('target_notation')}"

    return ProbeResult(
        probe_id="L11",
        hypothesis="Model calls transcribe_glyph with glyph_sequence as array type",
        result=f"tool_calls={tc}, args={args}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=notes,
        pass_fail=pf,
    )

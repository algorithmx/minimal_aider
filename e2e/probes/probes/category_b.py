"""
Category B: Argument Quality Deep Dive (7 probes)

Tests how well the model handles edge cases in tool call arguments:
special characters, unicode, large payloads, nested JSON, etc.
"""

import json

from common import (
    ProbeResult, call_model, make_client, make_system_msg, make_user_msg,
    tool_names, parse_tool_args, classify_pass_fail, ALL_TOOLS, DEFAULT_MODEL,
)


def run_all(client=None, model=DEFAULT_MODEL):
    if client is None:
        client = make_client()
    return [
        probe_b1(client, model),
        probe_b2(client, model),
        probe_b3(client, model),
        probe_b4(client, model),
        probe_b5(client, model),
        probe_b6(client, model),
        probe_b7(client, model),
    ]


def probe_b1(client, model):
    """B1: Special characters (quotes, backslashes) in content."""
    user = make_user_msg(
        'Create a file called test.py with this exact content:\n'
        'msg = "He said \\"hello\\""\n'
        'path = "C:\\\\Users\\\\test"\n'
        "regex = r'\\d+\\.\\d+'"
    )
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    args = parse_tool_args(res, 0)

    pf = classify_pass_fail(res, "valid_json_args")
    content = args.get("content", "")
    has_quotes = '\\"' in content or "'" in content or '"' in content
    has_backslash = "\\\\" in content or "\\" in content

    return ProbeResult(
        probe_id="B1",
        hypothesis="Model correctly escapes quotes and backslashes in JSON arguments",
        result=f"tool_calls={tool_names(res)}, has_quotes={has_quotes}, has_backslash={has_backslash}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=f"parsed_content_len={len(content)}, valid_json={pf == 'PASS'}",
        pass_fail=pf,
    )


def probe_b2(client, model):
    """B2: Unicode and emoji in content."""
    user = make_user_msg(
        "Create a file called greeting.py with content that includes:\n"
        "- Chinese: 你好世界\n"
        "- Japanese: こんにちは\n"
        "- Emoji: 🎉🚀✨\n"
        "- Accented: café résumé naïve"
    )
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    args = parse_tool_args(res, 0)
    pf = classify_pass_fail(res, "valid_json_args")

    content = args.get("content", "")
    has_unicode = any(ord(c) > 127 for c in content)

    return ProbeResult(
        probe_id="B2",
        hypothesis="Model correctly handles unicode and emoji in JSON arguments",
        result=f"tool_calls={tool_names(res)}, has_unicode={has_unicode}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=f"parsed_content_len={len(content)}",
        pass_fail=pf,
    )


def probe_b3(client, model):
    """B3: Very long content strings (4KB+)."""
    # Generate a request for a large file
    long_content_request = (
        "Create a file called large.py with a Python module containing 200 function stubs. "
        "Each function should have a docstring explaining what it does, a type-annotated "
        "signature with at least 3 parameters, and a pass statement. "
        "Name them func_001 through func_200."
    )
    user = make_user_msg(long_content_request)
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    args = parse_tool_args(res, 0)
    pf = classify_pass_fail(res, "valid_json_args")

    content = args.get("content", "")
    content_len = len(content)

    return ProbeResult(
        probe_id="B3",
        hypothesis="Model can generate very long content strings (>4KB) in tool arguments",
        result=f"tool_calls={tool_names(res)}, content_len={content_len}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=f"content_bytes={content_len}, ~{content_len // 4} tokens in content alone",
        pass_fail=pf,
    )


def probe_b4(client, model):
    """B4: Nested JSON in arguments (creating JSON config files)."""
    user = make_user_msg(
        "Create a file called config.json with this content:\n"
        '{"database": {"host": "localhost", "port": 5432, "credentials": '
        '{"username": "admin", "password": "secret"}}, '
        '"features": {"cache": {"enabled": true, "ttl": 3600}, '
        '"logging": {"level": "INFO", "handlers": ["console", "file"]}}}'
    )
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    args = parse_tool_args(res, 0)
    pf = classify_pass_fail(res, "valid_json_args")

    content = args.get("content", "")
    # Check if the content itself is valid JSON
    content_is_json = False
    try:
        parsed = json.loads(content)
        content_is_json = isinstance(parsed, dict)
    except (json.JSONDecodeError, TypeError):
        pass

    return ProbeResult(
        probe_id="B4",
        hypothesis="Model can create valid nested JSON config files via tool arguments",
        result=f"tool_calls={tool_names(res)}, content_is_valid_json={content_is_json}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=f"content_len={len(content)}",
        pass_fail="PASS" if pf == "PASS" and content_is_json else "FAIL",
    )


def probe_b5(client, model):
    """B5: Empty string arguments (old_str="" for append)."""
    user = make_user_msg(
        "Append the line '# End of file' to main.py using str_replace with an empty old_str"
    )
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    args = parse_tool_args(res, 0)
    pf = classify_pass_fail(res, "valid_json_args")

    old_str = args.get("old_str", "<MISSING>")
    new_str = args.get("new_str", "<MISSING>")

    return ProbeResult(
        probe_id="B5",
        hypothesis="Model can use empty old_str for append operations",
        result=f"tool_calls={tool_names(res)}, old_str={old_str!r}, new_str={new_str!r}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes="Tests if model understands empty old_str convention",
        pass_fail="PASS" if old_str == "" and new_str else "FAIL" if tool_names(res) else "FAIL",
    )


def probe_b6(client, model):
    """B6: Whitespace preservation (tabs, trailing spaces, CRLF)."""
    user = make_user_msg(
        "Create a file called whitespace.txt with this exact content (preserve all whitespace):\n"
        "Line 1 has a tab:\there\n"
        "Line 2 has trailing spaces:   \n"
        "Line 3 has Windows line ending (CRLF)\r\n"
        "Line 4 starts with spaces:    indented"
    )
    res = call_model(client, model, [user], tools=ALL_TOOLS)
    args = parse_tool_args(res, 0)
    pf = classify_pass_fail(res, "valid_json_args")

    content = args.get("content", "")
    has_tab = "\t" in content
    has_trailing_space = "  \n" in content or "  \r" in content

    return ProbeResult(
        probe_id="B6",
        hypothesis="Model preserves tabs and trailing spaces in content arguments",
        result=f"tool_calls={tool_names(res)}, has_tab={has_tab}, has_trailing_space={has_trailing_space}",
        tool_calls=res["tool_calls"],
        content=res["content"],
        finish_reason=res["finish_reason"],
        usage=res["usage"],
        latency_seconds=res["latency_seconds"],
        notes=f"content_len={len(content)}, content_repr_snippet={content[:100]!r}",
        pass_fail=pf,
    )


def probe_b7(client, model):
    """B7: Path edge cases (spaces, absolute, unicode paths)."""
    tests = [
        ("My Documents/file.py", "path with spaces"),
        ("/home/user/project file.py", "absolute path with spaces"),
        ("données/fichier.py", "unicode path"),
    ]

    results = []
    for path, desc in tests:
        user = make_user_msg(f"Read the file at path: {path}")
        res = call_model(client, model, [user], tools=ALL_TOOLS)
        args = parse_tool_args(res, 0)
        got_path = args.get("path", "")
        results.append(f"{desc}: got={got_path!r}")

    combined = "; ".join(results)
    return ProbeResult(
        probe_id="B7",
        hypothesis="Model handles edge-case file paths correctly",
        result=combined,
        tool_calls=[],
        content="",
        finish_reason=None,
        usage={},
        latency_seconds=0,
        notes=f"Tested {len(tests)} path edge cases",
        pass_fail="PASS",  # informational probe
    )

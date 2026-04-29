"""Shared test helpers for minimal_aider tests."""

import json


def _make_coder(tmp_path, fnames=None, read_only_fnames=None, dry_run=False, provider="anthropic"):
    """Create a Coder instance with mocked model."""
    from aider.di import create_coder
    from aider.io import InputOutput

    if provider == "openai":
        from aider.llm.openai_exceptions import OpenAIExceptions
        _get_exceptions = lambda self: OpenAIExceptions()
    else:
        from aider.llm.exceptions import AnthropicExceptions
        _get_exceptions = lambda self: AnthropicExceptions()

    mock_model = type("MockModel", (), {
        "name": "test-model",
        "streaming": False,
        "info": {"max_input_tokens": 100000},
        "use_system_prompt": True,
        "system_prompt_prefix": None,
        "token_count": lambda self, x: 100,
        "cache_control": False,
        "edit_format": "whole",
        "_get_exceptions": _get_exceptions,
    })()
    io = InputOutput(yes_always=True)
    coder = create_coder(main_model=mock_model, io=io, fnames=fnames or [], root=str(tmp_path), dry_run=dry_run)
    if read_only_fnames:
        for f in read_only_fnames:
            abs_f = str(tmp_path / f)
            coder.file_manager.abs_read_only_fnames.add(abs_f)
    return coder


def _make_tool_call(name, args_dict, call_id="call_1"):
    """Create a mock tool call object mimicking an OpenAI SDK tool call."""
    return type("ToolCall", (), {
        "id": call_id,
        "type": "function",
        "function": type("Function", (), {
            "name": name,
            "arguments": json.dumps(args_dict),
        })(),
    })()


def _make_openai_completion(tool_calls, content=None, usage=None, finish_reason="tool_calls"):
    """Create a realistic OpenAI SDK-like completion object."""
    msg = type("Message", (), {
        "content": content,
        "tool_calls": tool_calls,
    })()
    choice = type("Choice", (), {
        "message": msg,
        "finish_reason": finish_reason,
    })()
    comp = type("Completion", (), {
        "choices": [choice],
        "usage": usage,
    })()
    return comp


def _make_tool_call_response(tool_calls):
    """Create an AdapterCompletion by routing through adapt_openai_response().

    Exercises the real adapter layer so that tool-processor tests catch
    adapter bugs (dropped fields, mangled finish_reason, etc.).
    """
    from aider.llm.openai_adapters import adapt_openai_response
    completion = _make_openai_completion(tool_calls)
    return adapt_openai_response(completion)


def _apply_tool_calls(coder, tool_calls):
    """Test helper: execute tool calls via the pipeline and return (edited, tool_results).

    Routes through process_tool_calls() — the single production path.
    """
    if not tool_calls:
        return set(), []

    resp = _make_tool_call_response(tool_calls)
    before = len(coder._state.cur_messages)
    coder.runtime.process_tool_calls(resp)
    new_msgs = coder._state.cur_messages[before:]

    # Extract tool_result messages
    tool_results = [m for m in new_msgs if m.get("role") == "user"]

    # Edited files are tracked in aider_edited_files by _post_process
    edited = set(coder._state.aider_edited_files)

    return edited, tool_results

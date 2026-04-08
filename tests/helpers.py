"""Shared test helpers for minimal_aider tests."""

import json


def _make_coder(tmp_path, fnames=None, read_only_fnames=None, dry_run=False):
    """Create a Coder instance with mocked model."""
    from aider.di import create_coder
    from aider.io import InputOutput

    mock_model = type("MockModel", (), {
        "name": "test-model",
        "streaming": False,
        "info": {"max_input_tokens": 100000},
        "use_system_prompt": True,
        "system_prompt_prefix": None,
        "token_count": lambda self, x: 100,
        "cache_control": False,
        "edit_format": "whole",
    })()
    io = InputOutput()
    coder = create_coder(main_model=mock_model, io=io, fnames=fnames or [], root=str(tmp_path), dry_run=dry_run)
    if read_only_fnames:
        for f in read_only_fnames:
            abs_f = str(tmp_path / f)
            coder.abs_read_only_fnames.add(abs_f)
    return coder


def _make_tool_call(name, args_dict, call_id="call_1"):
    """Create a mock tool call object."""
    return type("ToolCall", (), {
        "id": call_id,
        "function": type("Function", (), {
            "name": name,
            "arguments": json.dumps(args_dict),
        })(),
    })()


def _make_tool_call_response(tool_calls):
    """Create a fake LLM response wrapping tool calls."""
    msg = type("Message", (), {
        "tool_calls": tool_calls,
        "content": None,
        "to_dict": lambda self=None: {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in tool_calls
            ],
        },
    })()
    return type("Response", (), {
        "choices": [type("Choice", (), {"message": msg})()]
    })()


def _apply_tool_calls(coder, tool_calls):
    """Test helper: execute tool calls via the pipeline and return (edited, tool_results).

    Routes through process_tool_calls() — the single production path.
    """
    if not tool_calls:
        return set(), []

    resp = _make_tool_call_response(tool_calls)
    before = len(coder.cur_messages)
    coder.process_tool_calls(resp)
    new_msgs = coder.cur_messages[before:]

    # Extract tool_result messages
    tool_results = [m for m in new_msgs if m.get("role") == "user"]

    # Edited files are tracked in aider_edited_files by _post_process
    edited = set(coder.aider_edited_files)

    return edited, tool_results

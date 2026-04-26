# Test Suite Audit Report

**Date:** 2026-04-26
**Scope:** `tests/test_*.py` — 22 files, 377 passing tests, 6 skipped
**Verdict:** The test count is inflated by structural duplication and low-value tests. Critical production code paths have zero coverage. Several tests pass by construction rather than by verifying real behavior.

---

## 1. Inventory

| File | Tests | Module Tested | Verdict |
|------|------:|---------------|---------|
| `test_anthropic_adapter.py` | 10 | `aider.llm` (adapters, client, Model) | 3 cheating |
| `test_backup.py` | 11 | `aider.backup` | **Duplicate** of comprehensive |
| `test_coder_new_file.py` | 5 | `aider.coder` (new file via tools) | OK |
| `test_comprehensive_backup.py` | 30 | `aider.backup` | Supersedes test_backup.py |
| `test_comprehensive_editblock.py` | 29 | `aider.editblock` | Supersedes test_editblock.py |
| `test_comprehensive_io.py` | 37 | `aider.io` | OK |
| `test_comprehensive_linter.py` | 35 | `aider.linter` | Supersedes test_linter.py |
| `test_comprehensive_tools.py` | 17 | `aider.tools` | Supersedes test_tools.py |
| `test_comprehensive_utils.py` | 33 | `aider.utils` | OK |
| `test_editblock.py` | 15 | `aider.editblock` | **Duplicate** of comprehensive |
| `test_exceptions.py` | 28 | `aider.exceptions` | OK |
| `test_guardian_agentic_loop.py` | 6 | `aider.coder` (agentic loop) | 1 fragile |
| `test_guardian_file_manager.py` | 26 | `aider.coder` (file mgmt) | 2 cheating, 2 weak |
| `test_guardian_message_builder.py` | 12 | `aider.coder` (msg building) | 1 cheating |
| `test_guardian_stream_handler.py` | 8 | `aider.coder` (stream handling) | 1 fragile, no Ollama path |
| `test_guardian_tool_processor.py` | 14 | `aider.coder` (tool processing) | 1 weak, adapter bypass |
| `test_integration.py` | 6 | end-to-end (live API) | OK (skipped without key) |
| `test_linter.py` | 14 | `aider.linter` | **Duplicate** of comprehensive |
| `test_openai_adapter.py` | 19 | `aider.llm` (OpenAI transport) | 3 already killed |
| `test_tools.py` | 11 | `aider.tools` | **Duplicate** of comprehensive |

**Tests already removed during this audit:** 3 (`test_exceptions_tuple_is_tuple`, `test_rate_limit_is_retryable`, `test_auth_not_retryable` in `test_openai_adapter.py`).

---

## 2. Structural Problems

### 2.1 Duplicate Test Suites (70 redundant tests)

Four module pairs test the same code with overlapping test cases:

| Basic file | Comprehensive file | Overlap |
|---|---|---|
| `test_backup.py` (11) | `test_comprehensive_backup.py` (30) | backup single file, nonexistent file, undo, multiple files, can_undo |
| `test_linter.py` (14) | `test_comprehensive_linter.py` (35) | valid Python, invalid Python, valid JSON, invalid JSON, nonexistent file, unknown extension |
| `test_editblock.py` (15) | `test_comprehensive_editblock.py` (29) | simple replace, no match, ellipsis, perfect replace |
| `test_tools.py` (11) | `test_comprehensive_tools.py` (17) | required fields, schema validation, str_replace structure, create_file structure |

The "basic" files are strict subsets. They should be deleted. Keeping both inflates the count by approximately 51 tests that provide no additional coverage.

### 2.2 `_make_coder` Defined in 5 Places

The `MockModel` + `create_coder` helper is copy-pasted into:

1. `tests/helpers.py` — canonical, used by `test_coder_new_file`, `test_tools`, `test_comprehensive_tools`
2. `tests/test_guardian_file_manager.py` — no `_get_exceptions`
3. `tests/test_guardian_message_builder.py` — no `_get_exceptions`
4. `tests/test_guardian_agentic_loop.py` — has `_get_exceptions`
5. `tests/test_guardian_stream_handler.py` — has `_get_exceptions`

The five copies diverge silently. The stream handler and agentic loop versions include `_get_exceptions: lambda self: AnthropicExceptions()` because `send()` calls it; the others omit it. Any change to `Coder.__init__` or the mock interface requires updating all 5 copies. Single source of truth: `helpers.py`.

### 2.3 `_make_tool_call_response` Bypasses the Adapter Layer

The mock at `helpers.py:41-64` constructs fake response objects with `.choices[].message.tool_calls` attributes directly. In production, responses from OpenAI/Ollama flow through `adapt_openai_response()` or `adapt_response()` before reaching `process_tool_calls()`. The test mock skips this conversion entirely.

Consequence: if an adapter introduces a bug (e.g., mangling tool call arguments, dropping the `index` field, mis-mapping `finish_reason`), every tool processor test still passes because the mock provides data that already matches the internal format. The tests verify that the processor handles well-formed data, not that the data arrives well-formed.

---

## 3. Cheating Tests

These tests assert something that is true by construction — they would pass even if the production code were completely broken.

### 3.1 `test_guardian_file_manager.py:test_read_only_fnames_missing_warns` (line 155-163)

```python
def test_read_only_fnames_missing_warns(self, tmp_path, capsys):
    coder = _make_coder(tmp_path)
    # Manually trigger the init logic for missing read-only
    coder.io.tool_warning(
        f"Error: Read-only file {'missing.py'} does not exist. Skipping."
    )
    captured = capsys.readouterr()
    assert "missing.py" in captured.err or "missing.py" in captured.out
```

The test calls `tool_warning()` **itself** with the expected message, then asserts the message appears in output. This is `assert print("X") produces "X"`. The Coder's actual missing-file warning path is never exercised. A correct test would add a non-existent file to `read_only_fnames` via `_make_coder` and verify that the Coder's initialization emits the warning.

### 3.2 `test_anthropic_adapter.py:test_exception_mapping` (line 119-129)

```python
def test_exception_mapping(self):
    ae = AnthropicExceptions()
    exc_tuple = ae.exceptions_tuple()
    assert len(exc_tuple) > 0
    for exc_cls in exc_tuple:
        assert issubclass(exc_cls, BaseException)
```

Checks that `exceptions_tuple()` is non-empty and contains `BaseException` subclasses. Any non-empty tuple of exception classes passes — even `(ValueError,)`. Does not verify which specific Anthropic exceptions are included. If the `AnthropicExceptions` class stopped caching `RateLimitError`, this test would not notice.

### 3.3 `test_anthropic_adapter.py:test_model_creation` (line 133-150)

```python
model = Model("claude-sonnet-4-20250514", llm_client=llm_client, ...)
assert model.name == "claude-sonnet-4-20250514"
assert model.edit_format == "diff"
```

Reads back two constructor arguments. The first assertion is literally `"x" == "x"`. The second tests that `ModelInfoManager` returns `"diff"` for the claude model name — that's testing the model info database, not `Model.__init__`. Zero behavior of the `Model` class itself is verified.

### 3.4 `test_guardian_message_builder.py:test_format_messages_delegates` (line 124-136)

```python
chunks = coder.format_messages()
assert isinstance(chunks, ChatChunks)
assert len(chunks.system) >= 1
```

The `isinstance` check is trivially true because `format_messages` returns a `ChatChunks` object. The `len >= 1` check is already fully covered by `test_format_chat_chunks_system_prompt` in the same file, which asserts `"expert software engineer" in msg["content"]`. This test adds nothing.

---

## 4. Weak Tests

These tests exercise real code but with assertions so permissive that significant regressions would go undetected.

### 4.1 `test_guardian_file_manager.py:test_get_addable_relative_files` (line 298-301)

```python
assert coder.get_addable_relative_files() == []
```

Only verifies the "no git repo" case returns empty. If `get_addable_relative_files()` were broken to always return `[]` (even when git-tracked files exist), this test still passes. No test exists for the non-empty case.

### 4.2 `test_guardian_file_manager.py:test_get_all_relative_files` (line 303-311)

```python
assert coder.get_all_relative_files() == coder.get_inchat_relative_files()
```

Tests that one method delegates to another. If both methods are broken identically (e.g., both return the wrong file list), this test passes. The correct test would verify against an expected file list, not against another method's output.

### 4.3 `test_guardian_tool_processor.py:test_get_tool_list_with_mcp` (line 238-259)

The assertion at line 254-259:
```python
mcp_names = [
    t.get("function", {}).get("name")
    for t in result
    if "function" in t and "name" not in t
]
assert "custom_tool" in mcp_names
```

The comprehension filters for tools where `"function" in t and "name" not in t`. The mock MCP tool is `{"function": {"name": "custom_tool"}}` — it has `"function"` but no top-level `"name"`. The assertion passes because of how the mock is structured, not because of how `get_tool_list()` merges MCP tools. If the production code changed to normalize MCP tools (adding a top-level `"name"`), this test would silently break the other way (never finding the tool).

### 4.4 `test_guardian_stream_handler.py:test_send_streaming` (line 184-213)

The mock chunk has no `finish_reason`:
```python
chunk = AdapterStreamChunk(
    choices=[AdapterStreamChoice(delta=AdapterDelta(content="streamed"))]
)
```

When `show_send_output_stream` encounters a stream with no `finish_reason`, it calls `io.llm_stream_incomplete()` and returns a token count. The test doesn't assert whether this warning was or wasn't issued. It passes whether the stream completes cleanly or hits the incomplete-stream branch. The test doesn't know which code path it's testing.

### 4.5 `test_guardian_agentic_loop.py:test_send_message_tool_call_limit` (line 112-131)

Sets `num_tool_calls = max_tool_calls = 3`, runs `send_message`, then asserts:
```python
assert coder.num_tool_calls == 0  # reset after warning
```

The comment says "reset after warning," but the test initialized `num_tool_calls` to 3 and now asserts it's 0. Is the code supposed to reset the counter? Is it testing the warning or the reset? The intent is unclear, and the assertion doesn't distinguish between "the loop broke because of the limit" and "the counter happened to be zero for some other reason."

---

## 5. Fragile Tests

These tests will break or silently change behavior depending on the execution environment.

### 5.1 Environment Variable Leak

These tests create clients without isolating the environment:

| Test | Env vars that affect it |
|------|----------------------|
| `test_anthropic_adapter.py:test_model_creation` | `ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL` |
| `test_anthropic_adapter.py:test_token_count_heuristic` | same |
| `test_openai_adapter.py:test_creation_defaults` | `OLLAMA_BASE_URL`, `OPENAI_BASE_URL`, `OLLAMA_API_KEY` |

If `OLLAMA_BASE_URL=http://something` is set in the test environment, `test_creation_defaults` fails with `assert client.base_url == "http://localhost:11434/v1"`. None of these tests use `@patch.dict(os.environ, {}, clear=True)` or `monkeypatch.delenv`.

### 5.2 `test_guardian_agentic_loop.py:test_send_message_wants_to_continue` (line 178-215)

The test relies on the exact string `"let me read the next file"` triggering the "wants to continue" detection. This detection is based on substring matching in the production code. If the list of trigger phrases changes, this test breaks. More importantly, the test doesn't verify which trigger phrase matched — it just checks that 3 iterations occurred.

---

## 6. Coverage Holes

### 6.1 `Model.send_completion_openai` — Zero Test Coverage

The entire OpenAI/Ollama send path has no unit test. This method (~80 lines in `models.py`) does:
- Provider detection and client selection
- OpenAI-format kwargs construction
- Tool conversion from Anthropic to OpenAI format
- Streaming vs non-streaming dispatch
- Response adapter call (`adapt_openai_response` / `adapt_openai_stream`)
- Error handling and retry delegation

None of this is tested. A bug in tool conversion, kwargs construction, or adapter dispatch would reach production undetected.

### 6.2 `Model._get_exceptions()` — Zero Test Coverage for Ollama Path

The provider-aware dispatch between `AnthropicExceptions` and `OpenAIExceptions` has no test. The fix to `stream_handler.py` (replacing hardcoded `AnthropicExceptions()` with `model._get_exceptions()`) is completely untested for the Ollama path. All stream handler and agentic loop tests use `AnthropicExceptions` in their mock model.

Needed: at minimum one test per handler that constructs a mock model with `_get_exceptions: lambda self: OpenAIExceptions()`, then verifies that `openai.RateLimitError` is caught and handled correctly.

### 6.3 `adapt_openai_response` — Edge Cases Untested

No test for:
- `completion.choices` is an empty list
- `choice.message` is `None`
- `choice.message.tool_calls` is an empty list
- `usage` is `None`
- `finish_reason` is `"length"` (truncated output)

### 6.4 No Integration Test for Ollama Path

`test_integration.py` only tests the Anthropic API path. No integration test exercises the Ollama transport end-to-end (even with a skip guard for when Ollama isn't running).

---

## 7. Style and Maintenance Issues

### 7.1 Inconsistent Import Patterns

- Some files import from `aider.llm_client` (the backward-compat shim): `test_anthropic_adapter.py`, `test_guardian_stream_handler.py`, `test_guardian_agentic_loop.py`
- Some import from `aider.llm` (the package): `test_openai_adapter.py`
- Some import from submodules directly: `test_guardian_tool_processor.py` imports from `aider.tools`

No consistent convention.

### 7.2 Mock Pattern Inconsistency

- `test_openai_adapter.py` uses `@dataclass` mock objects
- `test_anthropic_adapter.py` uses inline `class MockBlock:` definitions
- `test_guardian_*.py` uses `type("Name", (), {...})()` anonymous classes
- `helpers.py` uses `type("Name", (), {...})()` for tool calls

Four different mocking strategies for the same kinds of objects.

### 7.3 `return; yield` Generator Pattern

Three tests in `test_guardian_agentic_loop.py` use this pattern:
```python
def mock_send(messages):
    coder.multi_response_content = "mock response"
    return
    yield  # make it a generator
```

This is a hack to make a function into a generator without yielding anything. The dead `yield` after `return` is intentional but confusing. A clearer pattern would be `yield from []` or using `pytest.MonkeyPatch` differently.

---

## 8. Recommendations

### Immediate (cheating/weak tests)

1. **Delete** `test_backup.py`, `test_linter.py`, `test_editblock.py`, `test_tools.py` — their comprehensive counterparts supersede them.
2. **Delete** `test_read_only_fnames_missing_warns` — self-fulfilling.
3. **Delete** `test_exception_mapping` in `test_anthropic_adapter.py` — same weakness as the 3 already killed.
4. **Delete** `test_model_creation` in `test_anthropic_adapter.py` — reads back constructor arg.
5. **Delete** `test_format_messages_delegates` in `test_guardian_message_builder.py` — duplicate of adjacent test.

### Short-term (structural)

6. **Consolidate** `_make_coder` into `helpers.py` only. Delete the 4 inline copies. Update all guardian test imports.
7. **Add** `_get_exceptions` to the canonical `helpers.py` mock, parameterized by provider.
8. **Wrap** `_make_tool_call_response` to go through `adapt_openai_response` so tool processor tests exercise the real adapter path.

### Medium-term (coverage)

9. **Write** tests for `Model.send_completion_openai` — tool conversion, kwargs, streaming, error handling.
10. **Write** tests for `Model._get_exceptions()` — verify Anthropic vs OpenAI dispatch.
11. **Write** stream handler tests with `OpenAIExceptions` mock — verify Ollama error path.
12. **Add** env isolation (`@patch.dict(os.environ, {}, clear=True)`) to all client construction tests.
13. **Add** edge case tests for `adapt_openai_response`: empty choices, None usage, finish_reason="length".

### Net Effect

| Action | Tests removed | Tests added (est.) | Net change |
|--------|-------------:|-------------------:|-----------:|
| Delete basic duplicates | -51 | 0 | -51 |
| Delete cheating tests | -5 | 0 | -5 |
| Consolidate _make_coder | 0 | 0 | 0 |
| Add missing coverage | 0 | ~25 | +25 |
| **Total** | **-56** | **+25** | **-31** |

Current: 377 tests, ~70 inflated.
Target: ~320 tests, all meaningful.

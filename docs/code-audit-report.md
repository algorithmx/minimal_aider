# Code Audit Report

**Scope:** All Python files in `./aider` and `./tests`
**Date:** 2026-04-27
**Commit:** Current `main` branch

---

## Executive Summary

This report catalogs issues found through systematic inspection of the codebase. Issues are organized by severity and category.

**24 issues were resolved across four remediation rounds** (see appendix). The remaining findings are below.

**Totals:** 0 HIGH, 2 MEDIUM, 28 LOW

---

## MEDIUM Severity

### Security

#### ~~M1. `confirm_ask()` auto-accepts all prompts~~ (Fixed — Round 4)

~~Returns `True` unconditionally.~~ Now checks `self.yes_always` and prompts for real `(y/n)` input when not set.

### Logic

#### ~~M2. Case-insensitive regex on shell commands~~ (Fixed — Round 4)

~~`re.IGNORECASE` applied uniformly to all `DANGEROUS_PATTERNS`.~~ Now uses per-pattern flags: 10 command patterns are case-sensitive (`flags=0`), 2 symbolic patterns retain `re.IGNORECASE`.

### Error Handling

#### ~~M3. `except AttributeError: return None`~~ (Fixed — Round 4)

Entire `simple_send_with_retries()` method deleted — it had zero production callers and was dead code.

### Dead Code

#### ~~M4. Persistent backup methods never called~~ (Fixed — Round 4)

`save_persistent_backup`, `list_persistent_backups`, `restore_persistent_backup` and their test class `TestPersistentBackup` deleted (~174 lines removed).

### Type Safety / Contracts

#### ~~M5. `FileNotFoundError` shadows Python builtin~~ (Fixed — Round 4)

Renamed to `FileNotFoundAiderError` across 4 files (exceptions, workspace_service, tests). Catch sites already resolve to the built-in.

#### M6. `Dict[str, Any]` return types on tool schemas, command results, and interface methods

No TypedDict or dataclass usage for these contracts. Makes static analysis and testing harder.

#### M7. Missing type hints on most FileManager, BackupManager, EditApplier, and EditBlock methods

Newer modules (ToolRuntime, AgentRuntime, WorkspaceService) have better coverage, but the older modules lack type annotations on method signatures and return types.

---

## LOW Severity

### Architecture / Design

#### L1. `Model` God Class — `aider/llm/models.py:192`

Inherits from `ModelSettings` dataclass and adds API calls, retry logic, token counting, image processing, provider detection, and model configuration (~530 lines, 20+ methods).

#### L2. Coder Middle Man anti-pattern — `aider/coder.py:386-472`

14+ property delegations and 11 method pass-throughs to FileManager, MessageBuilder, and StreamHandler. Exists for backward compatibility during ongoing refactoring.

#### L3. Manual dependency wiring — `aider/di.py:15-65`

`create_coder()` manually instantiates every dependency in order. No DI container or automated wiring. The `**kwargs` passthrough can silently pass invalid args.

#### L4. Module-level side effects — `aider/editblock.py:13-16`

```python
_prompts = Prompts.get()
DEFAULT_FENCE = _prompts.editblock.default_fence
```

`Prompts.get()` is called at import time, triggering file I/O regardless of whether the editblock module is actually used.

#### L5. Global mutable `_DEBUG_API_CACHE` — `aider/utils.py:10-23`

Caches debug flag at module level. The cache persists across tests and cannot be reset without reaching into module internals.

#### L6. Heuristic phrase matching — `aider/agentic_loop.py:166-184`

A hardcoded list of ~30 English phrases determines whether the LLM "wants to continue." Substring checks like `"i'll "` are fragile — the LLM could say "I'll wait for your response" and trigger incorrect behavior.

#### ~~L7. Retired `AgenticLoop` class~~ (Resolved)

~~`aider/agentic_loop.py` — file deleted, AgentRuntime is now the single authoritative core.~~

### Duplication

#### L8. Duplicated temperature handling — `aider/llm/models.py:531-537,615-621`

Seven identical lines of temperature logic copy-pasted into `_send_completion_anthropic()` and `send_completion_openai()`.

#### L9. Duplicated exception handler — `aider/llm/exceptions.py`, `aider/llm/openai_exceptions.py`

`AnthropicExceptions` and `OpenAIExceptions` share identical class structure: `_cache = None` singleton, `__init__`, `exceptions` property, `exceptions_tuple()`, and `get_ex_info()` with context-window special-case logic. Only differ in the SDK module and exception name values.

#### L10. Duplicated `chars // 4` token heuristic — `aider/llm/models.py:396-409`, `aider/llm/openai_client.py:56-69`

Same `len(content) // 4` heuristic with identical iteration logic in `Model.token_count()` and `OllamaClient.count_tokens()`.

#### L11. Copy-pasted MCP parse functions — `aider/mcp.py:84-147`

`_parse_mcp_servers_from_json_string()` and `_parse_mcp_servers_from_file()` share ~90% identical logic. Only differ in data source and error message keys.

### Inconsistencies

#### L12. `logging` vs `io` layer — `aider/mcp.py`

`mcp.py` uses Python's `logging` module while the rest of the codebase uses `self.io.tool_warning()` / `self.io.tool_error()`.

#### L13. Three Prompts access patterns

- Module-level: `editblock.py:14`
- Constructor-level: `message_builder.py:50`
- Method-level ad-hoc: `slash_command_handler.py` (10 `Prompts.get()` calls)

#### ~~L14. Bare `print()` for errors~~ (Fixed — Round 4)

~~`simple_send_with_retries()` used bare `print()`.~~ Method deleted as dead code (M3).

### Miscellaneous Low

#### L15. `"claude-3-5-sonnet-20241022"` hardcoded — `aider/file_manager.py:123`

Hardcoded model name for PDF support check.

#### L16. `DEFAULT_MODEL_NAME` hardcoded — `aider/llm/models.py:42`

#### L17. `max_chat_history_tokens` float bug — `aider/llm/models.py:270`

Computed with `/` instead of `//`, producing a float in integer context.

#### L18. JSON comment-stripping regex bug — `aider/linter.py:117-125`

Regex `(?<!:)//.*$` corrupts `//` inside JSON string values (e.g., `"http://example.com"` becomes `"http:`).

#### L19. `raise kbi` masking traceback — `aider/stream_handler.py:87,93`

`raise kbi` instead of bare `raise` can interfere with traceback preservation.

#### L20. `EOFError` used for control flow — `aider/slash_command_handler.py:54`

#### L21. Wasteful `set(self.abs_fnames)` copy — `aider/file_manager.py:162-164`

`get_all_abs_files()` creates a copy of a set that is already a set.

---

## Remediation Round 1 — Completed (2026-04-27)

| # | Issue | File(s) | Change |
|---|-------|---------|--------|
| 1 | Inverted `--ssh-no-control-master` flag | `aider/args.py:217` | `action="store_true"` → `action="store_false"` |
| 2 | MCP env leakage (full `os.environ` to subprocess) | `aider/mcp.py:40-54` | Minimal `PATH`/`HOME` whitelist replaces full `os.environ` |
| 3 | Duplicate `register_models()` | `aider/llm/utils.py:34-56` | Deleted dead copy and unused imports |
| 4 | No-op reasoning functions | `aider/llm/reasoning.py`, `__init__.py`, `llm_client.py` | Implemented `remove_reasoning_content` (regex strip); deleted `format_reasoning_content` and `replace_reasoning_tags` |
| 5 | Path containment missing in fallback | `aider/file_manager.py:49-53` | Added `relative_to()` containment check, raises `FileAccessError` |
| 6 | Lint results silently discarded | `aider/edit_applier.py:16-27` | Captures `(bool, errors)` tuple, surfaces via `self.io.tool_warning()` |
| 7 | `write_text()` missing error handling | `aider/io.py:358-361` | Added try/except wrapping with `raise_from_os_error()` and `FileWriteError` |
| 8 | Interface protocol contracts wrong | `aider/interfaces.py` | Updated `IBackupManager` and `ILinter` to match implementations |

## Remediation Round 2 — Completed (2026-04-27)

| # | Issue | File(s) | Change |
|---|-------|---------|--------|
| 9 | Incomplete shell metacharacter detection | `aider/bash_executor.py:27` | Added `(){}~\n!` to `shell_metacharacters` set |
| 10 | `asyncio.run()` creating fresh event loops per MCP call | `aider/tool_runtime.py:207,275,589` | Single persistent event loop via `asyncio.new_event_loop()` + `run_until_complete()`

## Remediation Round 3 — Completed (2026-04-27)

| # | Issue | File(s) | Change |
|---|-------|---------|--------|
| 11 | `print()` bypassing IO abstraction | `aider/stream_handler.py:214` | Removed bare `print()`; output already handled by `send()` finally block via `io.ai_output()` |
| 12 | Binary backup falsely reporting "Restored" | `aider/backup.py:122-128` | Report "Not restored (binary/unreadable file)" when content is None |
| 13 | Bare `except Exception: pass` in model settings | `aider/llm/models.py:77-85` | Changed to `except Exception as e: logging.warning(...)` |
| 14 | `get_read_only_files_content()` missing try/except | `aider/file_manager.py:125-133` | Wrapped `read_text()` in try/except `FileOperationError` |
| 15 | `dump.py` no-op stub | `aider/dump.py`, `coder.py`, `main.py` | Deleted file, removed imports |
| 16 | `get_addable_relative_files()` dead API | `aider/file_manager.py`, `coder.py`, test | Removed method and delegation |
| 17 | Dead `HAS_MCP` block in coder.py | `aider/coder.py:19-25` | Removed unused try/except import block |

## Remediation Round 4 — Completed (2026-04-27)

| # | Issue | File(s) | Change |
|---|-------|---------|--------|
| M1 | `confirm_ask()` auto-accepts all prompts | `aider/io.py` | Now checks `yes_always`; prompts for `(y/n)` input when not set |
| M2 | Case-insensitive regex on DANGEROUS_PATTERNS | `aider/command_executor.py` | Per-pattern flags: 10 case-sensitive, 2 retain `re.IGNORECASE` |
| M3 | `simple_send_with_retries()` dead code | `aider/llm/models.py` | Deleted ~35 lines (zero callers); also resolved L14 (bare `print()`) |
| M4 | Persistent backup dead code | `aider/backup.py`, `test_comprehensive_backup.py` | Deleted 3 methods + `TestPersistentBackup` class (~174 lines) |
| M5 | `FileNotFoundError` shadows builtin | `aider/exceptions.py`, `workspace_service.py`, 2 test files | Renamed to `FileNotFoundAiderError` (~10 changes)

---

## Severity Distribution

| Severity | Count | Description |
|----------|-------|-------------|
| HIGH | 0 | All HIGH issues resolved (rounds 1+2) |
| MEDIUM | 2 | M6/M7 (Dict[str, Any] return types, missing type hints — deferred) |
| LOW | 28 | God class, duplication, inconsistencies, misc (L7 and L14 already resolved) |

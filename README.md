AIDER
===

## Development Commands

Everything runs through `.venv/bin/python`:

```bash
# Run all unit tests
.venv/bin/python -m pytest tests/

# Run a single test file or specific test
.venv/bin/python -m pytest tests/test_agent_runtime.py
.venv/bin/python -m pytest tests/test_agent_runtime.py::TestAgentRuntimeStateTransitions::test_append_response_chunk_updates_partial_and_multi

# Run E2E tests (all 17 tasks)
.venv/bin/python e2e/run.py

# Run specific E2E tasks
.venv/bin/python e2e/run.py --tasks 1 2 3

# Lint
ruff check aider/

# Clean build artifacts
bash clean.sh
```

Tests auto-load `tests/.env` via `tests/conftest.py`, which also purges `ANTHROPIC_AUTH_TOKEN` and `OPENAI_AUTH_TOKEN` env vars (they take priority over `_API_KEY` in the Anthropic SDK and cause 401 errors against third-party endpoints).

## Architecture

This is a stripped-down fork of the Aider AI coding assistant, focused on the agentic turn loop with Anthropic-compatible API + MCP tools.

### Initialization flow
1. `main.py` parses CLI args, loads `.env`, creates `InputOutput`, creates a `Model`
2. `di.py:create_coder()` — the **factory function** — wires all collaborators: `FileManager`, `MessageBuilder`, `EditApplier`, `BackupManager`, `Linter`, `ToolRuntime`, `StreamHandler`, `SlashCommandHandler`, `ShellCommandRunner`
3. `Coder.__init__` receives injected collaborators and creates `AgentRuntime`

### Core turn loop
- **`coder.py`** — Thin orchestrator. The `run()` method calls `slash_command_handler.get_input()` then `self.runtime.run_turn(user_message)`.
- **`agent_runtime.py`** — Owns conversation state (`AgentSessionState` from `runtime_types.py`). The `run_turn()` generator formats messages, streams them to LLM, processes tool call results, and loops until the assistant stops requesting tools.
- **`stream_handler.py`** — Handles both streaming and non-streaming LLM responses. Builds completion requests and yields response chunks.
- **`tool_runtime.py`** — Dispatches tool calls via a producer-consumer queue (`ToolCallQueue`/`ToolCallConsumer`). Handlers by category: `read`, `edit`, `bash`, `ssh`, `mcp`, `fake`.

### Collaborators
- **`file_manager.py`** — File set tracking (`abs_fnames`, `allowed_fnames`, `abs_read_only_fnames`), path resolution, content retrieval with fence detection
- **`message_builder.py`** — Assembles `ChatChunks` (system prompt, done messages, chat files, read-only files, current messages, cache control headers)
- **`tools.py`** — Tool schema definitions only (read_file, str_replace, create_file, delete_file, rename_file, bash, ssh_exec, fake). Execution lives in `tool_runtime.py`.
- **`slash_command_handler.py`** — Handles `/add`, `/drop`, `/files`, `/help`, `/clear`, `/tokens`
- **`shell_command_runner.py`** — Extracts and runs `!command` from user input
- **`workspace_service.py`** — Thin wrapper over `pathlib.Path` operations for testability

### LLM layer (`aider/llm/`)
- `adapters.py` — Provider-specific message/response adaptation (Anthropic, OpenAI)
- `models.py` — Model registry with metadata (token limits, cache support, thinking tokens)
- `completion_client.py` — Low-level completion API calls
- `provider_detector.py` — Detects provider type from endpoint URL

### Key patterns
- **Coder property delegation** — `coder.py` exposes `abs_fnames`, `root`, `fence`, `dry_run`, `num_tool_calls`, etc. as properties that delegate to collaborators. This preserves backward compatibility for tests.
- **Protocols in `interfaces.py`** — `IFileManager`, `IMessageBuilder`, `IStreamHandler`, etc. enable mock substitution in tests.
- **`AgentSessionState.move_back()`** — Archives `cur_messages` into `done_messages` at the end of each turn, flushing ephemeral state.

## E2E Tests
- Located in `e2e/tasks/`, 17 tasks, each with `task.json` + `prompt.txt` + `setup.py` + `verify.py`
- Default model `glm-5` via `ANTHROPIC_BASE_URL=https://open.bigmodel.cn/api/anthropic`
- Known flaky: task 12 (Ollama/Gemma model produces wrong function names), task 15 (LLM ignores bash instruction)
- The e2e runner creates a temp dir, runs setup, invokes `aider` as subprocess with `--message`, then runs verify
- `--dry-run` skips all file writes but still validates inputs (SEARCH match, existence checks)

## Pre-existing test failure
- `test_new_file_with_subdirectory` — `io.write_text` doesn't create parent directories

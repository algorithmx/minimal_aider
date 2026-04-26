# Minimal Aider — Agentic Loop + MCP + Anthropic

A minimal, self-contained AI coding agent with a full agentic loop, native MCP support, and a direct Anthropic API client (no LiteLLM dependency).

## Architecture

The codebase is decomposed into focused collaborators wired via dependency injection (`aider/di.py`):

```
Coder (orchestrator)
├── FileManager        — file set tracking, path resolution, content retrieval
├── EditApplier        — SEARCH/REPLACE parsing, applying, failure reporting, linting
├── MessageBuilder     — ChatChunks assembly, system prompts, file messages
├── ToolProcessor      — tool call dispatch (read_file, edit tools, bash, SSH, MCP, fake tool)
├── StreamHandler      — LLM streaming response handling
├── SlashCommandHandler— user slash command processing
└── AgenticLoop        — main observe → reason → act → edit cycle
```

All collaborators implement protocols defined in `aider/interfaces.py` for testability and mock substitution.

## Files

### Core

| File | Purpose |
|------|---------|
| `aider/coder.py` | Coder class — thin orchestrator wiring collaborators |
| `aider/di.py` | Factory function (`create_coder`) wiring all dependencies |
| `aider/interfaces.py` | Protocol definitions for all components |
| `aider/agentic_loop.py` | Agentic loop orchestration (send → tool calls → repeat) |
| `aider/main.py` | Session bootstrap, CLI entry point |
| `aider/args.py` | CLI argument parsing |

### Collaborators

| File | Purpose |
|------|---------|
| `aider/file_manager.py` | File tracking, path resolution, fence selection |
| `aider/edit_applier.py` | SEARCH/REPLACE edit parsing and application |
| `aider/message_builder.py` | ChatChunks dataclass, message formatting for LLM |
| `aider/tool_processor.py` | Tool call dispatch (file ops, bash, SSH, MCP, fake tool) |
| `aider/stream_handler.py` | Streaming LLM response handling |
| `aider/slash_command_handler.py` | Slash command processing |

### LLM

| File | Purpose |
|------|---------|
| `aider/llm/__init__.py` | Package exports |
| `aider/llm/client.py` | Anthropic API client (direct HTTP, no LiteLLM) |
| `aider/llm/adapters.py` | OpenAI-compatible response/stream adapters |
| `aider/llm/models.py` | Model registry, settings, aliases |
| `aider/llm/reasoning.py` | Extended thinking / reasoning content handling |
| `aider/llm/exceptions.py` | Anthropic API exception mapping |
| `aider/llm/utils.py` | Message sanity checks |
| `aider/llm_client.py` | Thin re-export shim for backward compat |

### Execution

| File | Purpose |
|------|---------|
| `aider/command_executor.py` | Base class for command execution |
| `aider/bash_executor.py` | Local bash command execution |
| `aider/ssh_executor.py` | Remote SSH command execution |

### Support

| File | Purpose |
|------|---------|
| `aider/mcp.py` | MCP server/client (consolidated) |
| `aider/backup.py` | File backup/restore management |
| `aider/linter.py` | File linting |
| `aider/editblock.py` | SEARCH/REPLACE block parsing |
| `aider/prompts.py` | System prompts and tool schemas |
| `aider/io.py` | Terminal I/O (Rich-based) |
| `aider/exceptions.py` | Custom exception classes |
| `aider/tools.py` | Tool definitions and schema helpers |
| `aider/utils.py` | Utility functions |

### UI

| File | Purpose |
|------|---------|
| `aider/ui/__init__.py` | Package exports |
| `aider/ui/console.py` | Console output formatting |
| `aider/ui/markdown.py` | Markdown rendering |

### Tests

| File | Purpose |
|------|---------|
| `tests/test_guardian_*.py` | Guardian tests for each collaborator |
| `tests/test_*.py` | Integration and unit tests |
| `tests/helpers.py` | Shared test fixtures |

### E2E Benchmarks

| File | Purpose |
|------|---------|
| `e2e/run.py` | Benchmark runner (discovers tasks, runs, verifies) |
| `e2e/tasks/*/` | Individual task directories (prompt, setup, verify) |

## Installation

```bash
pip install -r requirements.txt
# or
pip install .
```

## Usage

### Command Line

```bash
# Using Anthropic API
export ANTHROPIC_API_KEY="sk-..."
aider-minimal --model claude-sonnet-4-20250514

# With MCP servers
aider-minimal --model claude-sonnet-4-20250514 --mcp-servers-file mcp-servers.json

# With SSH execution
aider-minimal --model claude-sonnet-4-20250514 --ssh-enabled --ssh-config ~/.ssh/config
```

### Programmatic

```python
from aider.di import create_coder
from aider.llm import Model

model = Model("claude-sonnet-4-20250514")
coder = create_coder(main_model=model, io=my_io)
coder.run(user_input)
```

## E2E Benchmarks

```bash
.venv/bin/python e2e/run.py                    # Run all tasks
.venv/bin/python e2e/run.py 01_create_file      # Run specific task
.venv/bin/python e2e/run.py --model glm-4.5-air # Override model
.venv/bin/python e2e/run.py --list               # List tasks
```

## MCP Server Configuration

Create a JSON file (`mcp-servers.json`):

```json
{
  "mcpServers": {
    "filesystem": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/path/to/dir"],
      "env": {}
    }
  }
}
```

## Configurable Fake Tool

A fake/configurable tool that can be injected into the LLM's tool list for testing
and measuring tool-call obedience with novel schemas the model has never seen in
training data. Disabled by default.

### What it does

When enabled, an additional tool is registered alongside the standard file-editing
tools (read_file, str_replace, etc.). The tool has a novel schema with unfamiliar
parameter names and types — designed to test whether the LLM can follow tool schemas
it hasn't memorized:

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `artifact_ref` | string | yes | Reference code for the artifact to inspect |
| `depth` | integer (1–5) | no | Inspection depth level |
| `mode` | enum: quick/standard/deep | no | Inspection mode |
| `include_metadata` | boolean | no | Whether to include metadata |

When the LLM calls this tool, the handler logs the arguments and returns a canned
JSON response. No real work is performed.

### CLI flags

```
--enable-fake-tool           Enable the fake tool (default: off)
--fake-tool-name NAME        Tool name (default: inspect_artifact)
--fake-tool-response TEXT    Canned response template (default: auto)
```

### Usage

```bash
# Enable with defaults (tool name: inspect_artifact, auto response)
.venv/bin/python -m aider --enable-fake-tool --provider openai --model gemma4:26b \
    -m "Use inspect_artifact to inspect artifact TEST-001"

# Custom tool name
.venv/bin/python -m aider --enable-fake-tool --fake-tool-name analyze_signal \
    --provider openai --model gemma4:26b \
    -m "Analyze signal SIG-42"

# Custom response template (supports {tool_name} and {args} placeholders)
.venv/bin/python -m aider --enable-fake-tool \
    --fake-tool-response "Analysis complete for {tool_name}: {args}" \
    --provider openai --model gemma4:26b \
    -m "Inspect artifact REF-007"
```

### How it works

The feature spans 6 files, all wired through the existing dependency injection:

1. **`aider/args.py`** — Three new CLI flags (`--enable-fake-tool`, `--fake-tool-name`, `--fake-tool-response`)
2. **`aider/prompts.py`** — Default tool description string (`ns.inspect_artifact`)
3. **`aider/tools.py`** — `get_fake_tool(name, description)` factory producing the Anthropic-format tool schema; `get_all_tools()` accepts `include_fake_tool` flag
4. **`aider/tool_processor.py`** — `ToolProcessor.__init__` stores config; `_fake_handler()` logs args and returns canned response; `_dispatch()` overrides `category` to `"fake"` for matching tool names
5. **`aider/di.py`** — Passes `fake_tool_enabled/name/response` kwargs to `ToolProcessor`
6. **`aider/main.py`** — Passes CLI args into `Coder.create()`

No changes to `Coder` itself — kwargs flow through automatically.

### E2E Probes (Category L)

The fake tool schema is also used standalone in the probe suite to measure LLM
tool-call obedience without running the full aider system:

```bash
.venv/bin/python e2e/probes/run_probes.py --category L    # Run 11 obedience probes
```

See `e2e/probes/probes/category_l.py` for the 11 probes and
`docs/gemma4-ollama-probe-report.md` for results.

## Dependencies

Core: `mcp`, `jsonschema`, `rich`, `pillow`, `httpx`, `pyyaml`, `python-dotenv`
CLI: `configargparse`, `shtab`, `prompt-toolkit`, `pyperclip`, `json5`
Data: `pydantic`, `importlib-resources`

See `requirements.txt` for the complete pinned list.

## Package Structure

```
aider/
├── __init__.py
├── __main__.py
├── agentic_loop.py
├── args.py
├── backup.py
├── bash_executor.py
├── coder.py
├── command_executor.py
├── di.py
├── dump.py
├── edit_applier.py
├── editblock.py
├── exceptions.py
├── file_manager.py
├── interfaces.py
├── io.py
├── linter.py
├── llm/
│   ├── __init__.py
│   ├── adapters.py
│   ├── client.py
│   ├── exceptions.py
│   ├── models.py
│   ├── reasoning.py
│   └── utils.py
├── llm_client.py
├── main.py
├── mcp.py
├── message_builder.py
├── prompts.py
├── resources/
│   └── __init__.py
├── slash_command_handler.py
├── ssh_executor.py
├── stream_handler.py
├── tool_processor.py
├── tools.py
├── ui/
│   ├── __init__.py
│   ├── console.py
│   └── markdown.py
└── utils.py
```

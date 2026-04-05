# Code Review Report: `./aider` Module

**Date:** 2025-04-05
**Scope:** Full `aider/` package (34 Python files, ~6,721 lines)
**Purpose:** Functional inventory and architectural review

---

## 1. Executive Summary

`minimal_aider` is a simplified AI pair-programming CLI that interacts with Anthropic's Claude models. It is a stripped-down fork of the original `aider` project with **git integration removed** and replaced by a custom backup system. The codebase follows a **composition-over-inheritance** architecture with dependency injection, decomposing what was originally a God Class (`Coder`) into 8 collaborating components wired through a custom DI container.

---

## 2. Architecture Overview

```
main.py  (CLI entry point)
  |
  v
Coder  (orchestrator, 636 lines)
  |
  +-- FileManager          (file tracking & content)
  +-- EditApplier          (SEARCH/REPLACE parsing & application)
  +-- MessageBuilder       (chat chunk assembly)
  +-- ToolProcessor        (tool call dispatch)
  +-- StreamHandler        (LLM streaming output)
  +-- SlashCommandHandler  (interactive commands)
  +-- AgenticLoop          (send/receive/tool-call loop)
  +-- DIContainer          (dependency wiring)
```

All collaborators are wired via `aider/container.py` (DIContainer) and `aider/di.py` (factory functions). Abstract interfaces in `aider/interfaces.py` define Protocol classes for each collaborator, enabling testability via mock substitution.

---

## 3. Module-by-Module Functional Report

### 3.1 Entry Point & Configuration

| Module | Lines | Functionality |
|--------|------:|--------------|
| `main.py` | 209 | CLI entry point. Parses args, loads `.env`, validates API key, creates `Model`, `InputOutput`, `Coder` via DI. Supports interactive mode, single-message mode (`-m`), and message-file mode (`-f`). Restores chat history from markdown. |
| `args.py` | 147 | Argument parser. Handles model selection, API key/URL, model settings, thinking tokens, streaming toggle, chat history, MCP servers, verbose mode. |
| `__main__.py` | 10 | Runs `main()` from `aider.main`. |
| `__init__.py` | 1 | Empty (version is set elsewhere). |

### 3.2 Core Orchestrator

| Module | Lines | Functionality |
|--------|------:|--------------|
| `coder.py` | 636 | Main `Coder` class. Factory method `create()` delegates to DI container. Constructor accepts all collaborators via injection. Delegates to collaborators for file ops, edits, messages, tools, streaming, slash commands, and the agentic loop. Property delegation on `Coder` provides backward compatibility (`abs_fnames`, `root`, `fence`, `dry_run`, `num_tool_calls`, `max_tool_calls`, `mcp_tools`, `backup_manager`). Contains `run()` for main REPL and `send_message()` generator. Handles keyboard interrupt double-tap exit. |

### 3.3 Collaborator Components

#### FileManager (`file_manager.py`, 172 lines)
- **File set tracking**: `abs_fnames` (active context), `abs_read_only_fnames`, `allowed_fnames` (can be read but not in context)
- **Path resolution**: `abs_root_path()`, `get_rel_fname()` for absolute/relative conversion
- **Content retrieval**: `get_abs_fnames_content()` generator, `get_files_content()` formatted, `get_read_only_files_content()`
- **Fence selection**: `choose_fence()` picks a code fence that doesn't conflict with file content (supports ```, `````, and XML-style fences)
- **Image support**: `get_images_message()` base64-encodes images for vision-capable models

#### EditApplier (`edit_applier.py`, 188 lines)
- **SEARCH/REPLACE application**: Parses LLM response for edit blocks, applies via `editblock.do_replace()`
- **Backup-before-edit**: Backs up all target files before modification
- **New file creation**: Detects empty SEARCH sections for new files, auto-adds to chat
- **Failure reporting**: `_report_failed_edits()` shows similar lines via `difflib` to help LLM self-correct
- **Post-edit linting**: Delegates to `Linter` for syntax validation
- **Dry-run mode**: When enabled, skips writing but tracks what would change

#### MessageBuilder (`message_builder.py`, 157 lines)
- **ChatChunks dataclass**: Holds system, examples, done, repo, readonly_files, chat_files, cur, and reminder message lists. `all_messages()` concatenates in correct order.
- **File messages**: `get_chat_files_messages()` builds available-vs-active file listings; `get_readonly_files_messages()` includes read-only file content
- **Format pipeline**: `format_chat_chunks()` assembles full message sequence; `format_messages()` wraps with optional cache headers

#### ToolProcessor (`tool_processor.py`, 398 lines)
- **Tool dispatch**: Routes tool calls into 3 categories: `read_file`, file-editing (`edit_file`/`create_file`/`delete_file`/`rename_file`), and MCP tools
- **read_file handling**: Security check against `allowed_fnames`, adds file to active context, returns content
- **File editing**: Delegates to `ToolExecutor` for execution, tracks edited files, triggers linting
- **MCP integration**: Async tool discovery from MCP servers, grouped execution with confirmation prompt, error handling per-server
- **Tool call limit**: Enforces `max_tool_calls` (default 25) to prevent runaway loops

#### StreamHandler (`stream_handler.py`, 122 lines)
- **Streaming output**: `show_send_output_stream()` processes SSE chunks, handles reasoning/thinking content (hidden from user), accumulates tool call chunks
- **Non-streaming**: `show_send_output()` processes complete responses, converts tool calls to streaming format for uniform downstream handling
- **Send orchestration**: `send()` calls `model.send_completion()`, manages exceptions, logs LLM history

#### SlashCommandHandler (`slash_command_handler.py`, 162 lines)
- **Interactive commands**: `/add <file>`, `/drop <file>`, `/files` (or `/ls`), `/help`, `/quit`/`/exit`/`/bye`
- **File add**: Validates file exists, adds to allowed + active sets, returns content as user message
- **File drop**: Removes from active context (file stays allowed)
- **File listing**: Shows allowed files with `[active]` markers and files in context

#### AgenticLoop (`agentic_loop.py`, 184 lines)
- **Main loop**: Send message -> receive response -> process tool calls -> repeat until no tool calls
- **Error recovery**: Exponential backoff retry for API errors (configurable per exception type), context window exhaustion handling
- **Keyboard interrupt**: Captures interruption, appends system messages to maintain conversation coherence
- **Tool call continuation**: After tool results, loops back to send updated messages
- **Intent detection**: Checks if LLM expressed intent to continue reading files and sends follow-up prompt
- **Fallback SEARCH/REPLACE**: If LLM response contains text-based edit blocks (not tool calls), applies them as fallback

### 3.4 Dependency Injection

| Module | Lines | Functionality |
|--------|------:|--------------|
| `container.py` | 565 | Full DI container. Type-based registration/resolution, constructor injection via `inspect.signature`, lifecycle scopes (singleton, transient, scoped), factory functions, instance registration, named registrations, circular dependency detection, thread-safe singleton creation, auto-registration for simple classes. `ServiceProvider` provides read-only view; `DIScope` manages scoped lifetimes. |
| `di.py` | 256 | Application-specific wiring. `create_container()` registers all components; `create_coder()` factory resolves dependencies and creates `Coder`. Registration includes LLM client (singleton), model info (singleton), and all collaborators (transient). |

### 3.5 Interfaces

| Module | Lines | Functionality |
|--------|------:|--------------|
| `interfaces.py` | 317 | `@runtime_checkable` Protocol definitions for all collaborators: `ILLMClient`, `IModelInfoProvider`, `IFileManager`, `IBackupManager`, `ILinter`, `IEditApplier`, `IMessageBuilder`, `IToolProcessor`, `IAgenticLoop`, `IStreamHandler`, `ISlashCommandHandler`, `IInputOutput`. Also provides ABC base classes (`AbstractLLMClient`, `AbstractBackupManager`). |

### 3.6 Editing Engine

| Module | Lines | Functionality |
|--------|------:|--------------|
| `editblock.py` | 484 | SEARCH/REPLACE block parser and applicator. Parses `<<<<<<< SEARCH` / `=======` / `>>>>>>> REPLACE` blocks from LLM responses. Strategies: exact match, flexible whitespace, blank-line tolerance, `...` elision handling. Filename resolution with exact match, basename match, and fuzzy matching via `difflib`. `find_similar_lines()` for error diagnostics. |

### 3.7 File Editing Tools

| Module | Lines | Functionality |
|--------|------:|--------------|
| `tools.py` | 390 | Defines 5 Anthropic API tool schemas: `read_file`, `edit_file`, `create_file`, `delete_file`, `rename_file`. `ToolExecutor` class executes each tool with backup-before-modify semantics. Handles both OpenAI adapter format (`function.name/arguments`) and Anthropic native format (`name/input`). Security: path traversal check in `_read_file`. |

### 3.8 LLM Integration (`llm/` package)

| Module | Lines | Functionality |
|--------|------:|--------------|
| `llm/__init__.py` | 104 | Re-exports all symbols from submodules. |
| `llm/client.py` | 102 | `AnthropicClient` wrapper. Instance-level configuration (timeout, base_url, api_key, http_client). `get_client()` lazy-creates `anthropic.Anthropic`. `count_tokens()` uses Anthropic API. |
| `llm/models.py` | 534 | `Model` class (extends `ModelSettings`). Alias resolution (`sonnet` -> `claude-sonnet-4-20250514`). Token counting (API-based with heuristic fallback of ~4 chars/token). Image token cost calculation. Model settings loaded from YAML resource. `send_completion()` converts messages/tools to Anthropic format and handles streaming/non-streaming. `simple_send_with_retries()` with exponential backoff. Thinking token budget support (`set_thinking_tokens()` parses `8k`/`1M` notation). |
| `llm/adapters.py` | 364 | Anthropic-to-OpenAI format adapters. Data classes: `AdapterCompletion`, `AdapterChoice`, `AdapterMessage`, `AdapterToolCall`, `AdapterDelta`, `AdapterStreamChunk`, etc. `adapt_response()` converts non-streaming response. `stream_adapter()` converts SSE stream. `build_tool_call_from_chunks()` reassembles partial tool calls. `convert_messages()` extracts system prompt. `convert_tools()` and `convert_tool_choice()` handle format translation. |
| `llm/reasoning.py` | 28 | Stub module for reasoning/thinking content handling. Currently pass-through. |
| `llm/exceptions.py` | 69 | `ExInfo` dataclass with retry policy. Maps Anthropic SDK exceptions to metadata. `AnthropicExceptions` class provides `exceptions_tuple()` for catch blocks and `get_ex_info()` with special handling for context window errors. |
| `llm/utils.py` | 57 | `sanity_check_messages()` validates user/assistant alternation. `register_models()` loads model settings from YAML files. |
| `llm_client.py` | 50 | Backward-compatibility re-export module. Re-exports everything from `aider.llm`. |

### 3.9 Support Modules

| Module | Lines | Functionality |
|--------|------:|--------------|
| `backup.py` | 267 | `BackupManager`. In-memory session backups (filepath -> list of snapshots). `backup_file()` records content or "didn't exist" state. `undo_last()` restores most recent backup. Persistent backup to `.aider/backups/` with metadata JSON. Backup history tracking, max 100 snapshots per file. |
| `linter.py` | 312 | `Linter`. Multi-language syntax validation: Python (AST), JSON/JSONC, JavaScript (via `node --check`), HTML (tag balance), CSS (brace balance), YAML (via PyYAML), Markdown (code fence balance), Bash (via `bash -n`). Falls back to brace/paren balance when external tools unavailable. Returns `(is_valid, [LintError])` tuples. |
| `mcp.py` | 150 | MCP (Model Context Protocol) server support. `McpServer` class manages stdio-based connections with async session lifecycle. Config loaded from JSON string or file, with `mcpServers` key structure. Uses `mcp` Python SDK. |
| `io.py` | 208 | `InputOutput`. Terminal I/O with ANSI color support. Color-coded file operation messages (`[read]`, `[added]`, `[edited]`, `[deleted]`). File read/write with encoding error handling. Simple `> ` prompt. `ConfirmGroup` stub. |
| `exceptions.py` | 311 | Comprehensive exception hierarchy: `AiderError` base, file ops (`FileOperationError`, `FileReadError`, `FileAccessError`), edit ops (`SearchReplaceError`, `NoMatchError`, `MultipleMatchesError`), tool ops (`ToolError`, `ToolExecutionError`), LLM ops (`APIError`, `RateLimitError`, `ContextWindowError`), MCP ops (`MCPServerError`). `ErrorHandler` provides centralized formatting. `raise_from_os_error()` converts OS errors to typed exceptions. |
| `prompts.py` | 915 | Immutable singleton prompt store. `_TemplateString` supports `.format()` with immutability. `_PromptNamespace` prevents modification after installation. Organized into: `system` (main instructions), `files` (file messages), `behaviors` (lazy/overeager prompts), `messages` (dynamic templates), `errors` (error messages), `ui` (status messages), `help` (command help), `tools` (tool descriptions), `editblock` (regex patterns), `llm` (constants), `examples` (few-shot). Auto-installs on import. |
| `utils.py` | 108 | Utilities: `touch_file()` creates file with parent dirs, `find_common_root()`, `is_image_file()`, `split_chat_history_markdown()` parses `## User:`/`## Assistant:` format, debug helpers. |
| `dump.py` | 2 | `dump()` function (imported for debugging). |

---

## 4. Data Flow

```
User Input
    |
    v
SlashCommandHandler.get_input()  -->  [handles /add, /drop, etc.]
    |
    v
AgenticLoop.run()
    |-- MessageBuilder.format_messages()  -->  ChatChunks.all_messages()
    |-- StreamHandler.send()              -->  Model.send_completion()
    |       |                                      |
    |       |                              Anthropic API (streaming)
    |       v                                      |
    |   StreamHandler.show_send_output_stream() <---+
    |       |
    |       v
    |-- ToolProcessor.process_tool_calls()
    |       |-- read_file      --> add to context
    |       |-- edit/create/delete/rename --> ToolExecutor --> EditApplier
    |       |-- MCP tools      --> async execution via MCP SDK
    |       |
    |       v  (if tool calls, loop back to send)
    |-- [repeat]
    |
    v
EditApplier.apply_updates()  [fallback for text SEARCH/REPLACE]
    |-- editblock.do_replace()  -->  replace_most_similar_chunk()
    |-- Linter.lint()
    |-- BackupManager.backup_file()
    |
    v
Output to user via InputOutput
```

---

## 5. Key Design Decisions

1. **No Git Dependency**: All version control is replaced by `BackupManager` with in-memory session snapshots and optional persistent disk backups.

2. **Anthropic-Only**: The LLM layer is exclusively Anthropic, using the `anthropic` Python SDK directly. An adapter layer converts between Anthropic and OpenAI-compatible formats internally.

3. **Tool-Based Editing**: Primary editing path uses Anthropic tool calls (`edit_file`, `create_file`, etc.) rather than text-based SEARCH/REPLACE parsing. The SEARCH/REPLACE parser remains as a fallback for responses that don't use tools.

4. **Composition Over Inheritance**: The original `Coder` God Class was decomposed into 8 collaborators, each with a Protocol interface for testability.

5. **Immutable Prompts**: All prompt strings are locked after initialization via `_PromptNamespace` with `__setattr__` interception. Template strings support `.format()` but cannot be reassigned.

6. **DI Container**: A custom 565-line DI container handles constructor injection, lifecycle scopes, circular dependency detection, and auto-registration.

---

## 6. Notable Observations

### Strengths
- Clean separation of concerns via the collaborator pattern
- Comprehensive exception hierarchy with structured error context
- Multi-language linting without external dependencies (except optional `node`, `bash`)
- Flexible SEARCH/REPLACE matching (exact, whitespace-flexible, elision-aware)
- Thread-safe singleton creation in DI container
- Security: path traversal checks in `ToolExecutor._read_file()`

### Potential Issues
- **`di.py` line 408-469**: Hardcoded parameter name checks for DI resolution (`if param_name == "io"`, `if param_name == "file_manager"`, etc.) - brittle and must be updated manually for new dependencies
- **`editblock.py` line 460-463**: ValueError in block parsing raises with the entire processed content as prefix, which could produce very large error messages
- **`tool_processor.py` line 143-151**: Creates anonymous `type()` objects to construct synthetic tool call responses - fragile and hard to debug
- **`Model.__init__()` (models.py)**: Raises `ValueError` if `llm_client` or `model_info_provider` is `None`, but `main.py` creates `Model` directly without DI, which requires these to be injected separately
- **`llm/utils.py`**: Contains a duplicate `register_models()` function also present in `llm/models.py`
- **`Prompts._install()`**: Called at module import time (line 915 of `prompts.py`), making it impossible to import the module without full initialization

### Dead / Minimal Code
- `llm/reasoning.py`: All 3 functions are pass-through stubs
- `utils.py:check_pip_install_extra()`: Empty function body
- `io.py:ConfirmGroup`: Empty class
- `Coder.use_git` parameter: Accepted but explicitly ignored
- Several `Coder` fields (`cache_warming_thread`, `chat_language`, `yield_stream`, `temperature`): Initialized but never meaningfully used

---

## 7. File Size Distribution

```
prompts.py           915 lines  (13.6%)  - Prompt store
coder.py             636 lines  ( 9.5%)  - Orchestrator
container.py         565 lines  ( 8.4%)  - DI container
editblock.py         484 lines  ( 7.2%)  - SEARCH/REPLACE parser
tools.py             390 lines  ( 5.8%)  - Tool definitions & executor
tool_processor.py    398 lines  ( 5.9%)  - Tool dispatch
exceptions.py        311 lines  ( 4.6%)  - Exception hierarchy
linter.py            312 lines  ( 4.6%)  - Syntax validation
interfaces.py        317 lines  ( 4.7%)  - Protocol definitions
di.py                256 lines  ( 3.8%)  - DI wiring
backup.py            267 lines  ( 4.0%)  - File backups
llm/models.py        534 lines  ( 7.9%)  - Model configuration
llm/adapters.py      364 lines  ( 5.4%)  - Format adapters
```

**Total: ~6,721 lines across 34 files.**

---

## 8. Dependency Graph (Simplified)

```
main.py --> args, coder, di, io, llm_client, mcp, prompts, utils
coder.py --> all collaborators, interfaces, prompts
di.py --> container, interfaces, all collaborators
container.py --> (standalone, no aider imports)
interfaces.py --> (standalone, abc + typing only)

file_manager.py --> exceptions, utils
edit_applier.py --> backup, editblock, exceptions, linter, prompts
message_builder.py --> prompts, (ChatChunks dataclass)
tool_processor.py --> tools, exceptions, prompts
stream_handler.py --> llm_client (adapters, exceptions)
slash_command_handler.py --> exceptions, prompts
agentic_loop.py --> llm_client (adapters, exceptions), prompts

tools.py --> editblock, prompts
editblock.py --> prompts
backup.py --> (standalone, stdlib only)
linter.py --> prompts
mcp.py --> (mcp SDK), prompts
io.py --> exceptions, prompts
exceptions.py --> (standalone, stdlib only)
prompts.py --> (standalone, stdlib only)

llm/client.py --> anthropic, httpx
llm/models.py --> yaml, PIL, llm/client, llm/adapters, llm/exceptions, llm/reasoning
llm/adapters.py --> (standalone, stdlib only)
llm/exceptions.py --> anthropic
llm/reasoning.py --> (standalone)
llm/utils.py --> yaml, llm/models
```

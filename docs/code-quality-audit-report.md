# Comprehensive Code Quality Audit Report

**Scope**: 10 files in the `aider/` package (`bash_executor.py`, `command_executor.py`, `ssh_executor.py`, `slash_command_handler.py`, `mcp.py`, `tools.py`, `args.py`, `di.py`, `dump.py`, `stream_handler.py`)
**Date**: 2026-04-26
**Auditor**: Deep code inspection

---

## Table of Contents

1. [Executive Summary](#executive-summary)
2. [File-by-File Findings](#file-by-file-findings)
   - [bash_executor.py](#1-bash_executorpy)
   - [command_executor.py](#2-command_executorpy)
   - [ssh_executor.py](#3-ssh_executorpy)
   - [slash_command_handler.py](#4-slash_command_handlerpy)
   - [mcp.py](#5-mcppy)
   - [tools.py](#6-toolspy)
   - [args.py](#7-argspy)
   - [di.py](#8-dipy)
   - [dump.py](#9-dumppy)
   - [stream_handler.py](#10-stream_handlerpy)
3. [Cross-File / Systemic Issues](#cross-file--systemic-issues)
4. [Issue Summary Table](#issue-summary-table)

---

## Executive Summary

The audit identified **47 distinct issues** across the 10 files reviewed. The most severe finding is a **CRITICAL infinite recursion bug** in `bash_executor.py` where `BashExecutor.search_history()` calls itself unconditionally, guaranteeing a `RecursionError` at runtime. The second most severe is a **HIGH command injection surface** in `bash_executor.py` where `shell=True` is used with LLM-generated command strings.

Other systemic concerns include: pervasive use of `except Exception` catching all exceptions broadly, duplicated tool-schema factory functions across three executor files, heavy reliance on a global singleton `Prompts.get()` with no dependency injection, inconsistent type annotation practices, and a stub `dump()` function imported (but never called) in multiple modules.

---

## File-by-File Findings

---

### 1. bash_executor.py

**File**: `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/bash_executor.py`

#### ISSUE BASH-001: Infinite Recursion in `search_history` -- CRASH BUG

- **Lines**: 74-76
- **Category**: Dead code / unreachable code (runtime crash)
- **Severity**: CRITICAL

```python
def search_history(self, pattern: str) -> str:
    """Search local bash history."""
    return self.search_history(pattern)  # <-- calls itself!
```

`BashExecutor.search_history()` calls `self.search_history(pattern)`, which is itself. This is not delegating to the base class `CommandExecutor.search_history()` -- it will recurse infinitely until the Python call stack overflows (`RecursionError`). The call chain from `ToolProcessor._bash_handler()` at line 561 of `tool_processor.py` invokes `self._bash_executor.search_history(...)`, so this code path is reachable in production.

Compare with `view_history` at line 70-72 which correctly delegates to `self.view_log(index)`. The `search_history` override should either be removed (letting the base class handle it) or should call `super().search_history(pattern)`.

---

#### ISSUE BASH-002: Command Injection via `shell=True`

- **Lines**: 27-38
- **Category**: Security vulnerability
- **Severity**: HIGH

```python
shell_metacharacters = set('|><;&$`')
needs_shell = any(ch in command for ch in shell_metacharacters)

if needs_shell:
    result = subprocess.run(
        command,
        shell=True,
        ...
    )
```

The command string originates from LLM tool call arguments (controlled by the AI model), and `shell=True` is used whenever the command contains shell metacharacters. While there is a dangerous-pattern check in the base class, it is regex-based and incomplete. The metacharacter detection set `set('|><;&$`')` is missing `(`, `)`, `{`, `}`, `\n`, `\t`, `~`, `!`, `#`, which can all be used for shell expansion and injection.

Additionally, the `shell=False` path at line 42 uses `shlex.split(command)`, but `shlex.split` will raise `ValueError` on malformed shell syntax (unbalanced quotes), which is caught only by the broad `except Exception` at line 67, silently converting it to a generic error string with no distinction from actual command failures.

---

#### ISSUE BASH-003: Inconsistent stdout/stderr Combination Pattern

- **Lines**: 50-56
- **Category**: Copy-paste duplication
- **Severity**: MEDIUM

The stdout/stderr combination pattern:

```python
output_parts = []
if result.stdout:
    output_parts.append(result.stdout)
if result.stderr:
    output_parts.append(f"--- stderr ---\n{result.stderr}")
```

This is copy-pasted identically in `ssh_executor.py` lines 91-95. This logic should be a shared method on the base class.

---

#### ISSUE BASH-004: Broad `except Exception` Swallows All Errors

- **Lines**: 67-68
- **Category**: Missing or broken error handling
- **Severity**: MEDIUM

```python
except Exception as e:
    return {'output': '', 'exit_code': -1, 'error': str(e)}
```

Every possible exception -- including `MemoryError`, `SystemExit`, `KeyboardInterrupt` (via base classes in some Python versions), and programming bugs -- is silently caught and converted to a generic error string. This makes debugging very difficult and can mask serious issues.

---

#### ISSUE BASH-005: Unused Import `Optional`

- **Line**: 8
- **Category**: Dead code / unused imports
- **Severity**: LOW

```python
from typing import Optional
```

`Optional` is never used anywhere in the file. All type hints in the file use concrete types or `int`, `str`, `bool`.

---

#### ISSUE BASH-006: Return Type Dict Instead of Typed Dataclass

- **Lines**: 57-61
- **Category**: Type safety issues
- **Severity**: MEDIUM

The `_execute_raw` method returns `dict` with magic keys (`'output'`, `'exit_code'`, `'error'`). The base class `CommandExecutor._execute_raw` declares the return type as `Dict[str, Any]`. This is an `Any`-typed dictionary pattern -- the contract between base class and subclasses relies entirely on convention. A `CommandResult` dataclass would provide type safety and self-documentation.

---

#### ISSUE BASH-007: Late Import Inside Function

- **Line**: 81
- **Category**: Malpractices and anti-patterns
- **Severity**: LOW

```python
def get_bash_tool() -> dict:
    """Get bash tool definition for Anthropic API."""
    from aider.prompts import Prompts
    prompts = Prompts.get()
```

The import of `Prompts` is done inside the function body. While sometimes used to break circular imports, this is inconsistent with `ssh_executor.py` and `tools.py` which also use `Prompts` at module level or in similar factory functions. No circular import justification exists here since `prompts.py` does not import `bash_executor.py`.

---

### 2. command_executor.py

**File**: `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/command_executor.py`

#### ISSUE CMD-001: `Dict[str, Any]` Return Type on Abstract Method

- **Lines**: 110-118
- **Category**: Type safety issues (Any abuse)
- **Severity**: MEDIUM

```python
@abstractmethod
def _execute_raw(self, command: str, timeout: int) -> Dict[str, Any]:
```

The return type `Dict[str, Any]` provides no compile-time safety about what keys are present or their value types. Both `BashExecutor` and `SSHExecutor` must return a dict with specific keys (`output`, `exit_code`, `error`) but this contract is implicit.

---

#### ISSUE CMD-002: Unstructured Dangerous Pattern List

- **Lines**: 71-84
- **Category**: Hardcoded values / Inconsistent patterns
- **Severity**: MEDIUM

```python
DANGEROUS_PATTERNS = [
    (r'rm\s+-[a-zA-Z]*r', "recursive deletion"),
    (r'dd\s+if=', "disk write operation"),
    ...
]
```

The `DANGEROUS_PATTERNS` list is a module-level constant with regex patterns. Issues:
1. The fork bomb pattern (`:\s*\)\s*\{\s*:\s*:\s*};`) is naive and trivially bypassed with whitespace variations.
2. The `curl|bash` patterns do not cover `wget -O - | sh`, `python -c "$(curl ...)"`, or `source <(curl ...)`.
3. There is no `sudo` pattern -- `sudo rm -rf /` is arguably more dangerous than `rm -rf /`.
4. This list is hardcoded rather than loaded from configuration, making it impossible for users to extend.

---

#### ISSUE CMD-003: Case-Insensitive Regex on Shell Commands

- **Line**: 183
- **Category**: Security vulnerability
- **Severity**: LOW

```python
if re.search(pattern, command, re.IGNORECASE):
```

Using `re.IGNORECASE` on shell commands is incorrect. Shell commands are case-sensitive on Linux. `RM -rf /` is not a valid command. While the extra safety does not cause harm, it indicates a misunderstanding of the threat model -- the dangerous pattern detection is not a security boundary (the confirmation prompt is), so false positives/negatives from case-insensitive matching are acceptable but wasteful.

---

#### ISSUE CMD-004: Unused Import `Path`

- **Line**: 13
- **Category**: Dead code / unused imports
- **Severity**: LOW

`Path` is imported on line 13 but never used in the file.

---

#### ISSUE CMD-005: Truncation Loses stderr Information

- **Lines**: 160-165
- **Category**: Malpractices
- **Severity**: MEDIUM

```python
if len(raw_output) > self.MAX_OUTPUT_LENGTH:
    raw_output = raw_output[:self.MAX_OUTPUT_LENGTH]
    truncated = True
```

When output is truncated, only the first `MAX_OUTPUT_LENGTH` characters are kept. For long-running commands, important error messages often appear at the end (in stderr). A smarter truncation strategy (keep head + tail, or prioritize stderr) would preserve more useful information.

---

#### ISSUE CMD-006: Module-Level Function for Tool Schema (Not on Class)

- **Lines**: 268-308
- **Category**: SOLID violations / Inconsistent patterns
- **Severity**: MEDIUM

The tool schema factory functions `get_command_history_tool()` and `get_command_search_tool()` are module-level functions that take an `environment` string parameter. These are related to the `CommandExecutor` class but are not methods on it or on a companion class. This scatters the tool schema definitions across multiple files (`command_executor.py`, `bash_executor.py`, `ssh_executor.py`) rather than consolidating them.

---

### 3. ssh_executor.py

**File**: `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/ssh_executor.py`

#### ISSUE SSH-001: Mutable Dataclass Used as Configuration

- **Lines**: 16-28
- **Category**: SOLID violations / Malpractices
- **Severity**: MEDIUM

```python
@dataclass
class SSHConfig:
    host: str
    user: Optional[str] = None
    port: int = 22
    ...
    control_path: str = "~/.ssh/controlmasters/%r@%h:%p"
```

`SSHConfig` is a mutable dataclass (`@dataclass` without `frozen=True`). It is used as configuration that is passed around and its fields are read but never guarded against mutation. If any code mutates the config object, it would affect all references.

---

#### ISSUE SSH-002: Inline Import Inside Method

- **Line**: 60
- **Category**: Malpractices
- **Severity**: LOW

```python
if control_path.startswith("~"):
    import os
    control_path = os.path.expanduser(control_path)
```

`os` is imported inside a method body rather than at module level. This is a style inconsistency -- `os` is a standard library module with no circular import risk.

---

#### ISSUE SSH-003: No Input Validation on SSH Host

- **Lines**: 50-76, 78-106
- **Category**: Security vulnerability
- **Severity**: HIGH

The `host` parameter from LLM tool call arguments is inserted directly into the SSH command line without any validation:

```python
target = f"{self.config.user}@{self.config.host}" if self.config.user else self.config.host
cmd.append(target)
cmd.append(remote_command)
```

While SSH is invoked via `subprocess.run` with a list (not `shell=True`), a malicious `host` value containing spaces or special characters could cause unexpected behavior. More critically, the `remote_command` is appended as a single argument to SSH, which will be executed by the remote shell. This is by design, but there is no sanitization of the command before it is sent to the remote host.

---

#### ISSUE SSH-004: New SSHExecutor Created Per Call

- **Lines**: 586-589 (tool_processor.py), 42-44 (ssh_executor.py)
- **Category**: SOLID violations / Performance
- **Severity**: MEDIUM

In `tool_processor.py`, `_ssh_handler()` creates a **new** `SSHExecutor` instance for every single SSH tool call:

```python
executor = SSHExecutor(
    self.io, config,
    require_confirmation=not self.ssh_auto_confirm,
)
```

This means a new SSH connection is established for every command, completely bypassing the ControlMaster persistence feature configured in `SSHConfig`. The `BashExecutor` is correctly cached (`self._bash_executor`), but SSH executors are not.

---

#### ISSUE SSH-005: ControlPath Directory Never Created

- **Lines**: 27, 57-64
- **Category**: Missing error handling
- **Severity**: MEDIUM

```python
control_path: str = "~/.ssh/controlmasters/%r@%h:%p"
```

The control path expands to `~/.ssh/controlmasters/`, but this directory is never created. SSH will silently fail to establish a ControlMaster connection if the directory does not exist, falling back to a fresh connection each time with no warning to the user.

---

#### ISSUE SSH-006: Duplicated Tool Schema Factory Functions

- **Lines**: 109-205
- **Category**: Copy-paste duplication
- **Severity**: MEDIUM

Three tool schema factory functions (`get_ssh_exec_tool`, `get_ssh_history_tool`, `get_ssh_search_tool`) are structurally identical to the three functions in `bash_executor.py` (`get_bash_tool`, `get_bash_history_tool`, `get_bash_search_tool`) and the two in `command_executor.py` (`get_command_history_tool`, `get_command_search_tool`). All follow the same pattern of returning a dict with `name`, `description`, and `input_schema`. This is a clear DRY violation.

---

### 4. slash_command_handler.py

**File**: `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/slash_command_handler.py`

#### ISSUE SLASH-001: Excessive `Prompts.get()` Calls

- **Lines**: 54, 58, 64, 75, 90, 107, 115, 130, 135, 161
- **Category**: Performance / Malpractices
- **Severity**: MEDIUM

`Prompts.get()` is called 10 times across this file, sometimes multiple times within the same method. Each call goes through a singleton lookup pattern. While the overhead is small, it should be cached as `self.prompts = Prompts.get()` in `__init__` (as done in `ToolProcessor` and `InputOutput`) and reused.

---

#### ISSUE SLASH-002: `EOFError` Used for Control Flow

- **Line**: 54
- **Category**: Malpractices and anti-patterns
- **Severity**: MEDIUM

```python
if command in ('/quit', '/exit', '/bye'):
    raise EOFError(Prompts.get().messages.keyboard_interrupt)
```

Using `EOFError` as a control flow mechanism for quit/exit commands is a misuse of the exception hierarchy. `EOFError` semantically means "end of file was reached", not "user requested exit". This makes it indistinguishable from an actual EOF condition (e.g., piped input ending). A custom `ExitCommand` exception would be clearer.

---

#### ISSUE SLASH-003: f-string Formatting Without Prompts System

- **Lines**: 86, 123
- **Category**: Inconsistent patterns
- **Severity**: LOW

```python
self.io.info(f"'{filepath}' is already in the conversation context.")
self.io.tool_warning(f"'{filepath}' is not in the conversation context.")
```

Most user-facing strings in this file use the `Prompts` system for centralized string management, but these two messages are hardcoded as f-strings, violating the project's own pattern.

---

#### ISSUE SLASH-004: Unchecked `coder` Parameter Type

- **Lines**: 20, 44, 80, 118
- **Category**: Type safety issues
- **Severity**: LOW

The `coder` parameter is passed to `get_input()`, `handle_slash_command()`, `_cmd_add()`, and `_cmd_drop()` but has no type annotation. It is used as a duck-typed object -- its existence and interface are implicit.

---

#### ISSUE SLASH-005: Redundant `FileOperationError` Import

- **Line**: 9
- **Category**: Dead code / unused imports
- **Severity**: LOW

`FileOperationError` is imported at module level and used only in `_cmd_add()` at line 106. This is valid, but the file also could rely on the broader `AiderError` base class. Minor -- import is technically used but worth noting as an opportunity to simplify the import.

---

### 5. mcp.py

**File**: `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/mcp.py`

#### ISSUE MCP-001: Broad Exception Handling in `connect()`

- **Lines**: 57-60
- **Category**: Missing or broken error handling
- **Severity**: MEDIUM

```python
except Exception as e:
    logging.error(f"Error initializing server {self.name}: {e}")
    await self.disconnect()
    raise
```

While the exception is re-raised (not swallowed), catching `Exception` is overly broad. This could catch `asyncio.CancelledError` (in Python < 3.9, before it became `BaseException`), `KeyboardInterrupt`, or other unexpected exceptions. The code should catch specific exception types.

---

#### ISSUE MCP-002: Broad Exception Handling in `disconnect()`

- **Lines**: 68-69
- **Category**: Missing or broken error handling (swallowed exceptions)
- **Severity**: MEDIUM

```python
except Exception as e:
    logging.error(f"Error during cleanup of server {self.name}: {e}")
```

Exceptions during cleanup are silently swallowed and only logged. While this is common practice for cleanup code, it means resource leaks (unclosed file descriptors, sockets) will be silently hidden.

---

#### ISSUE MCP-003: Copy-Pasted Parse Functions

- **Lines**: 72-100, 103-135
- **Category**: Copy-paste duplication
- **Severity**: HIGH

`_parse_mcp_servers_from_json_string()` and `_parse_mcp_servers_from_file()` are nearly identical functions. They share the same core logic (iterate `mcpServers`, create `McpServer` objects, log) with only minor differences in the source (JSON string vs file) and error messages. The duplication is approximately 30 lines of identical code.

---

#### ISSUE MCP-004: `logging` Module Used Inconsistently

- **Lines**: 37, 40, 58, 69
- **Category**: Inconsistent patterns
- **Severity**: LOW

The `McpServer` class uses Python's `logging` module directly, while the rest of the codebase uses `self.io.tool_warning()`, `self.io.tool_error()`, etc. for user-visible output. This creates an inconsistency where MCP errors may go to a different output channel than all other errors.

---

#### ISSUE MCP-005: No Type Annotations on Public Methods

- **Lines**: 26-69
- **Category**: Type safety issues
- **Severity**: LOW

`McpServer.__init__`, `connect()`, and `disconnect()` have no parameter or return type annotations (except `_cleanup_lock`).

---

#### ISSUE MCP-006: Environment Variable Leakage in MCP Server Config

- **Line**: 45
- **Category**: Security vulnerability
- **Severity**: HIGH

```python
env={**os.environ, **self.config["env"]} if self.config.get("env") else None,
```

The entire `os.environ` is passed to the MCP server process. This means any environment variables in the current process (API keys, tokens, passwords) are exposed to the MCP server. Only the explicitly configured environment variables should be passed, not a merge with the full parent environment.

---

### 6. tools.py

**File**: `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/tools.py`

#### ISSUE TOOLS-001: Unnecessary Wrapper Function `_get_file_editing_tools_list`

- **Lines**: 25-114
- **Category**: Dead code / unnecessary abstraction
- **Severity**: LOW

```python
def _get_file_editing_tools_list(prompts) -> List[Dict[str, Any]]:
```

This function is called only once from `get_file_editing_tools()` at line 22. It adds no value -- the separation between `get_file_editing_tools` and `_get_file_editing_tools_list` serves no purpose since the caller is a 3-line function that just gets prompts and calls this. The `prompts` parameter is also untyped.

---

#### ISSUE TOOLS-002: Untyped `prompts` Parameter

- **Line**: 25
- **Category**: Type safety issues
- **Severity**: LOW

```python
def _get_file_editing_tools_list(prompts) -> List[Dict[str, Any]]:
```

The `prompts` parameter has no type hint. It should be typed as the `Prompts` class or a protocol.

---

#### ISSUE TOOLS-003: Tool Schema Dictionaries Instead of Typed Objects

- **Lines**: 28-114
- **Category**: Type safety issues (Any abuse)
- **Severity**: MEDIUM

All tool schemas are raw dictionaries. The return type `List[Dict[str, Any]]` provides no structural guarantee about the schema format. A `ToolSchema` dataclass or TypedDict would catch schema typos at development time.

---

### 7. args.py

**File**: `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/args.py`

#### ISSUE ARGS-001: Mutual Exclusion Bug for SSH Control Master Flags

- **Lines**: 210-220
- **Category**: Logic bug
- **Severity**: HIGH

```python
parser.add_argument(
    "--ssh-control-master",
    action="store_true",
    default=True,
    ...
)
parser.add_argument(
    "--ssh-no-control-master",
    action="store_true",
    dest="ssh_control_master",
    ...
)
```

Both `--ssh-control-master` and `--ssh-no-control-master` write to the same `dest="ssh_control_master"`. But `--ssh-control-master` defaults to `True` and uses `store_true`, so it is a no-op. Meanwhile `--ssh-no-control-master` also uses `store_true`, so specifying it sets the value to `True` -- the opposite of the intended behavior. This is a logic bug: `--ssh-no-control-master` should use `action="store_false"` to correctly disable the feature.

---

#### ISSUE ARGS-002: Unused Import `Path`

- **Line**: 11
- **Category**: Dead code / unused imports
- **Severity**: LOW

```python
from pathlib import Path
```

`Path` is imported but never used in the file.

---

#### ISSUE ARGS-003: Hardcoded Default Model Name

- **Line**: 33
- **Category**: Hardcoded values that should be constants/config
- **Severity**: LOW

```python
help="Specify the model to use (default: claude-sonnet-4-20250514)",
```

The default model name is hardcoded in a help string. It should be a constant or referenced from a configuration module so it only needs to be updated in one place.

---

### 8. di.py

**File**: `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/di.py`

#### ISSUE DI-001: Manual Dependency Wiring (No DI Container)

- **Lines**: 14-65
- **Category**: SOLID violations / tight coupling
- **Severity**: MEDIUM

The `create_coder()` function manually instantiates every dependency in the correct order with hardcoded constructor arguments. This is a "poor man's DI" pattern. While functional, it means:
1. Adding a new dependency to any collaborator requires changes to this file.
2. Constructor signature changes propagate here.
3. No validation that all required dependencies are provided.
4. The `**kwargs` passthrough at line 64 can silently pass invalid arguments to `Coder.__init__`.

---

#### ISSUE DI-002: No Type Annotations on `create_coder`

- **Lines**: 14-17
- **Category**: Type safety issues
- **Severity**: MEDIUM

```python
def create_coder(main_model=None, io=None, root=None, dry_run=False,
                 bash_enabled=True, bash_auto_confirm=False, bash_timeout=60,
                 ssh_enabled=False, ssh_config=None, ssh_auto_confirm=False,
                 **kwargs):
```

No type annotations on any parameter or return type. With 10 parameters, this function is difficult to use correctly without IDE assistance.

---

### 9. dump.py

**File**: `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/dump.py`

#### ISSUE DUMP-001: Stub Function Used as Debug Import

- **Lines**: 1-2
- **Category**: Dead code
- **Severity**: LOW

```python
def dump(*args):
    pass
```

This is a no-op stub. It is imported (with `# noqa: F401`) in `coder.py` (line 44) and `main.py` (line 27). The imports exist solely so developers can insert `dump()` calls during debugging. While this is a known pattern in some projects, the `# noqa: F401` suppressions mask a real unused import that linters would otherwise flag. This should either be removed or converted to a proper debug utility.

---

### 10. stream_handler.py

**File**: `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/stream_handler.py`

#### ISSUE STREAM-001: God Method `send()` Does Too Many Things

- **Lines**: 25-129
- **Category**: Functions that are too long / SRP violation
- **Severity**: HIGH

The `send()` method is 104 lines long and handles:
1. Token counting
2. Logging (debug, history)
3. UI state management (waiting, request)
4. API call execution
5. Exception handling with retry reporting
6. Stream completion detection
7. Token estimation fallback
8. Tool call extraction
9. Final response reporting

These are at least 4-5 distinct responsibilities crammed into one method.

---

#### ISSUE STREAM-002: Duplicated Token Counting Fallback Logic

- **Lines**: 78-79, 84-85, 90-91, 106-107
- **Category**: Copy-paste duplication
- **Severity**: MEDIUM

The same pattern appears 4 times:

```python
if received_tokens == 0 and coder.partial_response_content:
    received_tokens = model.token_count(coder.partial_response_content)
```

This is at lines 78-79, 84-85, 90-91, and 106-107. It should be extracted to a helper method.

---

#### ISSUE STREAM-003: Magic Number for Token Estimation

- **Lines**: 168, 176, 219
- **Category**: Hardcoded values
- **Severity**: LOW

```python
return received_chars // 4 if received_chars > 0 else 0
```

The "4 characters per token" heuristic is hardcoded and undocumented. This is a rough estimate that varies significantly by language and tokenizer. It should be a named constant with documentation about its approximation.

---

#### ISSUE STREAM-004: Direct `coder` Attribute Mutation

- **Lines**: 31-32, 159-160
- **Category**: SOLID violations / tight coupling
- **Severity**: HIGH

```python
coder.partial_response_content = ""
coder.partial_response_tool_call = []
...
coder.multi_response_content += delta.content
coder.partial_response_content = coder.multi_response_content
```

`StreamHandler` directly mutates attributes on the `coder` object. This creates tight coupling between `StreamHandler` and `Coder` -- the handler must know the exact attribute names and their expected types/values. This violates the principle that collaborators should communicate through well-defined interfaces.

---

#### ISSUE STREAM-005: Bare `except Exception` in `send()`

- **Lines**: 88-94
- **Category**: Missing or broken error handling
- **Severity**: MEDIUM

```python
except Exception as e:
    if received_tokens == 0 and coder.partial_response_content:
        received_tokens = model.token_count(coder.partial_response_content)
    self.io.llm_response(received_tokens)
    self.io.stream_error(str(e))
    raise
```

While the exception is re-raised, catching `Exception` is still overly broad. Specific exception types should be caught, or at minimum, `BaseException` subclasses like `KeyboardInterrupt` should be excluded.

---

#### ISSUE STREAM-006: `raise kbi` Instead of Plain `raise`

- **Line**: 87
- **Category**: Malpractices
- **Severity**: LOW

```python
except KeyboardInterrupt as kbi:
    ...
    raise kbi
```

Using `raise kbi` instead of bare `raise` unnecessarily re-raises the exception, which can interfere with traceback preservation in some Python versions. The idiomatic pattern is `raise` without the variable name.

---

#### ISSUE STREAM-007: `print()` Used Instead of `io` Layer

- **Line**: 192
- **Category**: Inconsistent patterns
- **Severity**: MEDIUM

```python
print(message.content)
```

In `show_send_output()`, `print()` is called directly instead of going through `self.io`. This bypasses any output formatting, color support, or logging that the `io` layer provides. The streaming path uses `Rich.Live` (through the `io` layer), but the non-streaming path uses bare `print()`.

---

#### ISSUE STREAM-008: `finally` Block Has Complex Logic

- **Lines**: 95-129
- **Category**: Functions that are too long
- **Severity**: MEDIUM

The `finally` block in `send()` is 34 lines long and contains conditional token counting, empty response detection, tool call extraction, and debug logging. This is too much logic for a `finally` block and makes the control flow hard to follow.

---

## Cross-File / Systemic Issues

### CROSS-001: Prompts Singleton Called Pervasively Without Consistency

**Files**: `slash_command_handler.py` (10 calls), `mcp.py` (2 calls), `tools.py` (1 call), `bash_executor.py` (1 call)

`Prompts.get()` is called as a service locator throughout the codebase. Some classes store it as `self.prompts` (e.g., `ToolProcessor` at `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/tool_processor.py` line 231, `InputOutput` at `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/io.py` line 103), while others call `Prompts.get()` ad-hoc within methods (e.g., `SlashCommandHandler`). This inconsistency means:
- Some code is coupled to the global singleton
- Some code has a local reference that could be injected differently
- No uniform pattern for accessing prompt strings

**Severity**: MEDIUM

---

### CROSS-002: Tool Schema Factory Function Duplication

**Files**: `command_executor.py` (lines 268-308), `bash_executor.py` (lines 79-146), `ssh_executor.py` (lines 109-205)

Eight tool schema factory functions are spread across three files, all following the same pattern of returning `dict` objects with `name`, `description`, and `input_schema` keys. These should be consolidated into `tools.py` or generated from a registry.

**Severity**: MEDIUM

---

### CROSS-003: `Dict[str, Any]` as Return Type Convention

**Files**: `command_executor.py` (line 110), `bash_executor.py` (line 57), `ssh_executor.py` (line 97), `tools.py` (lines 15, 25, 117)

Multiple methods return `Dict[str, Any]` or bare `dict` with implicit key contracts. This disables type checking at a critical interface boundary (tool schemas, command results). TypedDict or dataclasses would provide compile-time guarantees.

**Severity**: MEDIUM

---

### CROSS-004: No Input Validation on Tool Arguments

**Files**: `tool_processor.py`, `bash_executor.py`, `ssh_executor.py`

Tool call arguments from the LLM are used directly (e.g., file paths, commands, hosts) without validation schemas. The `arguments` dict is parsed from JSON and accessed with `.get()` with no schema validation. A malformed tool call could pass unexpected types (e.g., `timeout="sixty"` instead of `60`).

**Severity**: MEDIUM

---

### CROSS-005: `asyncio.run()` Called from Synchronous Code

**Files**: `tool_processor.py` (lines 319, 651)

`asyncio.run()` is called from synchronous methods (`initialize_mcp_tools`, `_execute_mcp_single`). This will fail if there is already a running event loop (e.g., if the application is ever used in an async context). It also creates a new event loop for each call, which is expensive.

**Severity**: HIGH

---

### CROSS-006: Unused `dump` Import

**Files**: `coder.py` (line 44), `main.py` (line 27)

Both files import `dump` from `aider.dump` with `# noqa: F401` suppression, but never call it. These are dead imports kept for developer convenience.

**Severity**: LOW

---

## Issue Summary Table

| ID | File | Lines | Severity | Category | Description |
|----|------|-------|----------|----------|-------------|
| BASH-001 | bash_executor.py | 74-76 | **CRITICAL** | Runtime crash | `search_history` infinite recursion |
| BASH-002 | bash_executor.py | 27-38 | **HIGH** | Security | `shell=True` with LLM-generated commands |
| BASH-003 | bash_executor.py | 50-56 | MEDIUM | Duplication | stdout/stderr combo duplicated in ssh_executor |
| BASH-004 | bash_executor.py | 67-68 | MEDIUM | Error handling | Broad `except Exception` |
| BASH-005 | bash_executor.py | 8 | LOW | Dead code | Unused `Optional` import |
| BASH-006 | bash_executor.py | 57-61 | MEDIUM | Type safety | Untyped dict return |
| BASH-007 | bash_executor.py | 81 | LOW | Anti-pattern | Late import without reason |
| CMD-001 | command_executor.py | 110-118 | MEDIUM | Type safety | `Dict[str, Any]` on abstract method |
| CMD-002 | command_executor.py | 71-84 | MEDIUM | Hardcoded | Incomplete dangerous patterns |
| CMD-003 | command_executor.py | 183 | LOW | Security | Case-insensitive regex on shell |
| CMD-004 | command_executor.py | 13 | LOW | Dead code | Unused `Path` import |
| CMD-005 | command_executor.py | 160-165 | MEDIUM | Anti-pattern | Truncation loses tail output |
| CMD-006 | command_executor.py | 268-308 | MEDIUM | SOLID | Schema factories not on class |
| SSH-001 | ssh_executor.py | 16-28 | MEDIUM | SOLID | Mutable config dataclass |
| SSH-002 | ssh_executor.py | 60 | LOW | Anti-pattern | Inline `import os` |
| SSH-003 | ssh_executor.py | 50-76 | **HIGH** | Security | No host input validation |
| SSH-004 | ssh_executor.py / tool_processor.py | 586-589 | MEDIUM | Performance | New executor per call |
| SSH-005 | ssh_executor.py | 27, 57-64 | MEDIUM | Error handling | ControlPath dir never created |
| SSH-006 | ssh_executor.py | 109-205 | MEDIUM | Duplication | Duplicated tool schema factories |
| SLASH-001 | slash_command_handler.py | 10 locations | MEDIUM | Performance | Excessive `Prompts.get()` calls |
| SLASH-002 | slash_command_handler.py | 54 | MEDIUM | Anti-pattern | `EOFError` for control flow |
| SLASH-003 | slash_command_handler.py | 86, 123 | LOW | Inconsistency | Hardcoded strings outside Prompts |
| SLASH-004 | slash_command_handler.py | 20, 44 | LOW | Type safety | Untyped `coder` parameter |
| SLASH-005 | slash_command_handler.py | 9 | LOW | Dead code | Single-use import (minor) |
| MCP-001 | mcp.py | 57-60 | MEDIUM | Error handling | Broad `except Exception` |
| MCP-002 | mcp.py | 68-69 | MEDIUM | Error handling | Swallowed exceptions in cleanup |
| MCP-003 | mcp.py | 72-135 | **HIGH** | Duplication | Copy-pasted parse functions |
| MCP-004 | mcp.py | 37, 40, 58, 69 | LOW | Inconsistency | `logging` vs `io` layer |
| MCP-005 | mcp.py | 26-69 | LOW | Type safety | No type annotations |
| MCP-006 | mcp.py | 45 | **HIGH** | Security | Full `os.environ` leaked to MCP |
| TOOLS-001 | tools.py | 25-114 | LOW | Dead code | Unnecessary wrapper function |
| TOOLS-002 | tools.py | 25 | LOW | Type safety | Untyped `prompts` parameter |
| TOOLS-003 | tools.py | 28-114 | MEDIUM | Type safety | Raw dict schemas |
| ARGS-001 | args.py | 210-220 | **HIGH** | Logic bug | SSH control master flag inverted |
| ARGS-002 | args.py | 11 | LOW | Dead code | Unused `Path` import |
| ARGS-003 | args.py | 33 | LOW | Hardcoded | Default model in help string |
| DI-001 | di.py | 14-65 | MEDIUM | SOLID | Manual wiring, no container |
| DI-002 | di.py | 14-17 | MEDIUM | Type safety | No type annotations on factory |
| DUMP-001 | dump.py | 1-2 | LOW | Dead code | Stub function |
| STREAM-001 | stream_handler.py | 25-129 | **HIGH** | SRP | 104-line god method |
| STREAM-002 | stream_handler.py | 78, 84, 90, 106 | MEDIUM | Duplication | Token counting fallback x4 |
| STREAM-003 | stream_handler.py | 168, 176, 219 | LOW | Hardcoded | Magic number `// 4` |
| STREAM-004 | stream_handler.py | 31-32, 159-160 | **HIGH** | Coupling | Direct coder attribute mutation |
| STREAM-005 | stream_handler.py | 88-94 | MEDIUM | Error handling | Broad `except Exception` |
| STREAM-006 | stream_handler.py | 87 | LOW | Anti-pattern | `raise kbi` vs `raise` |
| STREAM-007 | stream_handler.py | 192 | MEDIUM | Inconsistency | `print()` bypasses io layer |
| STREAM-008 | stream_handler.py | 95-129 | MEDIUM | Complexity | 34-line `finally` block |
| CROSS-001 | Multiple | -- | MEDIUM | Inconsistency | Prompts singleton usage varies |
| CROSS-002 | Multiple | -- | MEDIUM | Duplication | 8 tool schema factories across 3 files |
| CROSS-003 | Multiple | -- | MEDIUM | Type safety | `Dict[str, Any]` as interface |
| CROSS-004 | Multiple | -- | MEDIUM | Security | No tool argument validation |
| CROSS-005 | tool_processor.py | 319, 651 | **HIGH** | Error handling | `asyncio.run()` in sync context |
| CROSS-006 | coder.py, main.py | 44, 27 | LOW | Dead code | Unused `dump` imports |

---

## Severity Distribution

| Severity | Count |
|----------|-------|
| CRITICAL | 1 |
| HIGH | 7 |
| MEDIUM | 26 |
| LOW | 15 |

**Total issues identified**: 49 (including cross-cutting)

---

## Top 5 Priority Fixes

1. **BASH-001** (CRITICAL): Fix `BashExecutor.search_history()` infinite recursion immediately. This is a guaranteed runtime crash. The method at `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/bash_executor.py` lines 74-76 calls itself instead of delegating to the base class `search_history()`.

2. **MCP-006** (HIGH): Stop leaking `os.environ` to MCP server processes at `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/mcp.py` line 45. Pass only explicitly configured env vars.

3. **CROSS-005** (HIGH): Replace `asyncio.run()` calls at `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/tool_processor.py` lines 319 and 651 with proper async handling or a shared event loop to avoid failures in async contexts.

4. **ARGS-001** (HIGH): Fix the inverted `--ssh-no-control-master` flag logic at `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/args.py` lines 210-220. It currently uses `action="store_true"` when it should use `action="store_false"`.

5. **SSH-004** (MEDIUM): Cache `SSHExecutor` instances per host at `/home/dabajabaza/Nutstore/Work/Project/minimal_aider/aider/tool_processor.py` lines 586-589 to actually benefit from ControlMaster persistence.

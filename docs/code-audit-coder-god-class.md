# God Class Audit: `Coder` — `aider/coder.py`

**Date:** 2026-04-27
**Scope:** `aider/coder.py` (677 lines)

---

## Summary

The `Coder` class (72 methods, 18 properties, ~560 lines of body) is the central orchestrator of the application. After a first-pass decomposition extracted 4 collaborators (FileManager, MessageBuilder, ToolProcessor/AgentRuntime, StreamHandler, SlashCommandHandler), the Coder retains **18 property delegations** and **24 method pass-throughs** for backward compatibility. The class has transitioned from a "God Class" to a "Middle Man" anti-pattern — the real work happens in collaborators, but the old API surface is preserved via delegation.

---

## Class Structure

```
coder.py (677 lines)
├── UnknownEditFormat(ValueError)   ← exception
├── MissingAPIKeyError(ValueError)  ← exception
└── Coder                           ← God Class / Middle Man (72 methods)
```

### Collaborator Composition

```
Coder
├── self.io: InputOutput
├── self.main_model: Model
├── self.file_manager: FileManager         ← injected
├── self.message_builder: MessageBuilder   ← injected
├── self.tool_processor: ToolProcessor     ← injected
├── self.tool_runtime: ToolRuntime         ← injected
├── self.stream_handler: StreamHandler     ← injected
├── self.slash_command_handler             ← injected
├── self.runtime: AgentRuntime             ← constructed in __init__
└── self._state: AgentSessionState         ← constructed in __init__
```

---

## Method Category Breakdown

| Category | Count | Description |
|----------|-------|-------------|
| True domain logic | 5 | `__init__`, `run()`, `run_stream()`, `run_shell_commands()`, `keyboard_interrupt()` |
| Property delegation (state) | 8 | cur_messages, done_messages, partial_response_content, etc. → AgentSessionState |
| Property delegation (FileManager) | 6 | root, abs_fnames, abs_read_only_fnames, allowed_fnames, fence, fences |
| Property delegation (ToolRuntime) | 3 | num_tool_calls, max_tool_calls, mcp_tools |
| Property delegation (chained) | 1 | backup_manager → tool_runtime.edit_applier.backup_manager |
| Method passthrough (FileManager) | 9 | abs_root_path, get_rel_fname, get_abs_fnames_content, choose_fence, get_files_content, get_read_only_files_content, get_images_message, get_inchat_relative_files, get_all_relative_files, get_all_abs_files |
| Method passthrough (MessageBuilder) | 3 | get_readonly_files_messages, get_chat_files_messages, format_chat_chunks |
| Method passthrough (AgentRuntime) | 4 | format_messages, send_message, process_tool_calls, add_assistant_reply_to_cur_messages, get_multi_response_content_in_progress |
| Method passthrough (StreamHandler) | 3 | send, show_send_output_stream, show_send_output |
| Method passthrough (SlashCommandHandler) | 5 | get_input, _handle_slash_command, _cmd_add, _cmd_drop, _cmd_files, _cmd_help |
| Non-delegating methods | 4 | check_tokens, show_exhausted_error, move_back_cur_messages, initialize_mcp_tools |

**42 out of 72 methods (58%) are pure delegation or pass-through.**

---

## Property/Method Delegation Map

### FileManager delegation (15 access paths)

```python
# 6 properties
@property root                   → self.file_manager.root
@property abs_fnames             → self.file_manager.abs_fnames
@property abs_read_only_fnames   → self.file_manager.abs_read_only_fnames
@property allowed_fnames         → self.file_manager.allowed_fnames
@property fence                  → self.file_manager.fence
@property fences                 → self.file_manager.fences

# 9 methods
abs_root_path()                  → self.file_manager.abs_root_path()
get_rel_fname()                  → self.file_manager.get_rel_fname()
get_abs_fnames_content()         → self.file_manager.get_abs_fnames_content()
choose_fence()                   → self.file_manager.choose_fence()
get_files_content()              → self.file_manager.get_files_content()
get_read_only_files_content()    → self.file_manager.get_read_only_files_content()
get_images_message()             → self.file_manager.get_images_message()
get_inchat_relative_files()      → self.file_manager.get_inchat_relative_files()
get_all_relative_files()         → self.file_manager.get_all_relative_files()
get_all_abs_files()              → self.file_manager.get_all_abs_files()
```

### AgentSessionState delegation (8 access paths)

```python
@property cur_messages            → self._state.cur_messages
@property done_messages           → self._state.done_messages
@property partial_response_content→ self._state.partial_response_content
@property partial_response_tool_call → self._state.partial_response_tool_call
@property multi_response_content  → self._state.multi_response_content
@property aider_edited_files      → self._state.aider_edited_files
@property state                   → self._state
```

### ToolRuntime delegation (3 access paths)

```python
@property num_tool_calls          → self.tool_runtime.num_tool_calls
@property max_tool_calls          → self.tool_runtime.max_tool_calls
@property mcp_tools               → self.tool_runtime.mcp_tools
```

### Chained delegation (1 access path)

```python
@property backup_manager          → self.tool_runtime.edit_applier.backup_manager
```

This crosses **two** abstraction boundaries (Coder → ToolRuntime → EditApplier → BackupManager).

---

## Who Calls What

### Production code that accesses Coder properties (non-Coder files)

| Caller file | Properties/methods accessed |
|-------------|---------------------------|
| `agent_runtime.py` | `coder.abs_fnames`, `coder.abs_read_only_fnames`, `coder.cur_messages`, `coder.done_messages`, `coder.aider_edited_files`, `coder.main_model`, `coder.io`, `coder.partial_response_content`, etc. |
| `tool_runtime.py` | `coder.abs_fnames`, `coder.abs_read_only_fnames`, `coder.main_model`, `coder.io`, `coder.file_manager`, `coder.allowed_fnames`, `coder.dry_run`, `coder.functions`, `coder.mcp_servers` |
| `stream_handler.py` | `coder.cur_messages`, `coder.partial_response_content`, `coder.io`, `coder.main_model`, `coder.done_messages` |
| `message_builder.py` | `coder.abs_fnames`, `coder.abs_read_only_fnames`, `coder.file_manager` |
| `slash_command_handler.py` | `coder.file_manager`, `coder.io`, `coder.main_model`, `coder.cur_messages`, `coder.done_messages` |
| `main.py` | `coder.run()` |

### Test code

22+ test files access Coder properties, primarily:
- `coder.abs_fnames` (most common — used to verify file tracking)
- `coder.fence` / `coder.fences` (fence tests)
- `coder.allowed_fnames` (permission tests)
- `coder.backup_manager` (undo tests)
- `coder.abs_read_only_fnames` (read-only file tests)

---

## Specific Problems

### 1. Middle Man Anti-Pattern

Coder is now primarily a facade over FileManager, MessageBuilder, AgentRuntime, ToolRuntime, StreamHandler, and SlashCommandHandler. The method bodies look like:

```python
def abs_root_path(self, path):
    return self.file_manager.abs_root_path(path)
```

58% of methods are pure delegation. Each delegation exists solely because some caller uses `coder.X` instead of `coder.file_manager.X`.

### 2. AgentRuntime Direct Calls vs Coder Delegation Confusion

`agent_runtime.py` references `coder` extensively:
- `coder.abs_fnames`, `coder.cur_messages`, `coder.done_messages`, `coder.aider_edited_files`
- `coder.main_model`, `coder.io`, `coder.partial_response_content`
- `coder.file_manager` (bypassing Coder's own delegation!)
- `coder.message_builder` (bypassing own delegation)

The AgentRuntime accesses Coder both through its delegated properties AND directly through its collaborators. There's no consistent access pattern — sometimes it goes through Coder, sometimes it reaches into the collaborator directly.

### 3. 72 Methods is Incomprehensible

Even without counting the delegations, 72 methods on one class makes it hard to:
- Find where a specific behavior lives
- Understand initialization order
- Know which methods are "real" vs. boilerplate

### 4. `__init__` is 164 lines

The constructor (lines 128-289) does:
- Attribute assignment (8 collaborators, 15+ config params)
- State initialization (AgentSessionState, AgentRuntime construction)
- File setup (allowed_fnames iteration, path resolution, file creation)
- Read-only file setup
- MCP initialization
- JSON schema validation

This is multiple initialization phases compressed into one method.

### 5. `Coder.create()` vs `__init__` vs `di.create_coder()` — Three Entry Points

```python
Coder.create()         # Factory method (lines 62-126)
Coder.__init__()       # Constructor (lines 128-289)
di.create_coder()      # DI factory function in di.py (called by Coder.create)
```

`Coder.create()` calls `di.create_coder()` which calls `Coder.__init__()`. There are three layers of construction for one object. `Coder.create()` adds special `from_coder` logic on top that isn't in `di.create_coder()`.

### 6. Dry Run Implementation is Fragile

```python
@property
def dry_run(self):
    return self._dry_run

@dry_run.setter
def dry_run(self, value):
    self._dry_run = value
```

`_dry_run` is a Coder-level attribute but `tool_runtime.py` checks `coder.dry_run` directly. If ToolRuntime had its own `dry_run` flag, the delegation would be unnecessary.

### 7. `run_shell_commands()` Creates a BashExecutor Ad-Hoc

```python
executor = BashExecutor(self.io, root=str(self.root), require_confirmation=False)
```

The method creates its own `BashExecutor` instance inline rather than using one injected through the DI system. This bypasses the dependency injection architecture.

### 8. Chained Delegation: `backup_manager`

```python
@property
def backup_manager(self):
    return self.tool_runtime.edit_applier.backup_manager
```

This crosses Coder → ToolRuntime → EditApplier → BackupManager. If EditApplier were ever made optional or swapped, this chain silently breaks.

---

## Caller Impact Analysis

### If Coder were removed, what needs to change?

| Collaborator | Callers that would need updating |
|-------------|----------------------------------|
| FileManager | agent_runtime.py, tool_runtime.py, message_builder.py, slash_command_handler.py, stream_handler.py, 22+ test files |
| AgentSessionState | agent_runtime.py, tool_runtime.py, stream_handler.py |
| MessageBuilder | agent_runtime.py |
| ToolRuntime | agent_runtime.py |
| StreamHandler | agent_runtime.py |
| SlashCommandHandler | main.py |

The primary blocker to removing Coder's delegation layer is **test code** that uses `coder.abs_fnames`, `coder.fence`, `coder.allowed_fnames`, etc. directly. There are 40+ such references across 10+ test files.

---

## Severity Assessment

| Problem | Severity | Effort |
|---------|----------|--------|
| 42/72 methods are pure delegation | LOW (working, deferred) | Medium |
| Inconsistent access patterns (AgentRuntime) | LOW | Medium |
| 164-line `__init__` | LOW | Medium |
| Triple-layered construction (`create` → `di` → `__init__`) | LOW | Medium |
| `backup_manager` chained delegation | LOW | Low |
| `run_shell_commands` ad-hoc BashExecutor | LOW | Low |

---

## Proposed Target State

### Phase 1: Kill the delegations (low risk)

Remove all 18 property delegations and 24 method pass-throughs from Coder. Update callers to access collaborators directly:

```python
# Before
coder.abs_fnames
coder.fence
coder.get_rel_fname(path)

# After
coder.file_manager.abs_fnames
coder.file_manager.fence
coder.file_manager.get_rel_fname(path)
```

This would reduce Coder from 72 to ~30 methods.

### Phase 2: Flatten construction (medium risk)

Consolidate `Coder.create()` and `di.create_coder()` into one factory. The `from_coder` logic can move into the DI layer or a dedicated `CoderFactory`.

### Phase 3: Extract remaining domain logic (low risk)

The remaining ~10 non-delegating methods (`run_shell_commands`, `check_tokens`, `show_exhausted_error`, `move_back_cur_messages`, `initialize_mcp_tools`, `keyboard_interrupt`) can move to dedicated collaborators:

```
Coder (~30 remaining methods after Phase 1)
├── run(), run_stream()           ← keep (main loop entry points)
├── ShellCommandRunner            ← extract run_shell_commands()
├── TokenLimitChecker             ← extract check_tokens(), show_exhausted_error()
└── MessageHistoryManager         ← extract move_back_cur_messages()
```

### Phase 4: Target architecture (~15 methods)

```python
class Coder:
    """Thin orchestrator — all work delegated to collaborators."""

    def __init__(self, model, io, file_manager, message_builder,
                 agent_runtime, stream_handler, slash_handler,
                 shell_runner, token_checker, history_manager):
        self.model = model
        self.io = io
        self.file_manager = file_manager
        self.agent_runtime = agent_runtime
        # ... direct collaborator access, no delegation

    def run(self, with_message=None):
        # Main loop — the only "real" method
        ...

    def run_stream(self, user_message):
        # Streaming entry point
        ...

    # No delegations. Callers access self.file_manager.X directly.
```

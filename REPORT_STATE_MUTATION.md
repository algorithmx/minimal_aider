# Report: Pervasive State Mutation and Temporal Coupling

**Date:** 2025-04-05  
**Updated:** 2026-04-05 — verification pass, corrections, architecture proposal added  
**Scope:** `aider/` package — focus on `coder.py`, `agentic_loop.py`, `stream_handler.py`, `tool_processor.py`, `edit_applier.py`, `slash_command_handler.py`  
**Severity:** Critical — this is the most structurally significant issue in the codebase

---

## 1. The Problem in One Sentence

Collaborators that were extracted from `Coder` to improve separation of concerns still communicate by **directly mutating shared mutable state** on the `Coder` object and on collections passed by reference, instead of communicating through return values and explicit data flow.

This means the decomposition changed the *physical location* of the code but did not change the *coupling model*: collaborators are still entangled through invisible, unordered writes to the same object graph.

---

## 2. Coder as a Shared Mutable State Bag

`Coder.__init__` initializes **35 mutable instance variables**. They fall into four categories:

### 2.1 Agentic Loop Streaming State (written by StreamHandler, read by AgenticLoop)

| Variable | Initialized | Written by | Read by |
|----------|-------------|-----------|---------|
| `partial_response_content` | `""` | StreamHandler:27,82,99 | AgenticLoop:115, Coder:548 |
| `partial_response_tool_call` | `[]` | StreamHandler:28,86,114 | AgenticLoop:138 |
| `multi_response_content` | `""` | StreamHandler:81, AgenticLoop:50,99,116 | AgenticLoop:82,99,115 |

### 2.2 Conversation State (written by AgenticLoop, Coder, ToolProcessor)

| Variable | Initialized | Written by | Read by |
|----------|-------------|-----------|---------|
| `cur_messages` | `[]` | AgenticLoop:33,129,131,163, Coder:552,556 | MessageBuilder, Coder:439 |
| `done_messages` | `[]` | Coder:558,559 | MessageBuilder, Coder:439 |
| `aider_edited_files` | `set()` | ToolProcessor:168 | AgenticLoop:177, Coder:479 |

### 2.3 Counters (written by AgenticLoop, read by AgenticLoop)

| Variable | Initialized | Written by | Read by |
|----------|-------------|-----------|---------|
| `num_exhausted_context_windows` | `0` | AgenticLoop:123 | (never read) |
| `num_tool_calls` | via ToolProcessor | AgenticLoop:144,153 | AgenticLoop:141 |

### 2.4 Dead / Unused Mutable State (initialized but never meaningfully read or written)

`num_malformed_responses`, `num_reflections`, `max_reflections`, `num_tool_calls_default`, `max_tool_calls_default`, `yield_stream`, `edit_format`, `cache_warming_thread`, `chat_language`, `message_tokens_sent`, `message_tokens_received`, `message_cost`, `last_aider_commit_hash`

That is **13 dead fields** — 37% of all mutable state.

---

## 3. Mutation Catalog: Every External Write to Coder State

### 3.1 AgenticLoop Directly Mutates Coder (`agentic_loop.py`)

`AgenticLoop.run(self, coder, inp)` receives the full `Coder` object and performs these mutations:

```
Line  33:  coder.cur_messages += [{"role": "user", "content": inp}]
Line  50:  coder.multi_response_content = ""
Line  99:  coder.multi_response_content = coder.get_multi_response_content_in_progress()
Line 102:  messages[-1]["content"] = coder.multi_response_content   (mutates messages list item)
Line 115:  coder.partial_response_content = coder.get_multi_response_content_in_progress(True)
Line 116:  coder.multi_response_content = ""
Line 123:  coder.num_exhausted_context_windows += 1
Line 129:  coder.cur_messages[-1]["content"] += "\n" + ...          (in-place string mutation)
Line 131:  coder.cur_messages += [...]
Line 144:  coder.num_tool_calls = 0
Line 153:  coder.num_tool_calls = 0
Line 163:  coder.cur_messages.append({...})
```

**Total: 12 distinct mutation sites.** AgenticLoop acts as a "surrogate owner" of Coder's conversation state and streaming accumulators.

### 3.2 StreamHandler Directly Mutates Coder (`stream_handler.py`)

`StreamHandler.send(self, coder, messages, ...)` and `show_send_output_stream(self, coder, ...)` receive the full `Coder` object:

```
Line  27:  coder.partial_response_content = ""
Line  28:  coder.partial_response_tool_call = []
Line  81:  coder.multi_response_content += delta.content
Line  82:  coder.partial_response_content = coder.multi_response_content
Line  86:  coder.partial_response_tool_call.append(chunk)
Line  99:  coder.partial_response_content = message.content
Line 114:  coder.partial_response_tool_call = [AdapterStreamChunk(...)]
```

**Total: 7 distinct mutation sites.** StreamHandler is the sole writer of streaming content but has no ownership — it writes directly into Coder's fields.

### 3.3 ToolProcessor Mutates Caller-Owned Collections (`tool_processor.py`)

`ToolProcessor.process_tool_calls(self, tool_call_response, cur_messages, aider_edited_files)` receives `cur_messages` (list) and `aider_edited_files` (set) **by reference** and mutates them in-place:

```
cur_messages mutations:
  Line 132:  cur_messages.append(assistant_msg)         # read_file path
  Line 135:  cur_messages.append(result)                # read_file result
  Line 161:  cur_messages.append(assistant_msg)         # file editing path
  Line 165:  cur_messages.append(result)                # file editing result
  Line 240:  cur_messages.append(...)                   # MCP path
  Line 243:  cur_messages.append(tool_response)         # MCP result

aider_edited_files mutations:
  Line 168:  aider_edited_files.update(edited)          # after file editing

FileManager state mutations:
  Line 207:  self.file_manager.abs_fnames.add(abs_path) # read_file adds to context
  Line 382:  self.file_manager.abs_fnames.add(abs_path) # create_file adds to tracking
```

**Total: 9 in-place mutations** on 3 different shared objects. The caller (Coder via AgenticLoop) passes these collections and ToolProcessor silently extends them. From the caller's perspective, the function returns a boolean — all effects are invisible side channels.

### 3.4 SlashCommandHandler Mutates FileManager (`slash_command_handler.py`)

```
Line  98:  self.file_manager.allowed_fnames.add(abs_path)   # /add command
Line 101:  self.file_manager.abs_fnames.add(abs_path)       # /add command
Line 126:  self.file_manager.abs_fnames.discard(abs_path)   # /drop command
```

**Total: 3 mutations.** SlashCommandHandler bypasses Coder entirely and writes directly to FileManager's sets.

### 3.5 EditApplier Mutates FileManager (`edit_applier.py`)

```
Line 111:  self.file_manager.abs_fnames.add(abs_path)       # after new file creation
```

**Total: 1 mutation.** When a SEARCH/REPLACE block creates a new file, EditApplier adds it to FileManager's active set.

---

## 4. The Mutation Flow Diagram

This diagram shows which collaborators write to which shared state. An arrow from A to B means "A writes to B's state":

```
                    ┌──────────────────────────┐
                    │        Coder             │
                    │  (shared mutable state)  │
                    │                          │
                    │  cur_messages            │◄──── AgenticLoop (12 writes)
                    │  done_messages           │◄──── Coder.move_back_cur_messages
                    │  partial_response_content│◄──── StreamHandler (3 writes)
                    │  partial_response_tool   │◄──── StreamHandler (3 writes)
                    │  multi_response_content  │◄──── StreamHandler (1 write)
                    │                          │      AgenticLoop (3 writes)
                    │  num_tool_calls          │◄──── AgenticLoop (2 writes)
                    │  num_exhausted_context   │◄──── AgenticLoop (1 write)
                    │  aider_edited_files      │◄──── ToolProcessor (1 write via ref)
                    └──────────┬───────────────┘
                               │ owns
                    ┌──────────▼───────────────┐
                    │      FileManager         │
                    │  abs_fnames              │◄──── ToolProcessor (2 writes)
                    │  allowed_fnames          │◄──── SlashCommandHandler (1 write)
                    │  abs_read_only_fnames    │◄──── SlashCommandHandler via Coder init
                    └─────────────────────────┘
                               ▲
                               │
                    ┌──────────┴───────────────┐
                    │      EditApplier         │──► file_manager.abs_fnames (1 write)
                    └──────────────────────────┘
```

The `Coder` object is the central mutable hub. Five different collaborators write to its fields or to objects it owns, with no coordination mechanism, no event system, and no explicit contracts about who owns what state.

---

## 5. Temporal Coupling: Ordering Dependencies

Temporal coupling means "operations must happen in a specific order, but the code gives no visible indication of this requirement." Here are the critical orderings:

### 5.1 The Send-Receive-Capture Sequence

```
Step 1 (agentic_loop.py:50):    coder.multi_response_content = ""        # MUST reset
Step 2 (agentic_loop.py:60):    yield from coder.send(messages)          # StreamHandler accumulates into it
Step 3 (agentic_loop.py:115):   coder.partial_response_content = ...     # MUST capture after send
Step 4 (agentic_loop.py:116):   coder.multi_response_content = ""        # MUST reset after capture
Step 5 (agentic_loop.py:119):   coder.add_assistant_reply_to_cur_messages()  # MUST read partial_response_content
```

**If any step is reordered, the program silently breaks:**
- Steps 1 and 2 swapped: previous response content appends to new response.
- Steps 3 and 4 swapped: `partial_response_content` is always empty.
- Steps 4 and 5 swapped: `add_assistant_reply_to_cur_messages()` reads stale content.

### 5.2 The Tool-Call Check-Before-Process Sequence

```
Step 1 (agentic_loop.py:141):  if coder.num_tool_calls >= coder.max_tool_calls  # MUST check before process
Step 2 (agentic_loop.py:146):  coder.process_tool_calls(...)                    # increments num_tool_calls
Step 3 (agentic_loop.py:153):  coder.num_tool_calls = 0                         # MUST reset after loop ends
```

**If steps are reordered:** The limit check becomes off-by-one, or the counter is never reset, or it's reset before the loop has a chance to check it.

### 5.3 The User-Message-Before-Format Sequence

```
Step 1 (agentic_loop.py:33):  coder.cur_messages += [{"role": "user", ...}]  # MUST append first
Step 2 (agentic_loop.py:39):  chunks = coder.format_messages()               # reads cur_messages
```

**If swapped:** The LLM never sees the user's input message.

### 5.4 The Interrupt-Detection Sequence

```
Step 1 (agentic_loop.py:115):  coder.partial_response_content = ...     # captures partial stream
Step 2 (agentic_loop.py:119):  coder.add_assistant_reply_to_cur_messages()  # appends to cur_messages
Step 3 (agentic_loop.py:126):  if interrupted:                           # checks flag set during send
Step 4 (agentic_loop.py:129):  coder.cur_messages[-1]["content"] += ... # mutates LAST message
```

**If step 2 runs after step 4:** The interrupt handler mutates what it thinks is the user message, but `add_assistant_reply_to_cur_messages` has already appended, so `cur_messages[-1]` is the assistant message — not the user message. The code is correct *only because* step 2 happens before step 3-4 when `interrupted=True`, but this relies on the `return` at line 135 preventing step 2 from executing.

### 5.5 The MCP Bidirectional Sync

```python
# coder.py:483-487
def initialize_mcp_tools(self):
    self.tool_processor.initialize_mcp_tools(self.mcp_servers)  # sets tool_processor.mcp_tools
    self.mcp_tools = self.tool_processor.mcp_tools              # reads it back to Coder

# coder.py:323-325 (the setter)
@mcp_tools.setter
def mcp_tools(self, value):
    self.tool_processor.mcp_tools = value   # writes it back to tool_processor!
```

This creates a circular write: `tool_processor.mcp_tools = X` → `coder.mcp_tools = X` → `tool_processor.mcp_tools = X`. It works by accident because the value is idempotent, but the circular delegation is fragile.

---

## 6. The `dry_run` Sync Bug

The `dry_run` property on Coder was **intended** to sync to collaborators but does not:

```python
# coder.py:299-301 — the setter
@dry_run.setter
def dry_run(self, value):
    self._dry_run = value          # ← only sets local field
    # MISSING: self.edit_applier.dry_run = value  (was present in __init__ line 218)
```

Compare with the `num_tool_calls` setter which correctly delegates:

```python
# coder.py:307-309
@num_tool_calls.setter
def num_tool_calls(self, value):
    self.tool_processor.num_tool_calls = value   # ← correctly delegates
```

The `dry_run` setter **does not propagate** to `edit_applier` or `tool_processor`. If any code sets `coder.dry_run = True` after construction (e.g., a test, a slash command), the edit applier would still perform real writes. This is a latent bug caused by the state-sync pattern being applied inconsistently.

---

## 6.1 Verification Note: `dry_run` Bug Correction (2026-04-05)

The original report states the missing sync is to `edit_applier.dry_run`. This is slightly imprecise: `EditApplier` **does not have a `dry_run` field at all** — its `__init__` takes only `(backup_manager, io, linter)`. The actual broken sync is to `tool_processor.dry_run`:

```python
# coder.py:299-301 — the setter
@dry_run.setter
def dry_run(self, value):
    self._dry_run = value
    # MISSING: self.tool_processor.dry_run = value
```

`ToolProcessor.__init__` receives `dry_run` as a constructor argument and stores it as `self.dry_run` (tool_processor.py:32). It is read at tool_processor.py:395:

```python
if edited and not self.dry_run:
    self.edit_applier._lint_edited_files(edited)
```

So if `coder.dry_run = True` is set post-construction, linting still runs on edited files. Worse, any future code that checks `self.dry_run` in ToolProcessor to skip real writes would be silently bypassed. The fix is one line in the setter:

```python
@dry_run.setter
def dry_run(self, value):
    self._dry_run = value
    self.tool_processor.dry_run = value  # ADD THIS
```

---

## 7. The Shared-Reference Mutation Problem

When `AgenticLoop` calls `coder.process_tool_calls(tool_call_response)`, Coder's method delegates to:

```python
# coder.py:478-481
def process_tool_calls(self, tool_call_response):
    return self.tool_processor.process_tool_calls(
        tool_call_response, self.cur_messages, self.aider_edited_files
    )
```

This passes `self.cur_messages` and `self.aider_edited_files` by reference. `ToolProcessor.process_tool_calls()` mutates both in-place — appending to `cur_messages` and adding to `aider_edited_files`.

The caller (`AgenticLoop`) has no way to know from the function signature that these collections were modified. The return value is a boolean (`True` if tool calls were processed). The actual data effects are invisible:

```python
# agentic_loop.py:146 — what this looks like
elif coder.process_tool_calls(tool_call_response):
    continue   # ← appears to just check a boolean

# What actually happened:
# - cur_messages had 2-6 new messages appended
# - aider_edited_files had files added
# - file_manager.abs_fnames may have been mutated
# - num_tool_calls was incremented
```

---

## 8. Why This Matters: Failure Modes

### 8.1 The "Stale Reference" Failure

If two pieces of code both hold references to the same mutable collection and one replaces it via a property setter:

```python
# Something caches the set
my_fnames = coder.abs_fnames    # gets file_manager.abs_fnames

# Later, a property setter replaces the entire set object
coder.abs_fnames = new_set      # file_manager.abs_fnames = new_set

# Now my_fnames points to the OLD, stale set
```

The property setters for `abs_fnames`, `abs_read_only_fnames`, and `allowed_fnames` (coder.py:342-360) **replace the set object** rather than mutating in place. Any code caching a reference to the old set becomes stale.

### 8.2 The "Ordering Regression" Failure

Since temporal ordering is implicit, any refactoring that moves code "obviously" could break things. For example, a developer might think "I'll move the reset of `multi_response_content` into a helper method" — but if the helper is called at the wrong point in the sequence, streaming breaks silently.

### 8.3 The "Missing Sync" Failure

The `dry_run` bug (section 6) is one instance. The same pattern could recur for any new state that needs to be synced across collaborators. Every new cross-collaborator state variable requires:
1. A field on Coder
2. A property getter/setter that syncs
3. Remembering to update the setter when new collaborators need the state

There is no mechanism to enforce or detect missing syncs.

---

## 9. Root Cause Analysis

The root cause is architectural: **collaborators were physically extracted from Coder but still share the same mutation model.**

In the original God Class design, all state lived in one object and all mutations were in one class — temporal coupling existed but was *local*. The decomposition moved code into separate classes but did not change the communication model:

| Before Decomposition | After Decomposition |
|---------------------|-------------------|
| All mutations in `Coder` methods | Same mutations, now in 5 separate classes |
| State is local — easy to trace | State is remote — must follow `coder.X =` across files |
| Ordering visible in one file | Ordering scattered across 3+ files |
| One class to understand | 5 classes + their invisible cross-dependencies |

The decomposition made the coupling *harder to see* without reducing it. The collaborators are not truly independent — they are "Coder's hands" that operate on Coder's state at Coder's behest.

---

## 10. Complete Mutation Inventory

Summary of all external mutation sites:

| Collaborator | File | Mutations on Coder | Mutations on FileManager | Mutations on Caller-Owned Collections |
|---|---|---|---|---|
| AgenticLoop | agentic_loop.py | 12 | 0 | 0 |
| StreamHandler | stream_handler.py | 7 | 0 | 0 |
| ToolProcessor | tool_processor.py | 0 | 2 | 9 |
| SlashCommandHandler | slash_command_handler.py | 0 | 3 | 0 |
| EditApplier | edit_applier.py | 0 | 1 | 0 |
| **Total** | | **19** | **6** | **9** |

**34 total external mutation sites** where a collaborator writes to state it does not own.

---

## 11. Recommendations

### 11.1 AgenticLoop Should Return Results, Not Mutate

```python
# Instead of:
def run(self, coder, inp):
    coder.cur_messages += [{"role": "user", "content": inp}]
    ...
    coder.partial_response_content = ...

# Should be:
@dataclass
class LoopResult:
    user_message: dict
    assistant_message: dict
    tool_call_messages: list[dict]
    edited_files: set[str]
    exhausted: bool

def run(self, coder, inp) -> LoopResult:
    ...
    return LoopResult(...)
```

### 11.2 StreamHandler Should Yield Content, Not Write to Coder

```python
# Instead of:
def show_send_output_stream(self, coder, completion):
    ...
    coder.multi_response_content += delta.content

# Should be:
@dataclass
class StreamEvent:
    content_delta: str | None
    tool_call_chunk: dict | None
    finish_reason: str | None

def show_send_output_stream(self, completion) -> Iterator[StreamEvent]:
    ...
    yield StreamEvent(content_delta=delta.content, ...)
```

### 11.3 ToolProcessor Should Return New Messages, Not Mutate In-Place

```python
# Instead of:
def process_tool_calls(self, tool_call_response, cur_messages, aider_edited_files):
    cur_messages.append(...)        # mutates caller's list
    aider_edited_files.update(...)  # mutates caller's set

# Should be:
@dataclass
class ToolResult:
    new_messages: list[dict]
    edited_files: set[str]
    had_tool_calls: bool

def process_tool_calls(self, tool_call_response) -> ToolResult:
    new_messages = [...]
    edited = set()
    return ToolResult(new_messages, edited, True)
```

### 11.4 Eliminate Coder's Streaming Accumulator Fields

`partial_response_content`, `partial_response_tool_call`, and `multi_response_content` should not exist on Coder at all. They are artifacts of the streaming send/receive cycle and should be local variables in the agentic loop or encapsulated in a `ResponseAccumulator` object.

### 11.5 FileManager Mutations Should Go Through FileManager

Both `ToolProcessor` and `SlashCommandHandler` directly mutate `file_manager.abs_fnames.add(...)`. These should be methods on FileManager:

```python
class FileManager:
    def add_to_context(self, path: str) -> bool: ...
    def remove_from_context(self, path: str) -> bool: ...
    def add_allowed(self, path: str) -> None: ...
```

This gives FileManager control over its own invariants and provides a single point of change.

---

## Appendix A: Coder Mutable State — Complete Inventory

| Field | Category | Used | Written By |
|---|---|---|---|
| `cur_messages` | Conversation | Yes | AgenticLoop, Coder |
| `done_messages` | Conversation | Yes | Coder |
| `aider_edited_files` | Conversation | Yes | ToolProcessor (by ref) |
| `partial_response_content` | Streaming | Yes | StreamHandler, AgenticLoop |
| `partial_response_tool_call` | Streaming | Yes | StreamHandler |
| `multi_response_content` | Streaming | Yes | StreamHandler, AgenticLoop |
| `_dry_run` | Config | Yes | Coder (setter broken) |
| `stream` | Config | Yes | (never written after init) |
| `add_cache_headers` | Config | Yes | (never written after init) |
| `total_cost` | Metrics | No | (never written after init) |
| `total_tokens_sent` | Metrics | No | (never written after init) |
| `total_tokens_received` | Metrics | No | (never written after init) |
| `message_tokens_sent` | Metrics | No | (never written after init) |
| `message_tokens_received` | Metrics | No | (never written after init) |
| `message_cost` | Metrics | No | (never written after init) |
| `num_exhausted_context_windows` | Counter | No* | AgenticLoop |
| `num_malformed_responses` | Counter | No | (never written) |
| `num_reflections` | Counter | No | (never written) |
| `max_reflections` | Counter | No | (never written) |
| `num_tool_calls_default` | Counter | No | (never written) |
| `max_tool_calls_default` | Counter | No | (never written) |
| `last_keyboard_interrupt` | State | Yes | Coder |
| `functions` | Config | Yes | (never written after init) |
| `mcp_servers` | Config | Yes | (never written after init) |
| `ignore_mentions` | Config | Yes | (never written after init) |
| `original_kwargs` | Config | Yes | Coder.create |
| `last_aider_commit_hash` | Dead | No | (never written) |
| `edit_format` | Dead | No | (never written to real value) |
| `yield_stream` | Dead | No | (never written after init) |
| `temperature` | Dead | No | (never written after init) |
| `cache_warming_thread` | Dead | No | (never written after init) |
| `chat_language` | Dead | No | (never written after init) |
| `num_cache_warming_pings` | Dead | No | (never written after init) |

**13 of 35 fields (37%) are dead** — initialized but never meaningfully read or written after construction.

*`num_exhausted_context_windows` is incremented but never read by any code.

---

## Appendix B: Temporal Coupling — Full Sequence Map

The agentic loop's inner cycle has this exact required ordering. Each step depends on state set by the previous step:

```
 1. coder.cur_messages += [user_msg]          ← Append user input FIRST
 2. chunks = coder.format_messages()           ← Build messages INCLUDING step 1
 3. coder.check_tokens(messages)               ← Check tokens from step 2
 4. coder.multi_response_content = ""          ← Reset accumulator BEFORE send
 5. yield from coder.send(messages)            ← StreamHandler resets partial_response_*
                                                  StreamHandler accumulates multi_response_content
                                                  StreamHandler accumulates partial_response_tool_call
 6. coder.partial_response_content = capture()  ← MUST be AFTER step 5 finishes
 7. coder.multi_response_content = ""          ← MUST be AFTER step 6
 8. coder.add_assistant_reply_to_cur_messages() ← MUST be AFTER step 6
 9. tool_call_response = build(...)            ← MUST be AFTER step 5
10. if coder.num_tool_calls >= max: ...        ← MUST be BEFORE step 11
11. coder.process_tool_calls(response)          ← Increments num_tool_calls, mutates cur_messages
12. coder.num_tool_calls = 0                   ← MUST be AFTER loop decides to exit
13. coder.apply_updates()                       ← Fallback SEARCH/REPLACE, reads partial_response_content
14. coder.move_back_cur_messages(...)           ← MUST be AFTER step 13
```

**14 sequential steps**, each with implicit dependencies on the state set by prior steps. None of these dependencies are expressed in the type system or enforced by the code structure.

---

## Appendix C: Verification Pass (2026-04-05)

### C.1 All Mutation Claims Confirmed

Every mutation site listed in sections 3.1–3.5 was verified against the current source. Line numbers have drifted slightly due to code changes since the original report (e.g., the `finally:` block restructuring in `agentic_loop.py`), but all mutation patterns remain present and the counts are accurate.

### C.2 Dead Field Verification

All 13 fields listed as dead are confirmed dead. Additional notes:

| Field | Status | Detail |
|---|---|---|
| `temperature` | **Dead with side-effect** | Initialized as `None`, passed to `model.send_completion()` in `stream_handler.py:41`. But `send_completion` already handles `None` by falling back to model defaults — so the field exists only to pass `None` through an extra hop. |
| `num_cache_warming_pings` | **Dead** | Stored at init but never read anywhere. |
| `total_cost`, `total_tokens_sent`, `total_tokens_received` | **Dead** | Initialized, copied in `Coder.create` from `from_coder`, but never updated during operation. They are vestigial accounting fields from the original aider codebase. |

### C.3 `dry_run` Bug — Corrected Detail

See section 6.1 above. The sync is missing to `tool_processor.dry_run`, not `edit_applier.dry_run` (which doesn't exist as a field).

### C.4 Additional Finding: Coder as a God-Object Facade

Beyond the mutation problem, `Coder` has **27 delegating methods** that simply forward to collaborators (lines ~400–600). These exist "for backward compatibility" but create a false sense that Coder has a coherent interface. In reality, callers could talk directly to `FileManager`, `MessageBuilder`, etc. The delegation layer adds no value — it's pure surface area that must be maintained in sync with collaborator APIs.

### C.5 Additional Finding: Interface Contracts Encode the Bug

The `IStreamHandler` and `IAgenticLoop` protocols in `interfaces.py` both take `coder: Any` as their first argument. This means the interfaces themselves enshrine the pattern of "receive the whole Coder object and do whatever you want to it." Any new implementation of `IStreamHandler` would be expected to mutate `coder.partial_response_content` etc. — the mutation pattern is baked into the contract.

### C.6 Temporal Coupling Update

The agentic loop was restructured to use `try/finally` for the capture step (steps 6-7 in Appendix B now run in a `finally` block at `agentic_loop.py:113-116`). This is an improvement — it ensures capture happens even on exceptions — but the temporal coupling between the `finally` block and subsequent code (`add_assistant_reply_to_cur_messages`) remains implicit.

---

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

# Part II: Architecture Proposal (2026-04-05)

## 12. Strategy: Pragmatic, Phased Refactoring

Attempting to fix all 34 mutation sites at once would be reckless. The codebase works — the goal is to make it *maintainable* without breaking it. We propose **three phases**, each independently shippable and testable, ordered by risk/reward.

**Guiding principle:** Each phase must leave the system in a working state with all existing tests passing. No phase depends on a future phase to be correct.

---

## 13. Phase 1: Quick Wins (Low Risk, High Clarity)

**Goal:** Remove noise, fix known bugs, reduce Coder's surface area by ~40%.

### 13.1 Remove Dead Fields

Delete all 13+ dead fields from `Coder.__init__`. This is pure deletion — no behavior change.

Fields to remove:
- `last_aider_commit_hash`
- `num_malformed_responses`
- `num_reflections`, `max_reflections`
- `num_tool_calls_default`, `max_tool_calls_default`
- `yield_stream`
- `edit_format` (on the instance — keep the local in `create()`)
- `cache_warming_thread`
- `chat_language`
- `num_cache_warming_pings` (store in init parameter list but don't assign to self)
- `message_cost`

For `temperature`: change StreamHandler to read `None` from model defaults directly, remove the field from Coder.

For `total_cost`, `total_tokens_sent`, `total_tokens_received`, `message_tokens_sent`, `message_tokens_received`: remove if no UI displays them. If they're needed for future telemetry, keep but document as "reserved."

**Estimated impact:** ~15 fewer lines of init code, 37% less mutable state on Coder.

### 13.2 Fix the `dry_run` Setter Bug

One-line fix:

```python
@dry_run.setter
def dry_run(self, value):
    self._dry_run = value
    self.tool_processor.dry_run = value
```

### 13.3 Remove `num_exhausted_context_windows` Write-Only Counter

`AgenticLoop` increments `coder.num_exhausted_context_windows` (agentic_loop.py:123) but nothing ever reads it. Delete the field and remove the increment.

### 13.4 Phase 1 Test Strategy

- Run full test suite after each deletion.
- Grep for each removed field name across the entire codebase (including tests) before deletion.
- Any test that references a dead field should be updated to remove the reference.

---

## 14. Phase 2: StreamHandler Returns Data (Medium Risk, Highest Structural Impact)

**Goal:** Break the StreamHandler → Coder mutation chain. This eliminates 7 of 34 mutation sites and removes 3 mutable fields from Coder.

### 14.1 Introduce `ResponseAccumulator`

```python
@dataclass
class ResponseAccumulator:
    """Accumulates streaming response content and tool calls.
    
    Owned by AgenticLoop.run(), passed to StreamHandler by reference.
    Replaces Coder.partial_response_content, Coder.partial_response_tool_call,
    and Coder.multi_response_content.
    """
    content: str = ""
    tool_call_chunks: list = field(default_factory=list)
    multi_content: str = ""
    
    def reset_for_send(self):
        """Reset accumulators before a new send cycle."""
        self.content = ""
        self.tool_call_chunks = []
        self.multi_content = ""
    
    def capture_final(self):
        """Capture final content after send completes."""
        self.content = self.multi_content if self.multi_content else self.content
    
    def reset_multi(self):
        """Reset multi-response accumulator after capture."""
        self.multi_content = ""
```

### 14.2 Changed Signatures

**StreamHandler** stops receiving `coder`. Instead receives only what it needs:

```python
class StreamHandler:
    def send(self, accumulator, messages, model, functions, stream, temperature, tool_list):
        """Send messages to LLM and stream response."""
        accumulator.reset_for_send()
        # ... use model.send_completion() directly ...
        if stream:
            yield from self.show_send_output_stream(accumulator, completion)
        else:
            self.show_send_output(accumulator, completion)

    def show_send_output_stream(self, accumulator, completion):
        for chunk in completion:
            if chunk.choices:
                delta = chunk.choices[0].delta
                if delta.content:
                    accumulator.multi_content += delta.content
                    accumulator.content = accumulator.multi_content
                    print(delta.content, end="", flush=True)
                if delta.tool_calls:
                    accumulator.tool_call_chunks.append(chunk)
                if chunk.choices[0].finish_reason:
                    print()
                    return
            yield chunk
```

**AgenticLoop** creates `ResponseAccumulator` locally and passes it:

```python
def run(self, coder, inp):
    coder.cur_messages += [{"role": "user", "content": inp}]
    acc = ResponseAccumulator()
    
    while True:
        # ... format messages, check tokens ...
        acc.reset_for_send()
        
        try:
            yield from self._send_with_retries(coder, messages, acc)
        finally:
            acc.capture_final()
            acc.reset_multi()
        
        coder.cur_messages += [dict(role="assistant", content=acc.content or "")]
        
        tool_call_response = build_tool_call_from_chunks(acc.tool_call_chunks)
        # ... rest of loop ...
```

### 14.3 Backward Compatibility Bridge

During the transition, keep `coder.partial_response_content` as a simple field that `AgenticLoop` sets from the accumulator at the end of `run()`, for any code outside the loop that reads it (e.g., `coder.run()` returns `self.partial_response_content`). This field becomes a read-only output — no longer written by StreamHandler.

### 14.4 IStreamHandler Interface Update

```python
@runtime_checkable
class IStreamHandler(Protocol):
    def send(self, accumulator: Any, messages: List[Dict], model: Any,
             functions: Any, stream: bool, temperature: Any, tool_list: List) -> Any:
        ...
```

This removes `coder: Any` from the protocol — the single most important change, because it means new StreamHandler implementations **cannot** access Coder state at all.

### 14.5 Phase 2 Test Strategy

- Create `ResponseAccumulator` with unit tests first.
- Modify StreamHandler with new signature, update tests.
- Modify AgenticLoop to use accumulator, update integration tests.
- Remove the 3 streaming fields from Coder last.

---

## 15. Phase 3: ToolProcessor Returns Results (Medium Risk, Second-Highest Impact)

**Goal:** Break the ToolProcessor → caller mutation chain. This eliminates 9 in-place mutation sites.

### 15.1 Introduce `ToolResult`

```python
@dataclass
class ToolResult:
    """Result of processing tool calls. Returned instead of mutating caller collections."""
    new_messages: list  # Messages to append to cur_messages
    edited_files: set   # Files that were edited
    had_tool_calls: bool
```

### 15.2 Changed Signature

```python
class ToolProcessor:
    def process_tool_calls(self, tool_call_response) -> ToolResult:
        """Process tool calls. Returns results instead of mutating caller state."""
        new_messages = []
        edited = set()
        
        # ... existing logic, but append to local new_messages ...
        
        return ToolResult(new_messages, edited, True)
```

### 15.3 Caller-Side Change (AgenticLoop)

```python
# Before (invisible mutation):
elif coder.process_tool_calls(tool_call_response):
    continue

# After (explicit data flow):
else:
    result = coder.process_tool_calls(tool_call_response)
    if result.had_tool_calls:
        coder.cur_messages.extend(result.new_messages)
        coder.aider_edited_files.update(result.edited_files)
        continue
```

The mutation still happens but is now **visible at the call site**. The caller decides what to do with the results.

### 15.4 Coder's Delegation Update

```python
def process_tool_calls(self, tool_call_response) -> ToolResult:
    """Process tool calls via ToolProcessor. Returns ToolResult."""
    return self.tool_processor.process_tool_calls(tool_call_response)
```

No more passing `self.cur_messages` and `self.aider_edited_files` by reference.

### 15.5 IToolProcessor Interface Update

```python
@runtime_checkable
class IToolProcessor(Protocol):
    def process_tool_calls(self, tool_call_response: Any) -> Any:
        """Process tool calls. Returns ToolResult."""
        ...
```

### 15.6 Phase 3 Test Strategy

- Add `ToolResult` dataclass.
- Change `ToolProcessor.process_tool_calls` return type, update all internal append/update calls to use local lists.
- Update `AgenticLoop` to handle `ToolResult`.
- Update `Coder.process_tool_calls` delegation.
- Run full test suite.

---

## 16. Deferred Work (Not in Scope)

These items from the original recommendations are **not addressed** in this proposal. They are valid improvements but carry higher risk or lower return:

| Item | Why Deferred |
|---|---|
| AgenticLoop returns `LoopResult` | Requires changing the generator/yield protocol, touches `Coder.run()`, `run_stream()`, and all callers. The AgenticLoop still mutates `coder.cur_messages` — fixing this requires rethinking the message ownership model entirely. |
| FileManager mutation methods (`add_to_context`, `remove_from_context`) | The direct mutations in SlashCommandHandler and ToolProcessor are contained (4 sites total) and straightforward. Adding methods is cleaner but low priority. |
| Full event-driven architecture | Would solve the problem completely but is an order-of-magnitude larger change incompatible with incremental delivery. |
| Remove Coder facade delegations | The 27 forwarding methods are annoying but harmless. Removing them requires updating all callers and tests. Low priority. |

---

## 17. Summary: Expected Outcome

| Metric | Before | After Phase 1 | After Phase 2 | After Phase 3 |
|---|---|---|---|---|
| Mutable fields on Coder | 35 | ~20 | ~17 | ~17 |
| Dead fields | 13 | 0 | 0 | 0 |
| External mutation sites | 34 | ~31 | ~24 | ~15 |
| Collaborators receiving `coder` object | 5 | 5 | 4 (StreamHandler freed) | 4 |
| Known bugs | 1 (dry_run) | 0 | 0 | 0 |

The most dangerous mutations (StreamHandler's 7 blind writes, ToolProcessor's 9 invisible mutations) are eliminated. The remaining mutations are in AgenticLoop, which is the natural owner of the conversation loop — those are acceptable technical debt for now.

---

## 18. Implementation Order and Dependencies

```
Phase 1 ──── no dependencies ────────────────────► ship independently
Phase 2 ──── depends on Phase 1 (dead fields gone) ► ship after Phase 1
Phase 3 ──── independent of Phase 2 ─────────────► ship after Phase 1, parallel with Phase 2
```

Phase 1 should be done first because it removes noise that makes Phase 2 and 3 harder to reason about. Phases 2 and 3 are independent of each other and can be done in either order or in parallel.

---
---

# Part III: Multi-Agent Architecture Analysis (2026-04-05)

## 19. Why Multi-Agent Is Blocked

The current architecture cannot support multiple agents because `Coder` conflates **three fundamentally distinct concerns** into a single object:

| Concern | What it is | Lifetime | Shared across agents? |
|---|---|---|---|
| **Session** | Workspace context: files, IO, root dir, MCP servers, backup | Entire user session | **Yes** — all agents work on the same files |
| **Agent** | Model + system prompt + tools + conversation history | Per-agent | **No** — each agent has its own model, prompt, and memory |
| **Turn** | Streaming buffers, retry state, tool call counter | Single LLM roundtrip | **No** — ephemeral, discarded after each send/receive cycle |

Today, `Coder` is all three at once. Creating a second agent means creating a second `Coder`, which duplicates the entire Session (FileManager, IO, BackupManager, MCP connections) and requires manual synchronization of file state between the two instances. This is the fundamental blocker.

---

## 20. Data Ownership: Where Every Field Should Live

### 20.1 Session-Level (shared, long-lived)

These are currently on `Coder` or its collaborators but belong to a shared session:

| Current location | Field / Object | Why session-level |
|---|---|---|
| `Coder.file_manager` → `FileManager` | `abs_fnames`, `abs_read_only_fnames`, `allowed_fnames`, `root` | All agents read/write the same workspace files |
| `Coder.io` | `InputOutput` instance | One terminal, one user |
| `Coder.mcp_servers` | MCP server connections | Shared infrastructure, expensive to duplicate |
| `Coder.tool_processor.edit_applier.backup_manager` | `BackupManager` | One backup set per workspace |
| `Coder.tool_processor.edit_applier.linter` | `Linter` | Linting is per-file, not per-agent |

### 20.2 Agent-Level (per-agent, lives across turns)

| Current location | Field | Why agent-level |
|---|---|---|
| `Coder.main_model` | LLM model config | Different agents may use different models |
| `Coder.cur_messages` | Current conversation | Each agent has its own dialogue |
| `Coder.done_messages` | Completed conversation history | Each agent's memory |
| `Coder.stream` | Whether to stream | Model-specific preference |
| `Coder.add_cache_headers` | Cache control | Model-specific |
| `Coder.verbose` | Debug verbosity | Could be per-agent |
| `Coder.aider_edited_files` | Files edited in current turn | Tracking per-agent changes |
| `Coder.functions` | JSON schema functions | Per-agent tool definitions |

### 20.3 Turn-Level (ephemeral, per LLM roundtrip)

| Current location | Field | Why turn-level |
|---|---|---|
| `Coder.partial_response_content` | Accumulated LLM text | Reset every `send()` call |
| `Coder.partial_response_tool_call` | Accumulated tool call chunks | Reset every `send()` call |
| `Coder.multi_response_content` | Multi-turn accumulator | Reset every loop iteration |
| `ToolProcessor.num_tool_calls` | Tool call counter | Reset after each agentic loop run |

### 20.4 What `AgenticLoop.run()` Actually Needs from `Coder`

Tracing every `coder.X` access in `agentic_loop.py`:

**Reads (could be passed as parameters or via an interface):**
- `coder.main_model` — for `supports_assistant_prefill`, model info
- `coder.verbose` — for debug output
- `coder.stream` — (indirectly, via `coder.send()`)
- `coder.format_messages()` — delegates to MessageBuilder
- `coder.check_tokens()` — delegates to model
- `coder.send()` — delegates to StreamHandler
- `coder.get_multi_response_content_in_progress()` — reads `multi_response_content`
- `coder.show_exhausted_error()` — IO helper
- `coder.add_assistant_reply_to_cur_messages()` — appends to `cur_messages`
- `coder.process_tool_calls()` — delegates to ToolProcessor
- `coder.partial_response_content` — read after send
- `coder.partial_response_tool_call` — read after send

**Writes (the mutation problem):**
- `coder.cur_messages` — append user msg, interrupt msg, "go ahead" msg
- `coder.multi_response_content` — reset and accumulate
- `coder.partial_response_content` — capture final
- `coder.num_tool_calls` — reset counter

Every write targets either Agent-level state (messages) or Turn-level state (streaming buffers). None targets Session-level state. This confirms the separation is clean.

---

## 21. Proposed Architecture: Session / Agent / Turn

### 21.1 `Session` — The Shared Workspace

```python
class Session:
    """Shared workspace context. One per user session. Multiple agents share this."""
    
    def __init__(self, io, root, mcp_servers=None):
        self.io = io
        self.file_manager = FileManager(root, io)
        self.backup_manager = BackupManager()
        self.linter = Linter(io=io)
        self.mcp_servers = mcp_servers or []
        self.mcp_tools = None  # initialized lazily
    
    def initialize_mcp(self):
        """Initialize MCP connections once, shared by all agents."""
        ...
```

`Session` owns everything that is per-workspace: file tracking, IO, backup, linting, MCP connections. It does not know about models, conversations, or streaming.

### 21.2 `Agent` — One LLM Persona

```python
class Agent:
    """One LLM agent with its own model, conversation, and tool access.
    
    Multiple Agents can share a single Session.
    """
    
    def __init__(self, session: Session, model, name="default",
                 system_prompt=None, tools=None):
        self.session = session
        self.model = model
        self.name = name
        self.system_prompt = system_prompt
        
        # Per-agent conversation state
        self.cur_messages = []
        self.done_messages = []
        self.edited_files = set()
        
        # Per-agent config
        self.stream = model.streaming
        self.add_cache_headers = False
        self.verbose = False
        self.dry_run = False
        
        # Collaborators — use session's shared services
        self.message_builder = MessageBuilder(session.file_manager)
        self.edit_applier = EditApplier(session.backup_manager, session.io, session.linter)
        self.tool_processor = ToolProcessor(
            file_manager=session.file_manager,
            edit_applier=self.edit_applier,
            io=session.io,
            root=session.file_manager.root,
            dry_run=self.dry_run,
        )
        self.stream_handler = StreamHandler(session.io)
```

`Agent` owns its conversation and model config. It references the shared `Session` for file and IO operations. Two agents with different models share the same `FileManager` — when one agent reads a file into context, the other can see it was added.

### 21.3 `TurnState` — Ephemeral Per-Roundtrip Data

```python
@dataclass
class TurnState:
    """Ephemeral state for one LLM send/receive cycle. Created and discarded each turn."""
    content: str = ""
    tool_call_chunks: list = field(default_factory=list)
    multi_content: str = ""
    
    def reset(self):
        self.content = ""
        self.tool_call_chunks = []
        self.multi_content = ""
    
    def capture_final(self):
        self.content = self.multi_content if self.multi_content else self.content
        self.multi_content = ""
```

This replaces the three streaming fields currently on `Coder`. It is created locally in `AgenticLoop.run()`, passed to `StreamHandler`, and never stored on any long-lived object.

### 21.4 How They Compose

```
┌─────────────────────────────────────────────┐
│                  Session                     │
│  FileManager, IO, BackupManager, MCP, Linter │
│                                              │
│   ┌──────────────┐   ┌──────────────┐       │
│   │   Agent A     │   │   Agent B     │      │
│   │  claude-opus  │   │  claude-haiku │      │
│   │  cur_messages │   │  cur_messages │      │
│   │  done_messages│   │  done_messages│      │
│   │  tools=[edit] │   │  tools=[read] │      │
│   └──────┬───────┘   └──────┬───────┘       │
│          │                   │                │
│   ┌──────▼───────┐   ┌──────▼───────┐       │
│   │  TurnState   │   │  TurnState   │       │
│   │  (ephemeral) │   │  (ephemeral) │       │
│   └──────────────┘   └──────────────┘       │
└─────────────────────────────────────────────┘
```

**Key property:** Agent A and Agent B share the same `session.file_manager`. When Agent A's ToolProcessor adds a file to `abs_fnames`, Agent B sees it immediately. No synchronization needed — it's the same object.

### 21.5 `AgenticLoop.run()` Signature Change

The loop currently takes `coder` (= everything). In the new design:

```python
class AgenticLoop:
    def run(self, agent: Agent, inp: str):
        """Run one agentic interaction.
        
        agent: provides model, messages, tool_processor, message_builder
        agent.session: provides io, file_manager
        TurnState: created locally, passed to StreamHandler
        """
        agent.cur_messages.append({"role": "user", "content": inp})
        turn = TurnState()
        
        while True:
            chunks = agent.format_messages()
            messages = chunks.all_messages()
            
            turn.reset()
            yield from agent.send(messages, turn)  # StreamHandler writes to turn, not agent
            turn.capture_final()
            
            agent.cur_messages.append({"role": "assistant", "content": turn.content})
            
            tool_response = build_tool_call_from_chunks(turn.tool_call_chunks)
            result = agent.tool_processor.process_tool_calls(tool_response)
            if result.had_tool_calls:
                agent.cur_messages.extend(result.new_messages)
                agent.edited_files.update(result.edited_files)
                continue
            break
```

Notice: **no `coder` parameter at all.** The loop operates on an `Agent` (which has its own messages and model) and creates `TurnState` locally (no streaming fields on any persistent object).

---

## 22. Migration Path: Coder → Session + Agent

This migration can be done incrementally without breaking existing callers.

### 22.1 Step 1: Extract `Session` from `di.py` (no behavior change)

Today `di.create_coder()` creates `FileManager`, `BackupManager`, `Linter`, etc. inline. Factor those into a `Session` object. `Coder.__init__` receives a `Session` instead of individual services.

```python
# di.py — before
def create_coder(...):
    file_manager = FileManager(root, io)
    backup_manager = BackupManager()
    linter = Linter(io=io)
    ...

# di.py — after
def create_session(io, root, mcp_servers=None):
    return Session(io=io, root=root, mcp_servers=mcp_servers)

def create_coder(session, main_model, **kwargs):
    # All collaborators now pull from session
    message_builder = MessageBuilder(session.file_manager)
    edit_applier = EditApplier(session.backup_manager, session.io, session.linter)
    ...
```

`Coder` still exists and works exactly as before. The only change is that `Session` is now a named object that `Coder` stores as `self.session` instead of holding the services directly.

### 22.2 Step 2: Make `Coder` Delegate to `Session` for Shared State

Replace `self.file_manager` properties on `Coder` with `self.session.file_manager`. The existing property delegations (`abs_fnames`, `root`, etc.) now go through `self.session`. This is a pure refactor — no external behavior change.

### 22.3 Step 3: Introduce `Agent` as a Thin Wrapper (alongside `Coder`)

Create `Agent` class with the interface shown in 21.2. Initially, `Coder` can be reimplemented as a thin facade:

```python
class Coder:
    """Backward-compatible facade. Delegates to Session + Agent internally."""
    
    def __init__(self, session, agent, slash_command_handler, agentic_loop):
        self.session = session
        self.agent = agent
        self.slash_command_handler = slash_command_handler
        self.agentic_loop = agentic_loop
    
    @property
    def cur_messages(self):
        return self.agent.cur_messages
    
    def send_message(self, inp):
        yield from self.agentic_loop.run(self.agent, inp)
    
    # ... remaining delegations ...
```

At this point, `main.py` still creates a `Coder`, but internally there's a `Session` and an `Agent`. The multi-agent capability is unlocked: creating a second agent is just `Agent(session, different_model)`.

### 22.4 Step 4: Multi-Agent Orchestration

With `Session` + `Agent` separated, a multi-agent controller becomes trivial:

```python
class MultiAgentController:
    def __init__(self, session):
        self.session = session
        self.agents = {}
    
    def add_agent(self, name, model, system_prompt=None):
        self.agents[name] = Agent(self.session, model, name, system_prompt)
    
    def run(self, agent_name, inp):
        agent = self.agents[agent_name]
        yield from AgenticLoop(...).run(agent, inp)
    
    def handoff(self, from_agent, to_agent, summary):
        """Pass context from one agent to another."""
        self.agents[to_agent].cur_messages.append({
            "role": "user", "content": summary
        })
```

### 22.5 What Changes Per Step

| Step | Files touched | Risk | Tests broken |
|---|---|---|---|
| 1. Extract Session | `di.py`, `coder.py` | Low — pure extraction | 0 (if properties delegated) |
| 2. Delegate through Session | `coder.py` | Low — property rewiring | Some tests referencing `coder.file_manager` directly |
| 3. Introduce Agent | New `agent.py`, `coder.py`, `agentic_loop.py` | Medium — new class, loop signature change | Tests mocking `coder` in loop |
| 4. Multi-agent controller | New file | Low — additive | 0 |

---

## 23. Relationship to Phases 2 and 3

The Phase 2 (`ResponseAccumulator`) and Phase 3 (`ToolResult`) proposals from Part II are **subsumed** by this design:

- **Phase 2** → becomes `TurnState`. Same concept (streaming buffers extracted from Coder), but now with a clear name and lifetime: one per LLM roundtrip, owned by the loop.
- **Phase 3** → the `ToolResult` return type is unchanged. `ToolProcessor.process_tool_calls()` returns a `ToolResult` instead of mutating caller collections. The `Agent` (not `Coder`) is the caller that integrates the results.

Phases 2 and 3 can be done either before or during the Session/Agent extraction. If done before, the code is already cleaner when the split happens. If done during, they're part of the same refactoring wave.

---

## 24. What This Does NOT Solve

| Problem | Status |
|---|---|
| AgenticLoop still mutates `agent.cur_messages` | **Remains.** The loop is the natural owner of conversation flow. Making it return a `LoopResult` is possible but low priority. |
| ToolProcessor mutates `file_manager.abs_fnames` | **Remains.** This is correct behavior — tools should add files to context. The mutation goes through the shared `Session.file_manager`, which is the right place. |
| 27 facade methods on Coder | **Gradually removed** as callers migrate to `Agent` + `Session` directly. |
| Property setter sync bugs (like `dry_run`) | **Eliminated** — `Agent` owns `dry_run` and passes it to its own `ToolProcessor` at construction. No cross-object sync needed. |

---
---

# Part IV: Context Management in the Agentic Loop (2026-04-05)

## 25. How the LLM Context Window Is Assembled

Every iteration of the agentic loop calls `coder.format_messages()`, which delegates to `MessageBuilder.format_messages()`. This rebuilds the **entire** message payload from scratch each time. The assembly order is:

```
┌─────────────────────────────────────────────────────────────────┐
│ 1. system          System prompt (tool descriptions, workflow)  │
│ 2. examples         (empty in current codebase)                 │
│ 3. readonly_files   Read-only file contents (always present)    │
│ 4. repo             (empty — no git integration)                │
│ 5. done             done_messages (completed conversation arcs) │
│ 6. chat_files       Available + active file listing             │
│ 7. cur              cur_messages (current conversation)         │
│ 8. reminder         (empty in current codebase)                 │
└─────────────────────────────────────────────────────────────────┘
```

The **critical insight** is that `chat_files` (slot 6) is rebuilt every iteration from live `FileManager` state. So when a `read_file` tool call adds a file to `file_manager.abs_fnames`, the *next* loop iteration's `format_messages()` will include that file in the `chat_files` listing. The file content itself is delivered via tool results in `cur_messages` (slot 7), but the file's *presence* in context is reflected in `chat_files`.

---

## 26. The Two Kinds of File Context

There are **two separate mechanisms** for getting file content into the LLM's context, which creates confusion:

### 26.1 Static File Context (MessageBuilder)

`MessageBuilder.get_chat_files_messages()` builds a message listing:
- **allowed_fnames** — files available to read (from CLI `--file` args)
- **abs_fnames** — files currently in active context (already read)
- The actual content of `abs_fnames` files is **not** included here in the current implementation

`MessageBuilder.get_readonly_files_messages()` adds actual file content for read-only files.

### 26.2 Dynamic File Context (Tool Results in cur_messages)

When the LLM calls `read_file`, the tool result containing the file content is appended to `cur_messages`. This content stays in `cur_messages` for all subsequent loop iterations. The file is also added to `file_manager.abs_fnames`, so the next `format_messages()` reflects it in the `chat_files` listing.

**The duplication problem:** After a `read_file`, the file appears in two places:
1. Listed as "active" in `chat_files` (slot 6)
2. Full content in a tool result message in `cur` (slot 7)

This is intentional — the listing tells the LLM "you've already read this file," while the content is the actual data. But it means file context grows monotonically: there is no mechanism to drop file content from `cur_messages` once read.

---

## 27. Context Growth During One Agentic Loop Run

Here is the exact sequence of context mutations during one `AgenticLoop.run()` call:

```
ENTRY: run(coder, "fix the bug in foo.py")

Iteration 1:
  ├─ cur_messages = [user: "fix the bug in foo.py"]
  ├─ format_messages() → system + files_listing + [user msg]
  ├─ send() → LLM responds with read_file("foo.py") tool call
  ├─ add_assistant_reply_to_cur_messages()
  │   └─ cur_messages = [user, assistant: "I'll read foo.py"]
  ├─ process_tool_calls():
  │   ├─ file_manager.abs_fnames.add("foo.py")    ← FILE CONTEXT GROWS
  │   ├─ cur_messages.append(assistant_tool_use)   ← TOOL CALL MSG
  │   └─ cur_messages.append(tool_result: <content of foo.py>)  ← FILE CONTENT IN MESSAGES
  └─ continue (had tool calls)

Iteration 2:
  ├─ cur_messages = [user, asst, asst_tool_use, tool_result(foo.py)]
  ├─ format_messages() → system + files_listing(foo.py active) + cur_messages
  │   Note: foo.py now listed as "active" in chat_files AND its content in cur
  ├─ send() → LLM responds with str_replace() to edit foo.py
  ├─ add_assistant_reply_to_cur_messages()
  ├─ process_tool_calls():
  │   ├─ apply_tool_calls() → edits foo.py on disk
  │   ├─ cur_messages.append(assistant_tool_use)
  │   └─ cur_messages.append(tool_result: "success")
  └─ continue (had tool calls)

Iteration 3:
  ├─ cur_messages = [user, asst, tool_use, tool_result(foo.py), asst, tool_use, tool_result(ok)]
  ├─ format_messages() → system + files_listing + all 6 cur_messages
  ├─ send() → LLM responds with text "I've fixed the bug"
  ├─ add_assistant_reply_to_cur_messages()
  ├─ no tool calls → break

EXIT: cur_messages has 7 messages, file_manager has foo.py in abs_fnames
```

**Key observation:** `cur_messages` grew from 1 to 7 messages across 3 iterations. The file content of `foo.py` is permanently in message history. There is no compaction, summarization, or eviction.

---

## 28. The `move_back_cur_messages` Dead Code Problem

`Coder.move_back_cur_messages()` exists and is designed to archive `cur_messages` into `done_messages` after a completed interaction. However, **it is never called anywhere in the codebase.** This means:

- `cur_messages` grows unbounded across the interactive session
- `done_messages` stays at whatever it was initialized to (empty, or restored from history)
- The `done` slot in `ChatChunks` is only populated if `done_messages` was provided at construction

In the original aider codebase, `move_back_cur_messages` was called after each `send_message` cycle to move the completed exchange into `done_messages`, freeing `cur_messages` for the next interaction. This call was lost during the decomposition. The practical effect is that **every user interaction accumulates into one growing `cur_messages` list**, and every subsequent LLM call sends the entire conversation history.

---

## 29. Context Management Problems for Multi-Agent

### 29.1 No Context Isolation Between Turns

Since `move_back_cur_messages` is never called, Agent A's first interaction bleeds into Agent A's second interaction. In a multi-agent scenario, if agents take turns operating, each agent's `cur_messages` would grow with all its past tool calls and file reads — eating the context window.

### 29.2 No Shared File Content View

When Agent A reads `foo.py` via `read_file`, the content lands in Agent A's `cur_messages`. Agent B has no access to it — even though both share the same `FileManager` and `foo.py` is in `abs_fnames`. Agent B would have to call `read_file` again, duplicating the content in the overall token budget.

### 29.3 Stale Content After Edits

After Agent A edits `foo.py` via `str_replace`, the **old** content of `foo.py` from the earlier `read_file` result is still in `cur_messages`. The LLM sees both the old content (in a tool result) and somehow needs to understand the file has changed. There is no mechanism to refresh or invalidate stale tool results.

### 29.4 No Context Window Pressure Management

The only "safety valve" is `check_tokens()` which warns the user and asks whether to proceed. There is no automatic eviction, truncation, or summarization. For multi-agent workflows where agents chain long tool-call sequences, this will hit limits fast.

---

## 30. What a Multi-Agent Context Manager Would Need

For the Session / Agent / Turn architecture to support multi-agent properly, context management must be explicit:

| Capability | Current status | Needed |
|---|---|---|
| **Turn archival** | `move_back_cur_messages` exists but is dead | Must be called after each agentic loop run to keep `cur_messages` bounded |
| **File content sharing** | Each agent reads files independently into its own `cur_messages` | Shared "file snapshot" in Session that all agents reference, or include active file content in the `chat_files` slot |
| **Content invalidation** | None — stale content stays forever in message history | After an edit, mark/remove the old tool result or re-read the file |
| **Context compaction** | None | Summarize old tool result messages when approaching token limits |
| **Per-agent context budget** | Global `check_tokens` only | Each agent tracks its own token usage against limits |
| **Handoff context** | Not implemented | When Agent A hands off to Agent B, pass a summary of what was done, not the raw message history |

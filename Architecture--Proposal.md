# Architecture Proposal (2026-04-05)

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

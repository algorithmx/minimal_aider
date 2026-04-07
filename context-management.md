# Report: Context Management in the Agentic Loop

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

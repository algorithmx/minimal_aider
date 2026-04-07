# Report: Multi-Agent Architecture Analysis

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


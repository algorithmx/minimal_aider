# Architecture Remediation Working Note

Date: 2026-04-26
Scope: `aider/` package architectural remediation plan
Status: In progress

## Objective

Identify the single most effective architectural change that addresses the root cause behind the audit findings, rather than patching each symptom independently.

## Progress Log

### 2026-04-26 1. Audit intake

- Reviewed the attached audit reports for the main package, collaborator layer, and `llm`/`ui` subpackages.
- Extracted the recurring themes instead of treating the findings as isolated bugs.
- Early hypothesis: the main problem is not any one module, but the lack of a real application core with authoritative boundaries for state, tool execution, and filesystem access.

### 2026-04-26 2. Code validation against the audit

Validated the reports against the owning implementation surfaces:

- `aider/coder.py`
  - `Coder` still owns core mutable runtime state: `cur_messages`, `done_messages`, `partial_response_content`, `partial_response_tool_call`, `multi_response_content`, `aider_edited_files`, `ignore_mentions`, and various toggles.
  - The decomposition is mostly facade-based: many properties and methods simply forward into collaborators.
  - The `dry_run` setter bug is real: the setter body is missing, and a dangling `self.tool_processor.dry_run = value` line sits after `mcp_tools` getter `return`.

- `aider/tool_processor.py`
  - `ToolProcessor` is the real policy engine for tools, not just a helper. It decides path handling, edit semantics, executor lifecycle, MCP execution, and post-edit linting.
  - Path authority is duplicated and weak. `_read_handler()` uses `file_manager.abs_root_path()` but edit handlers recompute paths with `(Path(self.root) / path).resolve()` and do not enforce root containment.
  - `ToolProcessor` reaches through `EditApplier` to access `backup_manager`, confirming that collaborator boundaries are not real.
  - SSH executors are recreated per call, which defeats connection reuse.
  - `asyncio.run()` is used inside synchronous tool execution paths.

- `aider/file_manager.py`
  - `FileManager` is a thin state bag over public mutable sets plus a few helpers.
  - `abs_root_path()` resolves paths but does not enforce containment under the workspace root.
  - The same object mixes tracking state, content formatting, and model-specific image message construction.

- `aider/edit_applier.py`
  - `EditApplier` is effectively not a real abstraction. It has one externally called private method and discards lint results.

- `aider/agentic_loop.py`
  - `AgenticLoop` directly orchestrates retries, interruption handling, output-limit behavior, tool continuation, and heuristic continuation detection while reading and mutating `Coder` state.

- `aider/stream_handler.py`
  - `StreamHandler` mutates `Coder` state directly and performs output handling, token bookkeeping, error reporting, and tool-call accumulation.

- `aider/interfaces.py`
  - The protocol layer is aspirational rather than authoritative. Several protocol contracts do not match concrete implementations.

- `aider/io.py`
  - `InputOutput` is not a reliable safety boundary today. `confirm_ask()` is effectively permissive, and some output paths still bypass the abstraction.

- `aider/mcp.py`
  - MCP process spawning is handled directly in the adapter layer, and the environment passed to subprocesses is too permissive.

### 2026-04-26 3. Root cause synthesis

The audits are reporting many categories of bugs, but they cluster around one architectural failure:

> The package has no authoritative application core with typed boundaries. State, policy, validation, and side effects are smeared across `Coder`, `ToolProcessor`, `AgenticLoop`, `StreamHandler`, and helper classes that do not truly own their domains.

This causes five recurring failure modes:

1. No single authority over mutable session state.
   - Runtime state lives on `Coder`, but is mutated from multiple collaborators.

2. No single authority over workspace access.
   - File/path resolution, permissions, and edit semantics are split across `FileManager`, `ToolProcessor`, and raw `Path(...)` calls.

3. No single authority over tool execution policy.
   - Confirmation, validation, executor lifecycle, result handling, and async bridging are all distributed.

4. Interfaces describe an intended architecture, not the actual one.
   - Protocols do not constrain the system because the real contracts are implicit and runtime-only.

5. Adapters are doing domain work.
   - Message formatting, filesystem policy, executor lifecycle, and LLM flow control are mixed with infrastructure concerns.

### 2026-04-26 4. Phase 0 and Phase 1 planning grounded in current tests

Reviewed the nearest test surfaces that will constrain the first implementation slices:

- `tests/test_guardian_file_manager.py`
  - currently encodes insecure path behavior as expected behavior, including `abs_root_path("../sibling/file.py")`
  - this file will need targeted test replacement, not just additive tests

- `tests/test_guardian_tool_processor.py`
  - already covers the production path for `read_file`, `str_replace`, and `create_file`
  - this is the right place to add containment-denial tests for escaped paths

- `tests/helpers.py`
  - `_make_coder()` is the existing seam for introducing new runtime services without rewriting every test first
  - this makes phased migration feasible without a flag day test rewrite

## Recommended Architectural Change

Replace the current `Coder`-centered collaborator graph with a typed application core built around an explicit `AgentRuntime`.

This is one architectural change, not a grab bag:

- introduce one runtime core that owns session state,
- centralize all file access behind one workspace service,
- centralize all tool execution behind one tool runtime,
- demote current classes to adapters around that core.

### Proposed shape

#### 1. `AgentRuntime`

The new application core. It owns the live conversation/session state and coordinates pure domain services.

Responsibilities:

- own `AgentSessionState`
- run the turn loop
- ask the LLM adapter for the next assistant action
- hand structured tool requests to the tool runtime
- append structured results back into session state

It should replace the current shared mutable control flow across `Coder`, `AgenticLoop`, and `StreamHandler`.

#### 2. `AgentSessionState`

A typed state object, likely a dataclass, containing:

- conversation messages
- pending tool calls
- partial assistant output
- edited files for the current turn
- runtime flags such as `dry_run`, streaming, cache hints, and limits

No collaborator should mutate ad hoc fields on `Coder`. They should read or update explicit state through the runtime.

#### 3. `WorkspaceService`

The single authority for workspace paths and file mutations.

Responsibilities:

- resolve relative paths
- enforce workspace containment
- enforce read/edit permissions
- create, read, replace, delete, and rename files
- track files in context
- emit structured file operation results

This should absorb the parts of `FileManager` and the edit path logic currently duplicated in `ToolProcessor`.

#### 4. `ToolRuntime`

The single authority for executing tools.

Responsibilities:

- validate tool arguments into typed command objects
- dispatch commands to capabilities (`workspace`, `bash`, `ssh`, `mcp`)
- enforce confirmation and safety policy
- manage executor/session lifecycle
- return structured `ToolResult` objects

This replaces the current broad `ToolProcessor` responsibility set.

#### 5. Adapters only at the edges

Adapters should become thin:

- `LLMAdapter`: translate between internal message/tool models and provider APIs
- `ConsoleIO`: rendering and confirmation only
- `BashAdapter` / `SSHAdapter` / `MCPAdapter`: infrastructure execution only

These adapters should not decide workspace policy or own session state.

## Why this is the highest-leverage fix

This change addresses the audits at the root level instead of symptom by symptom.

### Bugs and risks it directly cures

- Path traversal issues:
  - fixed by making `WorkspaceService` the only file authority

- Broken dry-run propagation:
  - fixed by putting runtime configuration in `AgentSessionState` / `AgentRuntime`

- Edit/lint backup reach-through:
  - fixed by returning structured edit results from `WorkspaceService` and `ToolRuntime`

- SSH executor lifecycle problems:
  - fixed by keeping executor/session state inside `ToolRuntime`

- MCP env leakage:
  - fixed by moving subprocess launch policy into a dedicated adapter contract

- Heuristic continuation logic and state mutation sprawl:
  - reduced by moving turn progression into a runtime state machine instead of ad hoc mutation across classes

- Phantom interfaces:
  - replaced by real internal types (`AgentSessionState`, `ToolRequest`, `ToolResult`, `FileChange`, `WorkspacePath`)

### Issues it will not magically fix

It will not automatically remove every bug. Small logic defects such as the bash history recursion bug still need direct fixes. But after this refactor, those defects become localized adapter bugs instead of consequences of a blurred architecture.

## Migration Strategy

Do this incrementally. Do not attempt a flag day rewrite.

### Phase 0. Establish the internal types

Add internal dataclasses / typed models for:

- `AgentSessionState`
- `ToolRequest`
- `ToolResult`
- `FileOpResult`
- `WorkspacePath` or equivalent validated path wrapper

This phase creates the target language for the architecture.

### Phase 1. Introduce `WorkspaceService`

Move all path resolution and file mutation behind it.

Rules:

- `ToolProcessor` must stop calling `Path(...).resolve()` directly for workspace edits.
- `FileManager` becomes either part of `WorkspaceService` or a thin compatibility facade.
- Every edit/read path goes through containment validation.

This phase alone removes the highest-severity filesystem bugs.

## Concrete Backlog For Phase 0 And Phase 1

The goal here is not just to describe the architecture, but to make the first two phases implementable as a sequence of small, reviewable changes.

### Phase 0. Concrete implementation tasks

#### P0.1 Add a typed internal model module

Create a new internal module, preferably one of:

- `aider/runtime_types.py`
- `aider/runtime/models.py`

Initial types to define:

- `AgentSessionState`
- `ToolRequest`
- `ToolResult`
- `FileOpResult`
- `WorkspacePathError` or equivalent typed failure for invalid path resolution

Initial scope rule:

- these types are internal only
- do not expose them through the legacy `llm_client.py` style compatibility surface

Acceptance criteria:

- all types have explicit fields and type hints
- default mutable fields use `default_factory`
- result objects can carry both success and failure data without relying on ad hoc dict shapes

#### P0.2 Add a typed tool-request parsing boundary

Add one function or classmethod that converts an incoming tool call into a `ToolRequest`.

Likely placement:

- inside the new runtime types module, or
- a small `aider/tool_requests.py` helper if separation is cleaner

Responsibilities:

- parse JSON arguments once
- preserve tool call id and tool name
- assign a typed category (`read`, `edit`, `bash`, `ssh`, `mcp`, `fake`)
- reject malformed JSON or invalid argument shape before handler dispatch

Acceptance criteria:

- `ToolProcessor` no longer relies on loose dict access as the first boundary
- malformed tool call input produces one predictable typed failure path

#### P0.3 Introduce `AgentSessionState` without changing orchestration yet

Start by moving only the easiest state off `Coder` into one explicit state object.

First fields to migrate:

- `cur_messages`
- `done_messages`
- `partial_response_content`
- `partial_response_tool_call`
- `multi_response_content`
- `aider_edited_files`

Migration rule:

- keep compatibility properties on `Coder` temporarily so existing tests stay green
- do not rewrite `AgenticLoop` and `StreamHandler` fully in this slice

Acceptance criteria:

- the authoritative storage for those fields is the state object
- `Coder` property access, if retained, is only a thin compatibility facade

#### P0.4 Start replacing dict-based result plumbing

Move the internal tool pipeline toward `ToolResult` / `FileOpResult` objects.

First step only:

- use typed result objects at the handler boundary
- keep the outer message formatting compatible so the user-visible behavior does not change yet

Acceptance criteria:

- handlers can return structured success/failure data without implicit string parsing

#### P0.5 Keep Phase 0 deliberately behavior-preserving

Do not mix containment enforcement into Phase 0.

Reason:

- Phase 0 is the refactoring language layer
- Phase 1 is the policy-enforcement layer

This keeps failures attributable and reviewable.

### Phase 0. Test cases to add

Add a new focused test module, preferably:

- `tests/test_runtime_types.py`

Add these tests:

1. `AgentSessionState` gets isolated mutable defaults
  - two instances do not share lists or sets

2. `ToolRequest` parses a valid `read_file` tool call
  - preserves call id, tool name, category, and decoded arguments

3. `ToolRequest` rejects malformed JSON arguments
  - malformed tool input yields a deterministic typed failure

4. `ToolRequest` classifies edit tools correctly
  - `str_replace`, `create_file`, `delete_file`, `rename_file` all map to `edit`

5. `ToolResult` can represent success and failure without missing fields
  - no ad hoc `Dict[str, Any]` contract required

6. `Coder` compatibility properties still expose state-backed values
  - reading and writing through compatibility accessors still affects the shared state object

Also extend an existing guardian test module:

- `tests/test_guardian_tool_processor.py`

Add a narrow regression test that malformed tool-call JSON does not crash the processing pipeline and instead returns one failed tool result.

### Phase 1. Concrete implementation tasks

#### P1.1 Add `WorkspaceService` as the only path authority

Create a new module:

- `aider/workspace_service.py`

Core methods to introduce first:

- `resolve_path(path: str) -> Path`
- `resolve_existing_file(path: str) -> Path`
- `resolve_for_create(path: str) -> Path`
- `read_text(path: str) -> str`
- `write_text(path: str, content: str) -> FileOpResult`
- `delete_file(path: str) -> FileOpResult`
- `rename_file(old_path: str, new_path: str) -> FileOpResult`

Critical rule:

- every resolver enforces containment under the configured workspace root

Decision rule for absolute paths:

- allow absolute paths only if they resolve under root
- deny absolute paths outside root even if they were supplied by the CLI or model

#### P1.2 Move containment validation out of `FileManager`

`FileManager` should stop being the path authority.

Interim plan:

- keep `FileManager` for tracked file sets and fence/content formatting only
- route `abs_root_path()` through `WorkspaceService` during the migration window, or deprecate it behind a compatibility facade

Acceptance criteria:

- no direct `(Path(self.root) / path).resolve()` remains in `ToolProcessor` edit handlers
- no path-sensitive tool operation bypasses `WorkspaceService`

#### P1.3 Route `ToolProcessor` read/edit handlers through `WorkspaceService`

Refactor these handlers first:

- `_read_handler()`
- `_edit_handler()`

Operational rule:

- resolve once through `WorkspaceService`
- use the resolved path object for the remainder of the operation

Acceptance criteria:

- containment failures happen before backup, read, write, rename, or unlink side effects
- returned errors are consistent across read/edit operations

#### P1.4 Keep tracked-file behavior compatible where safe

When an in-root file operation succeeds:

- existing tracking behavior (`abs_fnames`, `aider_edited_files`) should still update as today

When an out-of-root path is requested:

- nothing is created, deleted, renamed, or added to tracked sets

#### P1.5 Decide the compatibility contract for legacy callers

Phase 1 needs an explicit answer for current methods like `Coder.abs_root_path()`.

Recommended contract:

- during migration, raise a typed path error for escaped paths instead of silently resolving them
- update tests to reflect the new security boundary

This is one of the few intentionally behavior-changing parts of the migration.

### Phase 1. Test cases to add or replace

#### Replace tests that encode insecure behavior

Update `tests/test_guardian_file_manager.py`:

- replace `test_abs_root_path_dotdot`
  - old expectation: `../sibling/file.py` resolves successfully
  - new expectation: escaped path is rejected

- narrow `test_abs_root_path_absolute`
  - split into two tests:
  - absolute in-root path is accepted
  - absolute out-of-root path is rejected

#### Add direct `WorkspaceService` tests

Create a new module:

- `tests/test_workspace_service.py`

Add these tests:

1. relative in-root path resolves successfully
2. absolute in-root path resolves successfully
3. `../escape.py` is rejected
4. absolute outside-root path is rejected
5. nested create path inside root is accepted and parent directories are supported
6. rename with in-root source and destination succeeds
7. rename with escaped destination is rejected
8. delete on escaped path is rejected before any filesystem mutation

#### Add production-path containment tests

Extend `tests/test_guardian_tool_processor.py` with these cases:

1. `read_file` with `../secret.py` returns a containment/access error
2. `str_replace` with `../edit_me.py` returns a containment/access error and does not modify disk
3. `create_file` with `../created.py` returns a containment/access error and does not create the file
4. `delete_file` with `../victim.py` returns a containment/access error and does not delete the file
5. `rename_file` with escaped source or escaped destination returns a containment/access error and does not rename

#### Add regression tests for side-effect ordering

Add one focused regression test to verify that rejected escaped paths do not trigger backup creation before validation.

This matters because current edit handlers call into `backup_manager` too early relative to missing containment checks.

## Suggested PR breakdown

### PR 1. Phase 0 typing slice

Files likely touched:

- new: `aider/runtime_types.py` or equivalent
- `aider/coder.py`
- `aider/tool_processor.py`
- new: `tests/test_runtime_types.py`
- update: `tests/test_guardian_tool_processor.py`

Success condition:

- new typed internal models exist
- existing behavior is mostly unchanged
- tool request parsing and state storage are no longer purely ad hoc

### PR 2. Phase 1 workspace boundary slice

Files likely touched:

- new: `aider/workspace_service.py`
- `aider/file_manager.py`
- `aider/tool_processor.py`
- `aider/di.py`
- new: `tests/test_workspace_service.py`
- update: `tests/test_guardian_file_manager.py`
- update: `tests/test_guardian_tool_processor.py`

Success condition:

- all read/edit path resolution goes through one validated service
- escaped paths are denied consistently
- existing in-root read/edit workflows remain green

### Phase 2. Introduce `ToolRuntime`

Move tool classification, validation, execution, and result shaping out of `ToolProcessor`.

Rules:

- commands become typed objects, not loose dicts
- executor instances become owned resources, not incidental locals
- confirmation policy is centralized

At the end of this phase, `ToolProcessor` should be either deleted or reduced to a compatibility wrapper.

### Phase 3. Introduce `AgentSessionState`

Move mutable session fields off `Coder` into explicit runtime state.

Rules:

- `StreamHandler` and `AgenticLoop` no longer mutate arbitrary `Coder` attributes
- response accumulation and tool-call accumulation happen on explicit state

### Phase 4. Introduce `AgentRuntime`

Make one orchestrator responsible for one turn lifecycle.

Rules:

- `AgenticLoop` becomes logic inside `AgentRuntime` or a thin wrapper around it
- `StreamHandler` becomes a provider/output adapter, not a state owner
- `Coder` becomes a facade for backward compatibility only

### Phase 5. Remove dead abstractions

Delete or collapse:

- `EditApplier` if it remains unnecessary
- mismatched protocols in `interfaces.py`
- forwarding properties and methods on `Coder`
- duplicated tool schema factories where possible

## Decision

The most effective architectural improvement is:

> Build a typed runtime core (`AgentRuntime`) with explicit `AgentSessionState`, `WorkspaceService`, and `ToolRuntime`, then migrate existing classes into adapters around that core.

Everything else in the audit is either a direct symptom of missing authority boundaries or a cleanup step made easier by this change.

## Immediate Next Steps

1. Define the internal runtime and tool/file result dataclasses.
2. Implement `WorkspaceService` and route all file reads/edits through it.
3. Add containment tests before migrating additional behavior.
4. Move tool argument parsing into typed request objects.
5. Migrate `Coder` to store one `AgentSessionState` object instead of scattered mutable fields.

## Resume Point

If work is interrupted, resume from Phase 0 and Phase 1.

The first concrete implementation move should be to introduce a validated workspace boundary before doing any broader refactor. That yields immediate security wins and establishes the architectural seam the rest of the migration can follow.
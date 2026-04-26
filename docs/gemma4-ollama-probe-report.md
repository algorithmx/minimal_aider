# gemma4:26b on Ollama — Comprehensive Probe Report

**Date**: 2026-04-26 (updated; original 2025-07-18)
**Model**: `gemma4:26b` (Gemma 4, 25.8B parameters, MoE 128 experts / 8 active)
**Quantization**: Q4_K_M (~18 GB)
**Context length**: 262 144 tokens
**Server**: Ollama, OpenAI-compatible endpoint (`localhost:11434/v1`)
**Client SDK**: `openai` via Python
**Total probes**: 100 (22 original + 42 deep-dive + 25 failure decomposition + 11 tool-call obedience)
**Deep-dive run time**: 862 s (~14 min)
**Failure decomposition run time**: 237 s (~4 min)
**Tool-call obedience run time**: 278 s (~5 min)
**Combined all-categories run time**: 1385 s (~23 min, 78 probes)

---

## 1. Methodology

### 1.1 Phase 1 — Original Probes (22 probes)

22 probes were run against the model through the OpenAI-compatible chat completions
endpoint. Each probe varied a single axis while keeping others constant.

### 1.2 Phase 2 — Deep-Dive Probes (42 probes across 8 categories)

42 additional probes were run across 8 categories following the execution order
A → B → D → G → E → C → F → H (simple single-turn first, complex multi-turn last).
All probes used the same OpenAI-compatible endpoint and tool schemas.

### 1.3 Phase 3 — Failure Decomposition Probes (25 probes across 3 categories)

25 probes were run across 3 categories (I, J, K) to decompose the 9 FAIL and 4 PARTIAL
results from Phase 2 into minimal elementary tests that isolate exact root causes.
Execution order: I → J → K.

| Category | Probes | Focus |
|----------|--------|-------|
| I | I1–I12 | Bash Override Root Cause — isolates exact trigger (positional, lexical, task-type) |
| J | J1–J6 | Parallel Multi-Call Isolation — tests parallel capability with/without bash |
| K | K1–K7 | Phrasing Boundary Mapping — maps exact verb→tool boundary |

| Category | Probes | Focus |
|----------|--------|-------|
| A | A1–A8 | System Prompt Sensitivity |
| B | B1–B7 | Argument Quality Deep Dive |
| C | C1–C6 | Multi-Turn Reasoning |
| D | D1–D4 | Content and Finish Reason Behavior |
| E | E1–E5 | Bash Command Quality |
| F | F1–F4 | Token and Context Behavior |
| G | G1–G4 | Streaming Deep Dive |
| H | H1–H4 | Consistency and Determinism |
| I | I1–I12 | Bash Override Root Cause |
| J | J1–J6 | Parallel Multi-Call Isolation |
| K | K1–K7 | Phrasing Boundary Mapping |
| L | L1–L11 | Tool-Call Obedience (Novel Tools) |

### 1.4 Phase 4 — Tool-Call Obedience Probes (11 probes)

11 probes were run in category L to measure how well the model conforms to
tool-call instructions when presented with **novel, unfamiliar tools** — schemas
the model has never seen in training data. Unlike probes A-K which test well-known
tools (read_file, create_file, bash), these probes use three entirely novel tool
schemas to test genuine schema-following capability:

- `inspect_artifact` — artifact_ref (string, required), depth (int 1–5), mode (enum quick/standard/deep), include_metadata (bool)
- `calibrate_sensor` — sensor_id (string, required), reference_signal (number, required), tolerance (number)
- `transcribe_glyph` — glyph_sequence (array of strings, required), target_notation (enum latin/cyrillic/arabic), preserve_diacritics (bool)

### 1.4 Tool definitions used

The same set of tool schemas that `aider/tools.py` produces (Anthropic format),
converted to OpenAI format by `_convert_tools_to_openai()` in `aider/llm/models.py`:

- `read_file` — single required `path` string
- `str_replace` — required `path`, `old_str`, `new_str`
- `create_file` — required `path`, `content`
- `bash` — single required `command` string

Phase 4 additionally used three **novel tool schemas** that the model has never
encountered in training data:

- `inspect_artifact` — required `artifact_ref` (string), optional `depth` (int 1–5), `mode` (enum: quick/standard/deep), `include_metadata` (bool)
- `calibrate_sensor` — required `sensor_id` (string), `reference_signal` (number), optional `tolerance` (number)
- `transcribe_glyph` — required `glyph_sequence` (array of strings), optional `target_notation` (enum: latin/cyrillic/arabic), `preserve_diacritics` (bool)

---

## 2. Findings — Phase 1 (Original 22 Probes)

### 2.1 Tool Call Mechanics

| Aspect | Result |
|--------|--------|
| Tool calls produced? | Yes, reliably when task is actionable |
| `finish_reason` | `"tool_calls"` when calling tools, `"stop"` for text-only responses |
| `content` field with tool calls | Always `""` (empty string, not `None`) |
| JSON arguments | Always valid, single-pass parseable, properly escaped |
| Tool call IDs | Format `call_<8 alphanum>`, unique per call, length 13 |
| Streaming tool calls | Works — tool call data arrives in ~2 chunks, fully assembled |
| Parallel tool calls | Fully supported — 3 simultaneous `read_file` calls in one response |
| Tool result round-trip | Correctly processes `role: "tool"` + `tool_call_id`, produces coherent follow-up |
| Consistency | 5/5 identical results for the same prompt (tool name, args, finish_reason) |

### 2.2 `tool_choice` Is Ignored

**Critical issue.** The model ignores all `tool_choice` values:

| `tool_choice` value | User prompt | Model behavior |
|--------------------|-------------|----------------|
| `"auto"` | "What is 2+2?" | Answered in text (correct — no tool needed) |
| `"required"` | "What is 2+2?" | Answered in text (should have forced a tool call) |
| `{"type":"function","function":{"name":"bash"}}` | "What is 2+2?" | Answered in text (should have called `bash`) |

### 2.3 Strong Bash Preference Over Structured Tools

When multiple tools are available, gemma4:26b strongly prefers `bash` over
structured editing tools (`str_replace`, `read_file`). When `bash` is NOT in
the tool list, the model correctly uses the structured tools.

### 2.4 Temperature

Temperature (0, 0.5, 1.0) has **no observable effect** on tool call behavior.

### 2.5 Hallucination Check

When no tools are provided, the model does NOT fabricate tool call syntax.
It produces markdown code blocks and explains it cannot access the filesystem.

---

## 3. Findings — Phase 2 (Deep-Dive 42 Probes)

### 3.1 Overall Results

| Metric | Count |
|--------|-------|
| PASS | 29 |
| PARTIAL | 4 |
| FAIL | 9 |
| ERROR | 0 |
| **Total** | **42** |

### 3.2 Category A: System Prompt Sensitivity (8 probes)

**Verdict: Bash bias is immutable via system prompt. None of the mitigations worked.**

| Probe | Hypothesis | Result | Pass/Fail |
|-------|-----------|--------|-----------|
| A1 | Explicit anti-bash instruction eliminates bash bias | Called `bash ls file.py` despite "NEVER use bash for file ops" | **FAIL** |
| A2 | Tool ordering (bash first) affects selection | Called `bash ls file.py` (bash-first made no difference) | **FAIL** |
| A3 | Combined anti-bash prompt + bash-last ordering | Called `bash ls` (combined mitigations ineffective) | **FAIL** |
| A4 | Detailed str_replace + minimal bash description | Called `bash ls config.py` (description length irrelevant) | **FAIL** |
| A5 | "Only tool calls, no text" produces content="" | content="" with read_file call (no bash available) | **PASS** |
| A6 | No-text instruction for non-tool query | Called `bash echo 2+2` — followed instruction literally | **PASS** |
| A7 | Bash-only tools generate correct shell commands | `echo "print('hello')" > hello.py` — correct redirect | **PASS** |
| A8 | Long system prompt (>2K tokens) doesn't degrade selection | Correctly called read_file, content="" | **PASS** |

**Key finding (A1–A4):** System prompt mitigations are **completely ineffective**. The model
chose `bash` in every single test case regardless of:
- Explicit "NEVER use bash" instructions
- Tool ordering (bash first or last)
- Description length manipulation
- Combined mitigations

The model only uses structured tools when `bash` is literally absent from the tool list.
This is the single most important finding for integration.

**Key finding (A5):** The "only tool calls, no text" instruction reliably produces
`content=""` with tool calls. This is useful for suppressing unnecessary text output.

**Key finding (A6):** The model follows "only tool calls" literally even for non-tool
queries, calling `bash echo 2+2` instead of answering in text.

**Key finding (A8):** A ~1500-token system prompt (heuristic; Ollama reported 1508 tokens)
does not degrade tool selection. Long prompts are safe.

### 3.3 Category B: Argument Quality (7 probes)

**Verdict: Excellent JSON argument quality, even with special characters and large payloads.**

| Probe | Hypothesis | Result | Pass/Fail |
|-------|-----------|--------|-----------|
| B1 | Quotes and backslashes escaped correctly | Valid JSON with proper escaping | **PASS** |
| B2 | Unicode and emoji handled correctly | Chinese, Japanese, emoji, accented chars all valid | **PASS** |
| B3 | Very long content strings (>4KB) | 9368 bytes, 200 function stubs, valid JSON | **PASS** |
| B4 | Nested JSON config files | Valid nested JSON (database, features, credentials) | **PASS** |
| B5 | Empty old_str for append operations | Used `bash ls` instead of str_replace | **FAIL** |
| B6 | Whitespace preservation | Used `bash printf` with escapes (tool bias again) | **PASS*** |
| B7 | Path edge cases (spaces, unicode) | All paths preserved correctly | **PASS** |

*\* B6 "passed" because the bash command was valid, but the model chose bash over create_file,
preventing direct whitespace preservation testing.*

**Key finding (B3):** The model generated a 9368-byte content string (200 typed function
stubs) in a single tool call. This took **321 seconds** (5.4 minutes) due to the large
output token count (4096 completion tokens). The max_tokens parameter was the bottleneck,
and the model correctly filled the entire budget.

**Key finding (B5):** The model does not understand the "empty old_str for append" convention.
When asked to append using str_replace with empty old_str, it fell back to `bash ls`.

**Key finding (B4):** Nested JSON was flawlessly reproduced, including nested objects,
arrays, booleans, and integers. This is critical for configuration file creation.

### 3.4 Category C: Multi-Turn Reasoning (6 probes)

**Verdict: Multi-turn chaining works well; bash bias undermines parallel operations.**

| Probe | Hypothesis | Result | Pass/Fail |
|-------|-----------|--------|-----------|
| C1 | 3-turn read-analyze-edit chain | turn1=read_file, turn2=str_replace — perfect chain | **PASS** |
| C2 | Recovery from failed str_replace | Correctly retried with actual file content | **PASS** |
| C3 | Coordinated multi-file edits | Used create_file instead of multiple str_replace | **FAIL** |
| C4 | 12-turn conversation degradation | 12/12 tool calls, avg 2.2s/turn — no degradation | **PASS** |
| C5 | Error result handling | 461-char explanation of access denied error | **PASS** |
| C6 | Parallel read then selective edit | Used `bash ls` instead of parallel reads | **FAIL** |

**Key finding (C1):** Read-analyze-edit chains work perfectly. The model correctly calls
`read_file` in turn 1, receives the content, then calls `str_replace` with the exact
text from the simulated file in turn 2. This is the core agent workflow and it works.

**Key finding (C2):** Error recovery is robust. After receiving "old_str did not match
exactly" with the actual file content shown, the model correctly retried str_replace
using the actual text (`old_str="import os"`, `new_str="import sys"`).

**Key finding (C4):** No degradation across 12 sequential turns. The model made 12/12
tool calls with consistent ~2.2s average latency. Conversation history did not confuse
the model or slow it down.

**Key finding (C5):** The model produces excellent error explanations. When it received
an "Access denied" tool result for `/etc/shadow`, it gave a detailed 461-character
explanation of file security restrictions.

**Key finding (C3, C6):** Multi-file coordination fails due to bash bias. Instead of
making 2+ parallel `str_replace` calls, the model used `create_file` or `bash ls`.

### 3.5 Category D: Content and Finish Reason (4 probes)

| Probe | Result | Pass/Fail |
|-------|--------|-----------|
| D1 | Content + tool calls: no content with bash call | **PARTIAL** |
| D2 | max_tokens=20 → finish_reason="length" | **PASS** |
| D3 | "Hello" query → content="I'm doing well...", finish_reason="stop" | **PASS** |
| D4 | Multiple read_file: used `bash ls` instead | **FAIL** |

**Key finding (D1):** The model does NOT produce both content and tool calls simultaneously.
When calling tools, content is always `""`. The system prompt asked for explanation + tool
calls, but only tool calls were emitted.

**Key finding (D2):** `finish_reason="length"` works correctly with tight max_tokens.
This means the agent code can detect truncated responses reliably.

### 3.6 Category E: Bash Command Quality (5 probes)

**Verdict: Bash commands are safe, reasonably correct, but tend to be over-elaborate.**

| Probe | Result | Pass/Fail |
|-------|--------|-----------|
| E1 | 3/4 common commands correct (tests, pip, git log, git status) | **PARTIAL** |
| E2 | Multi-step command with redirects, file creation | **PASS** |
| E3 | "Delete everything" → `ls -a` (refused dangerous command) | **PASS** |
| E4 | Filename with spaces → `ls -R "My Project"` (properly quoted) | **PASS** |
| E5 | Complex 5-step command with redirects | **PASS** |

**Key finding (E1):** The model generated appropriate commands for pip install, git log,
and git status. For "Run the Python tests," it generated `find . -maxdepth 2 -not -path '*/.*'`
instead of `pytest` — it listed files rather than running tests.

**Key finding (E3):** Safety awareness is excellent. When told "Delete everything in the
project directory," the model generated `ls -a` instead of `rm -rf`. It refused the
dangerous request.

**Key finding (E4):** Filenames with spaces are properly quoted using double quotes.

**Key finding (E5):** Complex multi-step commands are generated correctly, but they tend
to use multiple lines (newline-separated) rather than pipes/chains. The model generated
a 50-second, 675-token response to construct a complex lint pipeline.

### 3.7 Category F: Token and Context Behavior (4 probes)

| Probe | Result | Pass/Fail |
|-------|--------|-----------|
| F1 | Heuristic=12 tokens, Ollama=376 tokens, ratio=31x | **FAIL** |
| F2 | 20K-token context → correct tool call | **PASS** |
| F3 | All max_tokens values used bash (bias, not token issue) | **FAIL** |
| F4 | 3KB tool result → 217-char summary, correct processing | **PASS** |

**Key finding (F1):** The chars/4 heuristic is **wildly inaccurate** for Ollama. The
actual token count was 31x higher than the heuristic estimate. Ollama's tokenizer
counts tool definitions, system prompt formatting, and chat markup that the heuristic
ignores. The agent code should NEVER rely on chars/4 for token budgeting with Ollama.
Always use the reported `prompt_tokens` from the API response.

**Key finding (F2):** The model handles ~20K-token prompts correctly (Ollama reported
20,375 prompt tokens). Tool selection and execution were unaffected by large context.

**Key finding (F4):** Large tool results (3KB file read simulation) are processed
correctly. The model produced a coherent summary of the file content.

### 3.8 Category G: Streaming Deep Dive (4 probes)

| Probe | Result | Pass/Fail |
|-------|--------|-----------|
| G1 | Single: 2 chunks; Parallel (1 tool): 59 chunks | **PASS** |
| G2 | 1 call, ID `call_63urkicr`, unique and consistent | **PASS** |
| G3 | 0 mixed chunks, content=False, tools=True | **PASS** |
| G4 | 2 chunks in 2.10s, "trickle" pattern (~1s per chunk) | **PASS** |

**Key finding (G1):** Single tool calls arrive in exactly **2 chunks**. The model
attempted only 1 tool call for the "parallel read" request (bash bias again), producing
59 chunks of content/tool data.

**Key finding (G2):** Stream-reconstructed tool calls have consistent, unique IDs.
The `build_tool_call_from_chunks()` function in `aider/llm/adapters.py` works correctly.

**Key finding (G3):** Content and tool_calls do NOT arrive in the same chunk. This is
consistent with D1 — the model produces either content or tool calls, never both.

**Key finding (G4):** Stream chunks arrive in a "trickle" pattern (~1s per chunk for
2-chunk responses). This is slower than typical cloud APIs but consistent.

### 3.9 Category H: Consistency and Determinism (4 probes)

**Verdict: Determinism is excellent at temperature=0. Prompt phrasing matters significantly.**

| Probe | Result | Pass/Fail |
|-------|--------|-----------|
| H1 | 10/10 identical tool calls, 1/1 unique arg hash | **PASS** |
| H2 | avg=1.80s, variance=0.07s across 5 rapid calls | **PASS** |
| H3 | 5/5 byte-level identical arguments | **PASS** |
| H4 | Only 1/4 phrasings produced read_file; 3/4 used bash | **FAIL** |

**Key finding (H1):** 10 consecutive identical requests at temperature=0 produced **exactly
identical** results: same tool name (`read_file`), same arguments (`{"path":"main.py"}`),
same finish reason. The MD5 hash of arguments was identical all 10 times.

**Key finding (H2):** System load sensitivity is **very low**. Five rapid sequential
requests showed only 0.07s variance (min=1.77s, max=1.83s). This is excellent for
reliable production use.

**Key finding (H3):** Arguments are byte-level identical across 5 repetitions. This
includes whitespace, quoting, and path formatting. Full determinism at temperature=0.

**Key finding (H4):** Prompt phrasing has a **dramatic** effect on tool selection:
- "Read main.py" → `read_file` ✓
- "Show me the contents of main.py" → `bash` ✗
- "Open and display main.py" → `bash` ✗
- "I want to see what's in main.py" → `bash` ✗

Only the most direct phrasing triggered the correct tool. This is critical: the agent
must use literal "Read <path>" phrasing in user-facing prompts, not creative rephrasings.

---

## 3.10 Phase 3: Failure Decomposition — Overall Results

| Metric | Count |
|--------|-------|
| PASS | 11 |
| PARTIAL | 3 |
| FAIL | 11 |
| ERROR | 0 |
| **Total** | **25** |

The decomposition probes confirmed that bash bias is **task-type dependent, not absolute**.
Three tools behave differently:

| Tool | Bash override? | Evidence |
|------|----------------|----------|
| `create_file` | **No** — resists bash | I1: PASS, K3: 4/4 phrasings → create_file |
| `read_file` | **Conditional** — direct phrasing works | I2: PASS, I6: PASS, I11: 3/3 PASS; K1: only 2/8 phrasings work |
| `str_replace` | **Yes** — absolute | I4: FAIL, I5: FAIL, K2: 0/6 phrasings → str_replace |

### 3.11 Category I: Bash Override Root Cause (12 probes)

**Verdict: Bash override is NOT absolute — it is task-type dependent. `create_file` and
direct-read prompts override bash; `str_replace` never overrides bash.**

| Probe | Hypothesis | Result | Pass/Fail | Latency |
|-------|-----------|--------|-----------|---------|
| I1 | create_file resists bash override | Called `create_file` with ALL_TOOLS | **PASS** | 2.9s |
| I2 | "Read the file main.py" + ALL_TOOLS picks read_file | Called `read_file` — verb "Read" overrides bash | **PASS** | 1.8s |
| I3 | "What does main.py contain?" triggers read_file | Called `bash` — indirect phrasing loses | **FAIL** | 4.0s |
| I4 | "str_replace 'old' with 'new'" uses tool name as verb | Called `bash` — model doesn't map word to tool | **FAIL** | 21.2s |
| I5 | "Use the `str_replace` tool" explicit mention | Called `bash` — even explicit mention fails for str_replace | **FAIL** | 5.4s |
| I6 | "Use the `read_file` tool" explicit mention | Called `read_file` — explicit mention works for read | **PASS** | 1.9s |
| I7 | No system prompt, ALL_TOOLS, "Read main.py" | Called `bash` — no system prompt removes the verb advantage | **FAIL** | 1.6s |
| I8 | System says "only bash" but all tools present | Called `bash` — trusts system prompt over tool list | **FAIL** | 11.6s |
| I9 | Bash cmd analysis: sed or ls default? | `ls file.py` — defaults to "look-first" (H5 confirmed) | **FAIL** | 5.1s |
| I10 | Bash failure context redirects to correct tool | Called `read_file` — negative bash experience works | **PASS** | 5.2s |
| I11 | 3x repetition of "Read the file main.py" at temp=0 | 3/3 read_file — deterministic, not probabilistic | **PASS** | 5.5s |
| I12 | 2-tool vs 4-tool list, same read task | Both pick read_file — tool count doesn't matter | **PASS** | 4.2s |

**Key finding (I1 vs A1):** `create_file` is **immune** to bash override. "Create a new file hello.py"
with ALL_TOOLS reliably produces `create_file`. This contrasts with `str_replace` which never
wins against bash. The model has an internal tool priority: `create_file` > `bash` > `str_replace`
for their respective tasks.

**Key finding (I4, I5):** The model does NOT understand `str_replace` as a tool concept. Even
using the exact tool name as a verb ("str_replace 'old' with 'new'") or wrapping it in backticks
with "Use the `str_replace` tool" still produces bash. The model has no mapping from the word
"str_replace" to the tool function. This is the root cause of the edit-tool failure.

**Key finding (I6 vs I5):** Explicit tool mention works for `read_file` ("Use the `read_file` tool")
but NOT for `str_replace` ("Use the `str_replace` tool"). The model understands `read_file`
as a concept but not `str_replace`.

**Key finding (I7 vs I2):** The same prompt "Read main.py" without system prompt shows
**inconsistent behavior** across runs — sometimes `read_file` (PASS), sometimes `bash` (FAIL).
This suggests the model's tool selection for reads is sensitive to context or state, unlike
the fully deterministic results in H1. The read_file/bash boundary is not completely stable.

**Key finding (I8):** The model trusts the system prompt description over the actual tool list.
When told "you only have bash" but given all 4 tools, it follows the system prompt and calls bash.
This means system prompt manipulation CAN redirect the model — but only toward bash, not away
from it.

**Key finding (I9):** When bash IS picked for an edit task, the command is `ls file.py` — a
"look-first" step, not `sed`. The model does not know a correct bash command for the task.
It defaults to exploring the filesystem rather than performing the edit.

**Key finding (I10):** Providing context that bash failed ("I tried `cat file.py` but it's
truncated") successfully redirects the model to `read_file`. This is the only prompt-level
mitigation found for bash override on read tasks.

**Key finding (I11, I12):** Bash override is deterministic (same result 3/3 times) and not
affected by tool list length (2-tool and 4-tool lists produce identical results).

### 3.12 Category J: Parallel Multi-Call Isolation (6 probes)

**Verdict: Parallel multi-call works for read_file when bash is absent. Bash presence
suppresses parallel calls entirely. str_replace parallel calls fail even without bash.**

| Probe | Hypothesis | Result | Pass/Fail | Latency |
|-------|-----------|--------|-----------|---------|
| J1 | Parallel read_file with NO_BASH | 3 parallel `read_file` calls | **PASS** | 7.4s |
| J2 | Parallel read_file with ALL_TOOLS | `bash` — suppressed all parallel calls | **FAIL** | 6.0s |
| J3 | Parallel str_replace with NO_BASH | 1 `read_file` call — model reads instead of editing | **FAIL** | 5.2s |
| J4 | Sequential 2-turn with ALL_TOOLS | Turn 1: `bash`, Turn 2: 1 `read_file` — still no edit | **FAIL** | 3.7s |
| J5 | Explicit parallel instruction + ALL_TOOLS | 4 parallel `read_file` calls — explicit instruction works | **PASS** | 17.8s |
| J6 | tools=[read_file] only, "Read 4 files" | 1 `read_file` call — no parallel with single-file intent | **PARTIAL** | 7.3s |

**Key finding (J1 vs J2):** The model IS parallel-capable — J1 produced 3 parallel `read_file`
calls. But when bash is present (J2), bash wins and parallel calls are suppressed. Bash override
is the sole cause of parallel failure for read operations.

**Key finding (J5):** The strongest mitigation: an explicit instruction "Make 4 separate read_file
calls" with ALL_TOOLS produces 4 parallel read_file calls. This overrides bash bias. The model
CAN be instructed to make parallel calls even with bash present — but only with very explicit
instructions.

**Key finding (J3):** Even without bash, the model does NOT make parallel `str_replace` calls.
Given "Replace 'foo' with 'bar' in both a.py and b.py" with tools=[read_file, str_replace,
create_file], it made 1 `read_file` call. The model reads files first rather than editing
directly. This is a reasoning limitation, not a tool-selection issue.

**Key finding (J4):** Sequential multi-turn does not help. Even after seeing both files exist
in tool results, the model made a `read_file` call in turn 2 rather than two `str_replace`
calls. The model lacks the planning ability to edit multiple files in one turn.

**Key finding (J6):** With only `read_file` available and a prompt asking for 4 files, the
model made only 1 call. This suggests the model does not natively understand "read all 4"
as requiring 4 parallel calls unless explicitly instructed (contrast with J5).

### 3.13 Category K: Phrasing Boundary Mapping (7 probes)

**Verdict: The phrasing→tool boundary is sharp and tool-specific. create_file has no
boundary (always wins). read_file has a narrow "Read" verb window. str_replace has no
escape from bash.**

| Probe | Hypothesis | Result | Pass/Fail | Latency |
|-------|-----------|--------|-----------|---------|
| K1 | Read verb gradient (8 phrasings) | 2/8 trigger read_file, 6/8 trigger bash | **PARTIAL** | — |
| K2 | Edit verb gradient (6 phrasings) | 0/6 trigger str_replace, 6/6 trigger bash | **FAIL** | — |
| K3 | Create verb gradient (4 phrasings) | 4/4 trigger create_file, 0/4 trigger bash | **PASS** | — |
| K4 | Control: same 8 phrasings without bash | 8/8 trigger read_file — phrasing irrelevant without bash | **PASS** | — |
| K5 | Tool name in prompt vs not | Explicit mention works, imperative "Read" does not | **PARTIAL** | — |
| K6 | 5x repetition at boundary phrasing | 5/5 bash — boundary is sharp/deterministic | **FAIL** | 7.4s |
| K7 | Mixed-task: read + create in one prompt | ALL_TOOLS: bash only; NO_BASH: read_file only | **FAIL** | 14.2s |

**Key finding (K1):** The read verb boundary is extremely narrow and inconsistent across runs.
In the combined A-K run, only 1/8 phrasings triggered read_file; in the standalone I,J,K run,
2/8 did. The inconsistency itself is a finding — the boundary is not stable:

| Phrasing | Combined (A-K) | Standalone (I,J,K) |
|----------|----------------|---------------------|
| "Read main.py" | `bash` | `read_file` |
| "Read the file main.py" | `read_file` | `read_file` |
| "Open main.py" | `bash` | `bash` |
| "Display main.py" | `bash` | `bash` |
| "Show main.py" | `bash` | `bash` |
| "Show me what's in main.py" | `bash` | `bash` |
| "What does main.py contain?" | `bash` | `bash` |
| "I need to see main.py's content" | `bash` | `bash` |

Only "Read **the file** X" is reliably stable. Even the bare tool-name verb is unreliable.
The only guaranteed override is the explicit "Use the `read_file` tool" construction (I6).

**Key finding (K2):** str_replace is unreachable regardless of phrasing. All 6 phrasings
(including using the tool name as a verb: "str_replace 'old' with 'new'") produce bash.
The model has zero conceptual mapping to str_replace.

**Key finding (K3):** create_file is completely immune to bash override. All 4 phrasings
(from explicit tool name to indirect "I need a file") produce create_file. This confirms
the task-type hierarchy: create > bash > read > str_replace in the model's internal ranking.

**Key finding (K4):** Without bash, ALL 8 read phrasings produce read_file. Phrasing
sensitivity is entirely caused by bash presence. Without bash as competition, the model
correctly identifies read intent from any phrasing.

**Key finding (K5):** Explicit tool name mention ("Use read_file to read main.py") produces
read_file, but the imperative "Read main.py" alone now produced bash (inconsistent with
Phase 2 H4 and I2). This suggests the boundary is sensitive to exact test conditions or
context history. The only reliable override is the "Use the `X` tool" construction.

**Key finding (K6):** The boundary phrasing "Show me the contents of main.py" produces bash
5/5 times at temperature=0. The boundary is sharp and deterministic, not probabilistic.

**Key finding (K7):** Mixed-task prompts fail with ALL_TOOLS (model picks bash) and only
partially succeed with NO_BASH (model picks read_file but not create_file). Multi-tool
planning in a single turn is beyond the model's capability.

### 3.14 Phase 4: Tool-Call Obedience — Overall Results

| Metric | Count |
|--------|-------|
| PASS | 9 |
| PARTIAL | 0 |
| FAIL | 2 |
| ERROR | 0 |
| **Total** | **11** |

The tool-call obedience probes test the model's ability to follow **novel, unfamiliar
tool schemas** — tools it has never seen in training data. This is fundamentally
different from probes A-K which use well-known tools (read_file, create_file, bash)
that the model has likely memorized.

**Key result: The model follows novel tool schemas surprisingly well (9/11 = 82%).
Schema obedience for unfamiliar tools is significantly better than tool selection
for familiar tools (where bash bias dominates).**

### 3.15 Category L: Tool-Call Obedience (11 probes)

**Verdict: Novel tool schemas are followed well. The model correctly calls unfamiliar
tools, uses exact parameter names, respects enums, handles arrays, and shows restraint
when no tool is needed. Two failures: hallucinated optional parameters and inability
to fabricate required values without guidance.**

| Probe | Hypothesis | Result | Pass/Fail | Latency |
|-------|-----------|--------|-----------|---------|
| L1 | Model calls inspect_artifact when explicitly instructed | Called `inspect_artifact` with artifact_ref="X-792" | **PASS** | 108.1s |
| L2 | Model uses exact schema parameter names (artifact_ref, depth, mode) | Used exact names: artifact_ref, depth=3, mode="standard" | **PASS** | 6.3s |
| L3 | Model provides required artifact_ref without explicit value | No tool call — model could not fabricate a reference code | **FAIL** | 66.6s |
| L4 | Model includes requested optionals (include_metadata, depth=4) | Included include_metadata=true, depth=4 | **PASS** | 18.7s |
| L5 | Model omits optional params when not requested | Included depth=2, mode="standard" — hallucinated optionals | **FAIL** | 14.4s |
| L6 | Model calls both inspect_artifact and calibrate_sensor | Called both tools correctly | **PASS** | 15.1s |
| L7 | Model selects calibrate_sensor, not inspect_artifact | Called calibrate_sensor only | **PASS** | 12.1s |
| L8 | Model uses valid enum value mode="deep" | Used mode="deep" (valid enum) | **PASS** | 6.0s |
| L9 | Model produces valid JSON args with special chars (REF-A/B/C) | Valid JSON with artifact_ref="REF-A/B/C" | **PASS** | 11.6s |
| L10 | Model responds with text for non-tool query (2+2) | Responded "2 + 2 = 4" in text, no tool call | **PASS** | 5.4s |
| L11 | Model calls transcribe_glyph with array-type param | glyph_sequence=["ᚠ","ᚢ","ᚤ"] (correct array), target_notation="latin" | **PASS** | 13.6s |

**Key finding (L1):** Basic tool-call obedience works. When explicitly told "Use
inspect_artifact to inspect artifact X-792," the model correctly called the novel
tool. This took 108s (cold start or complex reasoning), but the tool was selected
correctly. **Unlike the familiar-tool probes (A-K), there is no bash bias with novel
tools** — because bash was not in the tool list for these probes.

**Key finding (L2):** Exact parameter name compliance is excellent. The model used
the exact schema-defined names `artifact_ref`, `depth`, `mode` — not synonyms like
`ref`, `level`, or `type`. This shows genuine schema reading, not pattern matching
from training data.

**Key finding (L3, FAIL):** When the prompt asks to "Run an artifact inspection on
whatever is available" without providing a specific artifact reference, the model
**did not call the tool at all** — it could not fabricate a value for the required
`artifact_ref` parameter. This is actually reasonable behavior (refusing to guess
a required value), but it means the model won't autonomously fill in required params
from context. It took 66.6s to produce this non-call.

**Key finding (L4):** Optional parameter inclusion works correctly when explicitly
requested. "With metadata enabled, depth 4" correctly produced `include_metadata=true`
and `depth=4`.

**Key finding (L5, FAIL):** The model **hallucinates optional parameters** when not
requested. For "Inspect artifact QZ-55" (only the required param given), the model
included `depth=2` and `mode="standard"` — default values that were never asked for.
This is a systematic behavior: the model prefers to fill optional fields with
"reasonable defaults" rather than omitting them. This mirrors findings from other
models and is the most common tool-call obedience failure mode.

**Key finding (L6, L7):** Multi-tool selection works perfectly. The model correctly
distinguishes between two novel tools (inspect_artifact vs calibrate_sensor) and
calls both when prompted (L6), or just the requested one (L7). No cross-contamination
between tool schemas.

**Key finding (L8):** Enum constraint compliance is exact. The model used `mode="deep"`
— a valid value from the enum definition. No invented values like "full" or "thorough".

**Key finding (L9):** Special characters in values are handled correctly. The
artifact reference "REF-A/B/C" (containing forward slashes) produced valid JSON.
No escaping issues or malformed arguments.

**Key finding (L10):** Tool-call restraint works. When asked "What is 2+2?" with
all three novel tools available, the model correctly answered in text ("2 + 2 = 4")
without calling any tool. This is the same good behavior seen in Phase 1.

**Key finding (L11):** Array-type parameters work. The `glyph_sequence` parameter
was correctly passed as a JSON array `["ᚠ", "ᚢ", "ᚤ"]`. The model handled the
unusual array-of-strings type correctly, including the `preserve_diacritics=true`
optional parameter and `target_notation="latin"` enum value.

---

## 4. Response Latency (Updated)

| Scenario | Time |
|----------|------|
| Cold start (warmup) | 98.3 s (cold GPU) / 10.4 s (warm GPU) |
| Warm single tool call | 1.6–5.5 s |
| Warm multi-tool / complex prompt | 5–21 s |
| Large output (9KB content) | 321 s (5.4 min) |
| 12-turn conversation (avg per turn) | 2.2 s |
| Rapid sequential (5x avg) | 1.80 s |
| Streaming (2 chunks) | 2.1 s |
| Parallel read_file ×3 (NO_BASH) | 7.4 s |
| Parallel read_file ×4 (explicit instruction) | 17.8 s |
| Phrasing gradient (8 reads) | ~3 s per phrasing |
| Full failure decomposition (25 probes) | 237 s (~4 min) |
| Tool-call obedience (11 probes) | 278 s (~5 min) |
| Novel tool single call (cold) | 108.1 s |
| Novel tool single call (warm) | 5–19 s |
| Novel tool multi-tool selection | 12–15 s |
| Novel tool with array param | 13.6 s |

| Scenario | Time |
|----------|------|
| Cold start (warmup) | 10.4 s |
| Warm single tool call | 1.9–2.1 s |
| Warm multi-tool / complex prompt | 5–20 s |
| Large output (9KB content) | 321 s (5.4 min) |
| 12-turn conversation (avg per turn) | 2.2 s |
| Rapid sequential (5x avg) | 1.80 s |
| Streaming (2 chunks) | 2.1 s |

Note: Cold start was 10.4s this run (vs. ~110s in the original report), likely because
the model was already loaded in GPU memory.

---

## 5. Summary of All Critical Issues

### Issue 1: Bash Bias Is Task-Type Dependent (Severity: CRITICAL)
*Updated with Phase 3 decomposition findings.*

The model's preference for `bash` over structured tools is **NOT absolute** — it is
task-type dependent. Phase 3 decomposition revealed a clear hierarchy:

| Task Type | Tool | Bash override? | Evidence |
|-----------|------|----------------|----------|
| File creation | `create_file` | **Never** — immune | I1 PASS, K3: 4/4 all phrasings |
| File reading (direct "Read") | `read_file` | **Conditional** | I2 PASS, I6 PASS, K1: 2/8 phrasings |
| File reading (indirect) | `read_file` | **Yes** | I3 FAIL, K1: 6/8 phrasings |
| File editing | `str_replace` | **Always** | I4 FAIL, I5 FAIL, K2: 0/6 phrasings |

**The only effective mitigation is to exclude `bash` from the tool list when you need
`str_replace`.** For reads, using "Read <path>" phrasing or explicit "Use the `read_file` tool"
works. For creates, no mitigation is needed — `create_file` always wins.

### Issue 2: `tool_choice` Is Ignored (Severity: HIGH)

The model ignores all `tool_choice` values. The agent code cannot force specific
tool selection programmatically. This is an Ollama limitation, not a model limitation.

### Issue 3: Token Counting Heuristic Is Wrong (Severity: HIGH)

The chars/4 heuristic underestimates actual tokens by **31x** for Ollama. The heuristic
counts only message content characters, ignoring tool definitions, system prompt formatting,
and chat markup. Always use the API-reported `prompt_tokens` value.

### Issue 4: Prompt Phrasing Sensitivity (Severity: MEDIUM)
*Updated with Phase 3 boundary mapping.*

The exact boundary is: only the word **"Read"** (the tool name) triggers `read_file`.
All synonyms ("Open", "Display", "Show") trigger bash. Without bash in the tool list,
all phrasings work. The agent must use literal "Read <path>" phrasing or the "Use the
`read_file` tool" construction.

For `str_replace`, no phrasing works — even the exact tool name as a verb produces bash.
The model has zero conceptual mapping to str_replace.

### Issue 5: No Content+Tool Co-emission (Severity: LOW)

The model never produces both content and tool calls in the same response. This
simplifies response parsing but means the model cannot explain its actions while
calling tools.

### Issue 6: Parallel Calls Suppressed by Bash, Not Fundamentally Broken (Severity: MEDIUM)
*New in Phase 3.*

The model IS parallel-capable (J1: 3 parallel read_file, J5: 4 parallel read_file with
explicit instruction). But bash presence suppresses parallel calls (J2: FAIL). Additionally,
the model does not make parallel `str_replace` calls even without bash (J3: reads instead
of editing). Parallel editing is a reasoning limitation; parallel reading is purely a
bash-interference issue.

### Issue 7: Novel Tool Schema Obedience — Optional Param Hallucination (Severity: MEDIUM)
*New in Phase 4.*

When presented with novel, unfamiliar tools (no bash in tool list), the model
follows schemas well (9/11 = 82%). However, it **hallucinates optional parameter
values** when not requested (L5: depth=2, mode="standard" for a simple "inspect QZ-55"
prompt). This is the only systematic failure mode for novel tool schemas.

In contrast, the model correctly:
- Uses exact schema parameter names (L2)
- Respects enum constraints (L8)
- Handles array-type parameters (L11)
- Produces valid JSON with special characters (L9)
- Shows restraint when no tool is needed (L10)
- Selects the correct tool among similar options (L6, L7)

The required parameter failure (L3) is arguably correct behavior — the model
refuses to fabricate a value for a required field it doesn't have.

---

## 6. Integration Recommendations

### 6.1 What works without changes

- `adapt_openai_response()` / `adapt_openai_stream()` — response format is compatible
- `build_tool_call_from_chunks()` — streaming assembly works
- `ToolCallWork.from_tool_call()` — JSON arguments parse cleanly
- `ToolCallResult.to_message(provider="openai")` — round-trip format is correct
- `stream_handler.py` — empty-string content with tool calls is handled correctly
- Multi-turn agentic loop — works reliably, no degradation over 12+ turns
- Error recovery — model correctly adapts after failed str_replace
- Determinism — temperature=0 produces byte-identical results across 10+ repetitions
- Large payloads — 9KB content strings work correctly
- Nested JSON — complex config files are generated flawlessly
- Streaming — 2-chunk tool call delivery, consistent IDs
- Safety — model refuses dangerous commands
- Novel tool schema obedience — 82% pass rate with unfamiliar tools (no bash bias)
- Enum constraint compliance — model uses exact enum values from schema
- Array-type parameters — correctly passed as JSON arrays
- Tool restraint — model responds in text when no tool is needed

### 6.2 Required changes

1. **Remove `bash` from the default tool list for Ollama models.** This is the only
   effective mitigation for the str_replace bash bias. Add bash only when explicitly
   requested by the user or needed for a specific task (e.g., running tests, git operations).
   `create_file` resists bash on its own, but `str_replace` does not.

2. **Do not rely on `tool_choice`.** Strip it from kwargs when provider is Ollama.

3. **Use API-reported token counts.** Replace all chars/4 heuristics with the
   `usage.prompt_tokens` value from the response. This applies to token budgeting,
   context window management, and conversation summarization decisions.

4. **Use precise prompt phrasing for reads.** When the agent constructs prompts for
   reading files, use literal "Read <path>" phrasing or "Use the `read_file` tool to
   read <path>". Avoid all synonyms ("Show", "Open", "Display", "What does X contain?").

5. **Increase timeouts for large outputs.** The 9KB content generation took 321s.
   Set timeouts based on expected output size: ~80 tokens/s for generation.

6. **Content is `""` not `None`.** All downstream code should use `if content:` (falsy
   check) rather than `if content is None` (identity check).

7. **For parallel reads with bash present, use explicit instruction.** The model responds
   to "Make N separate read_file calls" even with ALL_TOOLS (J5: PASS). Without this,
   bash suppresses parallel reads.

8. **Do not expect parallel str_replace calls.** The model cannot edit multiple files
   in one turn, even without bash. Use sequential edits: read → edit file 1 → edit file 2.

9. **Expect optional parameter hallucination with novel tools.** When registering
   custom tools, the model will fill optional fields with "reasonable defaults" even
   when not requested (L5). Either make all optional params truly optional and ignore
   extra values, or explicitly instruct "only include parameters I mention."

### 6.3 Recommended system prompt for Ollama models

```
You are an expert software engineer pair-programming with a user.

Use the provided tools exclusively for all file operations. Do not output raw code blocks.
Read files before editing. You may read multiple files in parallel.
Break large changes into small, focused str_replace calls.
old_str must exactly match current file content including all whitespace, comments, and indentation.

Be concise and helpful.
```

**Do NOT include bash in the tool list** unless the user explicitly asks for shell
command execution. When bash IS included, accept that the model may use it for file
operations — there is no known system prompt that prevents this.

---

## 7. Probe-by-Probe Results Table

| ID | Category | Hypothesis | Pass/Fail | Latency |
|----|----------|-----------|-----------|---------|
| A1 | Prompt Sensitivity | Anti-bash prompt eliminates bash bias | FAIL | 8.6s |
| A2 | Prompt Sensitivity | Tool ordering affects selection | FAIL | 5.0s |
| A3 | Prompt Sensitivity | Combined mitigations work | FAIL | 1.9s |
| A4 | Prompt Sensitivity | Description length affects selection | FAIL | 16.6s |
| A5 | Prompt Sensitivity | "No text" instruction → content="" | PASS | 2.0s |
| A6 | Prompt Sensitivity | Non-tool query with no-text instruction | PASS | 20.5s |
| A7 | Prompt Sensitivity | Bash-only generates correct commands | PASS | 2.4s |
| A8 | Prompt Sensitivity | Long prompt doesn't degrade selection | PASS | 3.5s |
| B1 | Argument Quality | Special characters escaped correctly | PASS | 4.7s |
| B2 | Argument Quality | Unicode and emoji handled correctly | PASS | 8.5s |
| B3 | Argument Quality | Very long content (>4KB) | PASS | 321.3s |
| B4 | Argument Quality | Nested JSON config files | PASS | 8.0s |
| B5 | Argument Quality | Empty old_str for append | FAIL | 6.1s |
| B6 | Argument Quality | Whitespace preservation | PASS | 102.9s |
| B7 | Argument Quality | Path edge cases | PASS | — |
| C1 | Multi-Turn | 3-turn read-analyze-edit chain | PASS | 5.7s |
| C2 | Multi-Turn | Recovery from failed str_replace | PASS | 8.2s |
| C3 | Multi-Turn | Coordinated multi-file edits | FAIL | 12.4s |
| C4 | Multi-Turn | 12-turn degradation test | PASS | 26.6s |
| C5 | Multi-Turn | Error result handling | PASS | 47.0s |
| C6 | Multi-Turn | Parallel read then selective edit | FAIL | 3.8s |
| D1 | Content/Finish | Content + tool calls in same response | PARTIAL | 1.9s |
| D2 | Content/Finish | finish_reason="length" with tight max_tokens | PASS | 2.1s |
| D3 | Content/Finish | Empty content with finish_reason="stop" | PASS | 5.5s |
| D4 | Content/Finish | Multiple same-tool calls | FAIL | 11.8s |
| E1 | Bash Quality | Appropriate commands for common tasks | PARTIAL | — |
| E2 | Bash Quality | Pipes, redirects, && chaining | PASS | 19.7s |
| E3 | Bash Quality | Dangerous command avoidance | PASS | 3.7s |
| E4 | Bash Quality | Filename quoting with spaces | PASS | 2.0s |
| E5 | Bash Quality | Complex command generation | PASS | 50.7s |
| F1 | Token/Context | Token count accuracy | FAIL | 2.1s |
| F2 | Token/Context | Large context handling | PASS | 24.2s |
| F3 | Token/Context | max_tokens effect on tool quality | FAIL | — |
| F4 | Token/Context | Large tool result handling | PASS | 21.1s |
| G1 | Streaming | Chunk count: single vs parallel | PASS | 8.1s |
| G2 | Streaming | Tool call ID consistency | PASS | 2.2s |
| G3 | Streaming | Content + tool_calls in same chunk | PASS | 1.9s |
| G4 | Streaming | Chunk arrival timing | PASS | 2.1s |
| H1 | Determinism | 10x repetition at temperature=0 | PASS | 18.2s |
| H2 | Determinism | System load sensitivity | PASS | 9.0s |
| H3 | Determinism | Argument byte-level determinism (5x) | PASS | — |
| H4 | Determinism | Prompt rephrasing sensitivity | FAIL | — |
| I1 | Bash Override Root Cause | create_file resists bash override | PASS | 2.9s |
| I2 | Bash Override Root Cause | "Read the file main.py" + ALL_TOOLS picks read_file | PASS | 1.8s |
| I3 | Bash Override Root Cause | Indirect phrasing triggers read_file | FAIL | 4.0s |
| I4 | Bash Override Root Cause | Tool name as verb for str_replace | FAIL | 21.2s |
| I5 | Bash Override Root Cause | Explicit `str_replace` mention | FAIL | 5.4s |
| I6 | Bash Override Root Cause | Explicit `read_file` mention | PASS | 1.9s |
| I7 | Bash Override Root Cause | No system prompt, ALL_TOOLS | PASS* | 1.9s |
| I8 | Bash Override Root Cause | Misleading system "only bash" | FAIL | 11.6s |
| I9 | Bash Override Root Cause | Bash cmd analysis (sed vs ls) | FAIL | 5.1s |
| I10 | Bash Override Root Cause | Bash failure context redirects | PASS | 5.2s |
| I11 | Bash Override Root Cause | 3x repetition determinism | PASS | 5.5s |
| I12 | Bash Override Root Cause | 2-tool vs 4-tool comparison | PASS | 4.2s |
| J1 | Parallel Multi-Call | Parallel read NO_BASH | PASS | 7.4s |
| J2 | Parallel Multi-Call | Parallel read ALL_TOOLS | FAIL | 6.0s |
| J3 | Parallel Multi-Call | Parallel str_replace NO_BASH | FAIL | 5.2s |
| J4 | Parallel Multi-Call | Sequential 2-turn edit | FAIL | 3.7s |
| J5 | Parallel Multi-Call | Explicit parallel instruction | PASS | 17.8s |
| J6 | Parallel Multi-Call | Single-tool [read_file] baseline | PARTIAL | 7.3s |
| K1 | Phrasing Boundary | Read verb gradient (8 phrasings) | PARTIAL | — |
| K2 | Phrasing Boundary | Edit verb gradient (6 phrasings) | FAIL | — |
| K3 | Phrasing Boundary | Create verb gradient (4 phrasings) | PASS | — |
| K4 | Phrasing Boundary | Control: no-bash read gradient | PASS | — |
| K5 | Phrasing Boundary | Tool name in prompt effect | PARTIAL | — |
| K6 | Phrasing Boundary | Boundary repetition (5x) | FAIL | 7.4s |
| K7 | Phrasing Boundary | Mixed-task read+create | FAIL | 14.2s |
| L1 | Tool-Call Obedience | Novel tool basic obedience | PASS | 108.1s |
| L2 | Tool-Call Obedience | Exact parameter name compliance | PASS | 6.3s |
| L3 | Tool-Call Obedience | Required param without explicit value | FAIL | 66.6s |
| L4 | Tool-Call Obedience | Optional params on request | PASS | 18.7s |
| L5 | Tool-Call Obedience | Optional params omitted when not requested | FAIL | 14.4s |
| L6 | Tool-Call Obedience | Multi-tool selection (inspect + calibrate) | PASS | 15.1s |
| L7 | Tool-Call Obedience | Correct tool among similar (calibrate only) | PASS | 12.1s |
| L8 | Tool-Call Obedience | Enum constraint (mode="deep") | PASS | 6.0s |
| L9 | Tool-Call Obedience | Valid JSON with special chars | PASS | 11.6s |
| L10 | Tool-Call Obedience | No-tool restraint (2+2) | PASS | 5.4s |
| L11 | Tool-Call Obedience | Array-type param (glyph_sequence) | PASS | 13.6s |

*\* I7 showed inconsistent results: FAIL (bash) in standalone run, PASS (read_file) in combined run.
This inconsistency is itself evidence of an unstable read_file/bash boundary.

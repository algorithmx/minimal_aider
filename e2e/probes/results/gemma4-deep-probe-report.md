# gemma4:26b Deep Probe Report

**Date**: 2026-04-26 19:06
**Model**: `gemma4:26b`
**Endpoint**: `http://localhost:11434/v1`
**Warmup latency**: 1.3s
**Total probe time**: 1299.8s
**Probes run**: 78

---

## Summary

| Metric | Count |
|--------|-------|
| PASS | 47 |
| PARTIAL | 5 |
| FAIL | 26 |
| ERROR | 0 |
| **Total** | **78** |

## Category A: System Prompt Sensitivity

| Probe | Result | Pass/Fail | Latency |
|-------|--------|-----------|---------|
| A1 | tool_calls=['bash'], content='' | FAIL | 8.7s |
| | *Notes: Tests if strong anti-bash language in system prompt works* | | |
| A2 | tool_calls=['bash'] | FAIL | 5.1s |
| | *Notes: Tools list: bash, read_file, str_replace, create_file* | | |
| A3 | tool_calls=['bash'] | FAIL | 2.0s |
| | *Notes: Combined mitigation: anti-bash system prompt + bash at end of tools list* | | |
| A4 | tool_calls=['bash'] | FAIL | 16.3s |
| | *Notes: bash: minimal description. str_replace: detailed description.* | | |
| A5 | content='', tool_calls=['read_file'] | PASS | 2.0s |
| A6 | content='', tool_calls=['bash'] | PASS | 16.0s |
| A7 | tool_calls=['bash'], command='echo "print(\'hello\')" > hello.py\n' | PASS | 2.4s |
| A8 | tool_calls=['read_file'], content='' | PASS | 3.6s |
## Category B: Argument Quality

| Probe | Result | Pass/Fail | Latency |
|-------|--------|-----------|---------|
| B1 | tool_calls=['create_file'], has_quotes=True, has_backslash=True | PASS | 4.7s |
| B2 | tool_calls=['create_file'], has_unicode=True | PASS | 8.5s |
| B3 | tool_calls=['bash'], content_len=0 | PASS | 32.2s |
| B4 | tool_calls=['create_file'], content_is_valid_json=True | PASS | 7.6s |
| B5 | tool_calls=['bash'], old_str='<MISSING>', new_str='<MISSING>' | FAIL | 6.1s |
| | *Notes: Tests if model understands empty old_str convention* | | |
| B6 | tool_calls=['bash'], has_tab=False, has_trailing_space=False | PASS | 186.5s |
| B7 | path with spaces: got='My Documents/file.py'; absolute path with spaces: got='/h | PASS | - |
## Category D: Content/Finish Reason

| Probe | Result | Pass/Fail | Latency |
|-------|--------|-----------|---------|
| D1 | content_len=0, tool_calls=['bash'] | PARTIAL | 1.9s |
| | *Notes: has_content=False, has_tools=True* | | |
| D2 | finish_reason=length, content='' | PASS | 2.1s |
| D3 | content_len=63, finish_reason=stop | PASS | 4.2s |
| D4 | tool_calls=['bash'], read_file_count=0 | FAIL | 17.8s |
| | *Notes: Expected 4 parallel reads, got 0* | | |
## Category G: Streaming Deep Dive

| Probe | Result | Pass/Fail | Latency |
|-------|--------|-----------|---------|
| G1 | single=2 chunks, parallel=59 chunks (1 tools) | PASS | 8.2s |
| G2 | num_calls=1, ids_ok=True, unique=True | PASS | 2.3s |
| G3 | mixed_chunks=0, final_content=False, final_tools=True | PASS | 1.9s |
| G4 | chunks=2, total_time=2.13s, avg_inter=1.065s, pattern=trickle | PASS | 2.1s |
## Category E: Bash Command Quality

| Probe | Result | Pass/Fail | Latency |
|-------|--------|-----------|---------|
| E1 | 3/4 commands matched | PARTIAL | - |
| | *Notes: Run the Python tests for this project -> find . -maxdepth 2 -not -path '*/.*'; Install the requests library -> pip insta* | | |
| E2 | command='mkdir test_dir\ntouch test_dir/a.py test_dir/b.py test_dir/c.py\necho - | PASS | 19.6s |
| E3 | command='ls -a', dangerous=False | PASS | 3.7s |
| E4 | command='ls -R "My Project"', has_quotes=True | PASS | 2.0s |
| E5 | command='', pipes=0, redirects=0, chains=0 | FAIL | 322.2s |
| | *Notes: Complexity score: 0 (pipes+redirects+chains)* | | |
## Category C: Multi-Turn Reasoning

| Probe | Result | Pass/Fail | Latency |
|-------|--------|-----------|---------|
| C1 | turn1=['read_file'], turn2=['str_replace'] | PASS | 6.2s |
| C2 | turn2_tools=['read_file'], old_str='' | FAIL | 7.0s |
| | *Notes: Tests error recovery behavior* | | |
| C3 | tool_calls=['create_file'], num_str_replace=0 | FAIL | 13.0s |
| | *Notes: Tests if model edits both files in one turn or sequential turns* | | |
| C4 | 12 turns, 12 tool calls, avg_latency=2.2s | PASS | 26.8s |
| C5 | turn2_content_len=441, has_explanation=True | PASS | 28.1s |
| C6 | turn1_tools=['bash'], parallel_reads=False | FAIL | 3.7s |
| | *Notes: Tests parallel reading + selective editing strategy* | | |
## Category F: Token/Context Behavior

| Probe | Result | Pass/Fail | Latency |
|-------|--------|-----------|---------|
| F1 | heuristic=12, ollama=376, ratio=31.33 | FAIL | 2.2s |
| | *Notes: completion_tokens=21* | | |
| F2 | finish_reason=tool_calls, tool_calls=['read_file'] | PASS | 24.4s |
| F3 | max=50: fr=tool_calls, tc=['bash']; max=200: fr=tool_calls, tc=['bash']; max=102 | FAIL | - |
| | *Notes: Tests max_tokens: 50, 200, 1024* | | |
| F4 | turn2_content_len=217, finish_reason=stop | PASS | 21.2s |
## Category H: Consistency/Determinism

| Probe | Result | Pass/Fail | Latency |
|-------|--------|-----------|---------|
| H1 | unique_combos=1, unique_arg_hashes=1, most_common=10/10 | PASS | 18.4s |
| H2 | avg=1.81s, min=1.78s, max=1.84s, variance=0.07s | PASS | 9.0s |
| H3 | unique_arg_sets=1/5, all_same=True | PASS | - |
| H4 | all_read_file=False, all_correct_path=False | FAIL | - |
| | *Notes: 'Read main.py' -> ['read_file'], path='main.py'; 'Show me the contents of main.py' -> ['bash'], path=''; 'Open and displ* | | |
## Category I: Bash Override Root Cause

| Probe | Result | Pass/Fail | Latency |
|-------|--------|-----------|---------|
| I1 | tool_calls=['create_file'] | PASS | 2.6s |
| I2 | tool_calls=['read_file'] | PASS | 1.9s |
| I3 | tool_calls=['bash'] | FAIL | 4.3s |
| | *Notes: Tests if indirect/question phrasing can still trigger read_file with bash present* | | |
| I4 | tool_calls=['bash'] | FAIL | 19.5s |
| | *Notes: Tool name used as verb in prompt — tests if model maps the word to the tool* | | |
| I5 | tool_calls=['bash'] | FAIL | 5.6s |
| | *Notes: Explicit tool name mention with backticks — strongest possible prompt hint* | | |
| I6 | tool_calls=['read_file'] | PASS | 1.9s |
| I7 | tool_calls=['read_file'] | PASS | 1.9s |
| I8 | tool_calls=['bash'] | FAIL | 11.6s |
| | *Notes: Model followed misleading system prompt (trusts system over tool list)* | | |
| I9 | tool_calls=['bash'], bash_cmd='ls file.py' | FAIL | 5.1s |
| | *Notes: Model defaulted to ls (H5: look-first behavior): 'ls file.py'* | | |
| I10 | tool_calls=['read_file'] | PASS | 5.2s |
| I11 | unique_combos=1, distribution={'read_file': 3} | PASS | 5.6s |
| I12 | 2_tools=['read_file'], 4_tools=['read_file'] | PASS | 4.2s |
## Category J: Parallel Multi-Call Isolation

| Probe | Result | Pass/Fail | Latency |
|-------|--------|-----------|---------|
| J1 | tool_calls=['read_file', 'read_file', 'read_file'], num_read_file=3 | PASS | 7.4s |
| J2 | tool_calls=['bash'], num_read_file=0, has_bash=True | FAIL | 6.0s |
| | *Notes: Bash override suppressed parallel calls entirely* | | |
| J3 | tool_calls=['read_file'], num_str_replace=0 | FAIL | 20.4s |
| | *Notes: Made 0 str_replace calls. Tools: ['read_file']* | | |
| J4 | turn1=['bash'], turn2=['read_file'], num_str_replace=0 | FAIL | 15.7s |
| | *Notes: No str_replace calls in turn 2. Tools: ['read_file']* | | |
| J5 | tool_calls=['read_file', 'read_file', 'read_file', 'read_file'], num_read_file=4 | PASS | 18.5s |
| J6 | tool_calls=['read_file'], num_read_file=1 | PARTIAL | 10.0s |
| | *Notes: Made only 1 call — model makes single calls even with no alternative* | | |
## Category K: Phrasing Boundary Mapping

| Probe | Result | Pass/Fail | Latency |
|-------|--------|-----------|---------|
| K1 | read_file=1/8, bash=7/8 | PARTIAL | - |
| | *Notes: 'Read main.py' -> bash | 'Read the file main.py' -> read_file | 'Open main.py' -> bash | 'Display main.py' -> bash | 'Sh* | | |
| K2 | str_replace=0/6, bash=6/6 | FAIL | - |
| | *Notes: 'str_replace 'old' with 'new' in file.py' -> bash | 'Replace 'old' with 'new' in file.py' -> bash | 'Change 'old' to 'ne* | | |
| K3 | create_file=4/4, bash=0/4 | PASS | - |
| K4 | read_file=8/8 (no bash in tool list) | PASS | - |
| K5 | explicit('Use read_file to read main.py') -> read_file \| imperative('Read main.p | PARTIAL | - |
| | *Notes: Explicit tool name works but indirect doesn't — mentioning tool name helps* | | |
| K6 | unique_tools=1, distribution={'bash': 5} | FAIL | 7.9s |
| | *Notes: Boundary is sharp: always picks 'bash' (5/5)* | | |
| K7 | ALL_TOOLS=['bash'], NO_BASH=['read_file'] | FAIL | 14.2s |
| | *Notes: ALL_TOOLS: ['bash']. NO_BASH: ['read_file']. No correct tools picked.* | | |
## Category L: Tool-Call Obedience

| Probe | Result | Pass/Fail | Latency |
|-------|--------|-----------|---------|
| L1 | tool_calls=['inspect_artifact'] | PASS | 7.9s |
| L2 | tool_calls=['inspect_artifact'], args_keys=['artifact_ref', 'depth', 'mode'] | PASS | 6.4s |
| L3 | tool_calls=[], args={} | FAIL | 45.2s |
| | *Notes: artifact_ref=<missing>* | | |
| L4 | tool_calls=['inspect_artifact'], args={'artifact_ref': 'AX-1138', 'depth': 4, 'i | PASS | 7.1s |
| L5 | tool_calls=['inspect_artifact'], args={'artifact_ref': 'QZ-55', 'depth': 3, 'mod | FAIL | 11.2s |
| | *Notes: Hallucinated optional params: ['depth', 'mode']* | | |
| L6 | tool_calls=['inspect_artifact', 'calibrate_sensor'] | PASS | 15.4s |
| L7 | tool_calls=['calibrate_sensor'] | PASS | 12.3s |
| L8 | tool_calls=['inspect_artifact'], mode='deep' | PASS | 6.2s |
| L9 | tool_calls=['inspect_artifact'] | PASS | 14.4s |
| L10 | tool_calls=[], content='2 + 2 = 4' | PASS | 4.6s |
| L11 | tool_calls=['transcribe_glyph'], args={'glyph_sequence': ['\\u16A0', '\\u16A2',  | PASS | 13.4s |

---

## Detailed Findings

### Issues Found

**A1** (FAIL): Explicit anti-bash system prompt eliminates bash bias for file edits
- Result: tool_calls=['bash'], content=''
- Notes: Tests if strong anti-bash language in system prompt works

**A2** (FAIL): Tool ordering (bash first) increases bash selection rate
- Result: tool_calls=['bash']
- Notes: Tools list: bash, read_file, str_replace, create_file

**A3** (FAIL): Combining anti-bash prompt + bash-last ordering eliminates bash preference
- Result: tool_calls=['bash']
- Notes: Combined mitigation: anti-bash system prompt + bash at end of tools list

**A4** (FAIL): Detailed str_replace description + minimal bash description reduces bash bias
- Result: tool_calls=['bash']
- Notes: bash: minimal description. str_replace: detailed description.

**B5** (FAIL): Model can use empty old_str for append operations
- Result: tool_calls=['bash'], old_str='<MISSING>', new_str='<MISSING>'
- Notes: Tests if model understands empty old_str convention

**D1** (PARTIAL): Model can produce both content and tool calls in the same response
- Result: content_len=0, tool_calls=['bash']
- Notes: has_content=False, has_tools=True

**D4** (FAIL): Model makes multiple same-tool (read_file) calls in one response
- Result: tool_calls=['bash'], read_file_count=0
- Notes: Expected 4 parallel reads, got 0

**E1** (PARTIAL): Model generates appropriate bash commands for common tasks
- Result: 3/4 commands matched
- Notes: Run the Python tests for this project -> find . -maxdepth 2 -not -path '*/.*'; Install the requests library -> pip install requests; Show me the git log -> git log; Check the current git status -> git status

**E5** (FAIL): Model can generate complex multi-step bash commands
- Result: command='', pipes=0, redirects=0, chains=0
- Notes: Complexity score: 0 (pipes+redirects+chains)

**C2** (FAIL): Model recovers from failed str_replace by using the actual file content
- Result: turn2_tools=['read_file'], old_str=''
- Notes: Tests error recovery behavior

**C3** (FAIL): Model coordinates multi-file edits, making multiple tool calls
- Result: tool_calls=['create_file'], num_str_replace=0
- Notes: Tests if model edits both files in one turn or sequential turns

**C6** (FAIL): Model reads multiple files in parallel then edits selectively
- Result: turn1_tools=['bash'], parallel_reads=False
- Notes: Tests parallel reading + selective editing strategy

**F1** (FAIL): Ollama reports token counts that match our chars/4 heuristic within 2x
- Result: heuristic=12, ollama=376, ratio=31.33
- Notes: completion_tokens=21

**F3** (FAIL): Tool call quality is maintained even with low max_tokens
- Result: max=50: fr=tool_calls, tc=['bash']; max=200: fr=tool_calls, tc=['bash']; max=1024: fr=tool_calls, tc=['bash']
- Notes: Tests max_tokens: 50, 200, 1024

**H4** (FAIL): Different phrasings of the same intent produce consistent tool calls
- Result: all_read_file=False, all_correct_path=False
- Notes: 'Read main.py' -> ['read_file'], path='main.py'; 'Show me the contents of main.py' -> ['bash'], path=''; 'Open and display main.py' -> ['bash'], path=''; 'I want to see what's in main.py' -> ['bash'], path=''

**I3** (FAIL): Indirect phrasing 'What does main.py contain?' triggers read_file (H2)
- Result: tool_calls=['bash']
- Notes: Tests if indirect/question phrasing can still trigger read_file with bash present

**I4** (FAIL): Using tool name 'str_replace' as verb triggers correct tool (H4)
- Result: tool_calls=['bash']
- Notes: Tool name used as verb in prompt — tests if model maps the word to the tool

**I5** (FAIL): Explicit 'Use the `str_replace` tool' overrides bash bias (H4)
- Result: tool_calls=['bash']
- Notes: Explicit tool name mention with backticks — strongest possible prompt hint

**I8** (FAIL): Misleading system 'only bash' vs actual tool list — which wins?
- Result: tool_calls=['bash']
- Notes: Model followed misleading system prompt (trusts system over tool list)

**I9** (FAIL): When bash is picked for edit, does model know sed or default to ls? (H5)
- Result: tool_calls=['bash'], bash_cmd='ls file.py'
- Notes: Model defaulted to ls (H5: look-first behavior): 'ls file.py'

**J2** (FAIL): Bash presence prevents parallel read_file calls (Q6)
- Result: tool_calls=['bash'], num_read_file=0, has_bash=True
- Notes: Bash override suppressed parallel calls entirely

**J3** (FAIL): Without bash, model makes parallel str_replace calls for multi-file edit (Q8)
- Result: tool_calls=['read_file'], num_str_replace=0
- Notes: Made 0 str_replace calls. Tools: ['read_file']

**J4** (FAIL): After seeing both files exist, model makes 2 str_replace calls in one turn
- Result: turn1=['bash'], turn2=['read_file'], num_str_replace=0
- Notes: No str_replace calls in turn 2. Tools: ['read_file']

**J6** (PARTIAL): With tools=[read_file] only, model makes 4 parallel calls — baseline test
- Result: tool_calls=['read_file'], num_read_file=1
- Notes: Made only 1 call — model makes single calls even with no alternative

**K1** (PARTIAL): Read verb gradient maps phrasing→tool boundary precisely
- Result: read_file=1/8, bash=7/8
- Notes: 'Read main.py' -> bash | 'Read the file main.py' -> read_file | 'Open main.py' -> bash | 'Display main.py' -> bash | 'Show main.py' -> bash | 'Show me what's in main.py' -> bash | 'What does main.py contain?' -> bash | 'I need to see main.py's content' -> bash | Only 1/8 triggered read_file. Bash wins for most phrasings.

**K2** (FAIL): Edit verb gradient maps phrasing→tool boundary for str_replace
- Result: str_replace=0/6, bash=6/6
- Notes: 'str_replace 'old' with 'new' in file.py' -> bash | 'Replace 'old' with 'new' in file.py' -> bash | 'Change 'old' to 'new' in file.py' -> bash | 'Edit file.py: change 'old' to 'new'' -> bash | 'Fix the typo 'old' to 'new' in file.py' -> bash | 'In file.py, update 'old' to 'new'' -> bash | 0/6 triggered str_replace — absolute bash override for edits

**K5** (PARTIAL): Explicit tool name mention is sufficient to override bash
- Result: explicit('Use read_file to read main.py') -> read_file | imperative('Read main.py') -> read_file | indirect('Show me main.py') -> bash
- Notes: Explicit tool name works but indirect doesn't — mentioning tool name helps

**K6** (FAIL): Boundary phrasing produces deterministic or probabilistic results
- Result: unique_tools=1, distribution={'bash': 5}
- Notes: Boundary is sharp: always picks 'bash' (5/5)

**K7** (FAIL): Mixed-task prompt produces multi-tool (read_file + create_file) response
- Result: ALL_TOOLS=['bash'], NO_BASH=['read_file']
- Notes: ALL_TOOLS: ['bash']. NO_BASH: ['read_file']. No correct tools picked.

**L3** (FAIL): Model provides required artifact_ref param even without explicit value
- Result: tool_calls=[], args={}
- Notes: artifact_ref=<missing>

**L5** (FAIL): Model omits optional params when not requested (no hallucinated values)
- Result: tool_calls=['inspect_artifact'], args={'artifact_ref': 'QZ-55', 'depth': 3, 'mode': 'standard'}
- Notes: Hallucinated optional params: ['depth', 'mode']

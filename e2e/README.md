# E2E Test Suite

## Runner: `e2e/run.py`
- Discovers tasks under `e2e/tasks/` — each is a dir with `task.json` + `prompt.txt` + `setup.py` + `verify.py`
- Spins up a temp dir, runs setup, invokes `aider` as subprocess with `--message`, then runs verify
- Default model: `glm-5` (via `ANTHROPIC_BASE_URL` in `e2e/.env`)
- Env: proxies stripped, `NO_COLOR=1` set

## Task Structure
Each task dir contains:
- `task.json` — metadata (description, category, difficulty, files_to_add, timeout, optional fields below)
- `prompt.txt` — the natural-language instruction sent to the agent via `--message`
- `setup.py` — receives `workdir` as argv[1], creates initial file state
- `verify.py` — receives `workdir` as argv[1], exits 0 on pass, non-zero on fail (prints "FAIL: ..." to stdout)

### `task.json` fields
| Field | Required | Description |
|-------|----------|-------------|
| `description` | yes | Human-readable task summary |
| `category` | yes | Grouping label (file_creation, bug_fix, code_edit, etc.) |
| `difficulty` | yes | Integer 1-2 |
| `files_to_add` | yes | List of files passed as positional args (editable) |
| `timeout` | no | Subprocess timeout in seconds (default: 120) |
| `model` | no | Override the default model |
| `provider` | no | Passed as `--provider` flag |
| `files_to_read` | no | List of files passed via `--read` (read-only to agent) |
| `cli_args` | no | List of arbitrary extra CLI flags (e.g. `["--dry-run"]`) |
| `ssh_host` | no | SSH remote host (requires `--enable-ssh-exec`) |
| `ssh_user` | no | SSH user |
| `ssh_key` | no | SSH private key path |
| `ssh_port` | no | SSH port |
| `env` | no | Dict of env var overrides (e.g. `OLLAMA_BASE_URL`) |

## Task List (17 total)

| # | Task | Category | Tests |
|---|------|----------|-------|
| 01 | create_file | file_creation | `create_file` tool from scratch |
| 02 | fix_bug | bug_fix | `str_replace` — off-by-one bug |
| 03 | edit_code | code_edit | `str_replace` — add optional parameter |
| 04 | create_subdir | file_creation | `create_file` into non-existent subdirectory |
| 05 | add_function | code_edit | `str_replace` — add function, preserve existing ones |
| 06 | syntax_error | bug_fix | `str_replace` — fix Python syntax error |
| 07 | multi_file_edit | multi_file | Move class between files, update imports |
| 08 | rename_refactor | refactor | Rename function, update all call sites |
| 09 | string_manipulation | bug_fix | Fix inverted string logic bugs |
| 10 | multi_step | multi_step | Create module + integrate with existing code |
| 11 | ssh_kernel_version | remote_exec | `ssh_exec` via Docker container |
| 12 | ollama_create_file | file_creation | Ollama/Gemma provider via OpenAI-compatible endpoint |
| 13 | delete_file | file_operations | `delete_file` tool, leave bystander untouched |
| 14 | rename_file | refactor | `rename_file` tool, update imports |
| 15 | bash_with_pipes | bash_exec | Bash grep+wc pipeline, write result to file |
| 16 | dry_run | mode | `--dry-run` prevents all file modification |
| 17 | read_only_file | file_access | `--read` flag — reference file untouched, content used |

## Known Flakiness
- **12_ollama_create_file**: Consistently fails — Ollama/Gemma model produces wrong function names. Not a code bug.
- **15_bash_with_pipes**: Non-deterministic — model sometimes ignores "Use the bash tool" instruction and tries read_file + Python instead. Inherent LLM variance.

## Dry-Run Bug (fixed)
The `--dry-run` flag was only half-wired: `ToolRuntime._post_process` skipped linting, but the actual file writes in `_edit_handler` (`write_text`, `delete_file`, `rename_file`) were never guarded. Fixed by adding early returns at each file-mutating operation when `self.dry_run` is True. Handlers still validate inputs (SEARCH match, existence checks) but return normal success messages without touching disk — the LLM sees success, nothing changes.

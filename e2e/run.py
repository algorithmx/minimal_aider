#!/usr/bin/env python
"""
E2E Benchmark Runner for minimal_aider.

Discovers task directories under tasks/, runs each through the agent,
verifies correctness, and reports results.

Usage:
    .venv/bin/python e2e/run.py                    # Run all tasks
    .venv/bin/python e2e/run.py 01_create_file      # Run specific task
    .venv/bin/python e2e/run.py --model glm-5.1     # Override model
    .venv/bin/python e2e/run.py --list               # List tasks
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
TASKS_DIR = Path(__file__).resolve().parent / "tasks"
AIDER_MODULE = "aider"
DEFAULT_MODEL = "glm-5"

# ── Colours ──────────────────────────────────────────────────────────────
GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
BOLD = "\033[1m"
RESET = "\033[0m"


def build_env():
    """Build a clean env: load e2e/.env, unset proxies."""
    env = os.environ.copy()

    # Load e2e/.env
    dotenv = Path(__file__).resolve().parent / ".env"
    if dotenv.exists():
        for line in dotenv.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key, val = key.strip(), val.strip().strip('"').strip("'")
            env[key] = val

    # Unset proxies and Claude Code auth tokens
    for k in [
        "HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
        "ALL_PROXY", "all_proxy", "no_proxy", "NO_PROXY",
        "ANTHROPIC_AUTH_TOKEN", "OPENAI_AUTH_TOKEN",
    ]:
        env.pop(k, None)

    return env


def discover_tasks(task_filter=None):
    """Discover task directories sorted by name."""
    tasks = sorted(
        d for d in TASKS_DIR.iterdir()
        if d.is_dir() and (d / "task.json").exists()
    )
    if task_filter:
        tasks = [t for t in tasks if task_filter in t.name]
    return tasks


def load_task(task_dir):
    """Load task metadata."""
    with open(task_dir / "task.json") as f:
        meta = json.load(f)
    meta["prompt"] = (task_dir / "prompt.txt").read_text().strip()
    return meta


def run_task(task_dir, meta, env, model=None, keep_tmp=False):
    """Run a single benchmark task. Returns dict with results."""
    with tempfile.TemporaryDirectory(prefix=f"e2e_{task_dir.name}_") as tmpdir:
        workdir = Path(tmpdir)

        # 1. Setup: create initial file state
        setup_script = task_dir / "setup.py"
        result = subprocess.run(
            [str(VENV_PYTHON), str(setup_script), str(workdir)],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode != 0:
            return {
                "name": task_dir.name,
                "status": "SETUP_FAILED",
                "detail": result.stderr[:500],
            }

        # 2. Build aider invocation
        model = model or meta.get("model") or DEFAULT_MODEL
        files_to_add = meta.get("files_to_add", [])
        aider_args = [
            str(VENV_PYTHON), "-m", AIDER_MODULE,
            "--model", model,
            "--message", meta["prompt"],
            "--yes-always",
            "--auto-confirm-bash",
            "--no-stream",
        ]

        # Add provider if specified (for Ollama / OpenAI-compatible endpoints)
        if meta.get("provider"):
            aider_args.extend(["--provider", meta["provider"]])
        for f in files_to_add:
            aider_args.append(str(workdir / f))

        # Add read-only files via --read
        for f in meta.get("files_to_read", []):
            aider_args.extend(["--read", str(workdir / f)])

        # Inject arbitrary extra CLI args from task.json
        for arg in meta.get("cli_args", []):
            aider_args.append(arg)

        # Add SSH args if task specifies remote exec
        if meta.get("ssh_host"):
            aider_args.extend(["--enable-ssh-exec"])
            aider_args.extend(["--ssh-host", meta["ssh_host"]])
            if meta.get("ssh_user"):
                aider_args.extend(["--ssh-user", meta["ssh_user"]])
            if meta.get("ssh_key"):
                aider_args.extend(["--ssh-key", meta["ssh_key"]])
            if meta.get("ssh_port"):
                aider_args.extend(["--ssh-port", str(meta["ssh_port"])])  # note: may need arg support
            aider_args.extend(["--auto-confirm-ssh"])

        # 3. Run the agent
        t0 = time.time()
        task_env = {**env, "NO_COLOR": "1"}
        # Apply per-task env overrides (e.g. for Ollama)
        for k, v in meta.get("env", {}).items():
            task_env[k] = v
        try:
            result = subprocess.run(
                aider_args,
                capture_output=True, text=True,
                timeout=meta.get("timeout", 120),
                cwd=str(workdir),
                env=task_env,
            )
        except subprocess.TimeoutExpired:
            return {
                "name": task_dir.name,
                "status": "TIMEOUT",
                "elapsed": time.time() - t0,
            }
        elapsed = time.time() - t0

        # 4. Verify correctness
        verify_script = task_dir / "verify.py"
        vresult = subprocess.run(
            [str(VENV_PYTHON), str(verify_script), str(workdir)],
            capture_output=True, text=True, timeout=30,
        )
        passed = vresult.returncode == 0

        result_data = {
            "name": task_dir.name,
            "status": "PASS" if passed else "FAIL",
            "elapsed": round(elapsed, 1),
            "verify_stdout": vresult.stdout.strip(),
            "verify_stderr": vresult.stderr.strip()[:500],
        }

        if not passed and keep_tmp:
            saved = str(workdir) + "_kept"
            shutil.copytree(tmpdir, saved)
            result_data["workdir"] = saved

        return result_data


def print_report(results):
    """Print a summary report."""
    print(f"\n{'='*60}")
    print(f"{BOLD} E2E Benchmark Results{' '*40}{RESET}")
    print(f"{'='*60}\n")

    pass_count = sum(1 for r in results if r["status"] == "PASS")
    total = len(results)

    for r in results:
        icon = {
            "PASS": f"{GREEN}PASS{RESET}",
            "FAIL": f"{RED}FAIL{RESET}",
            "TIMEOUT": f"{YELLOW}TIMEOUT{RESET}",
            "SETUP_FAILED": f"{RED}SETUP_FAILED{RESET}",
        }.get(r["status"], r["status"])
        elapsed = f" ({r.get('elapsed', '?')}s)" if "elapsed" in r else ""
        detail = ""
        if r["status"] == "FAIL" and r.get("verify_stderr"):
            detail = f"  — {r['verify_stderr'].splitlines()[0][:80]}"
        elif r["status"] == "FAIL" and r.get("verify_stdout"):
            detail = f"  — {r['verify_stdout'].splitlines()[0][:80]}"
        print(f"  {icon}{elapsed}  {r['name']}{detail}")

    print(f"\n{BOLD}Total: {pass_count}/{total} passed "
          f"({100*pass_count/total:.0f}%){RESET}\n")

    return 0 if pass_count == total else 1


def main():
    import argparse
    parser = argparse.ArgumentParser(description="E2E Benchmark Runner")
    parser.add_argument("tasks", nargs="*", help="Task name filters")
    parser.add_argument("--model", help="Override model (default: glm-5.1)")
    parser.add_argument("--list", action="store_true", help="List tasks and exit")
    parser.add_argument("--keep-tmp", action="store_true",
                        help="Keep temp dirs on failure for debugging")
    args = parser.parse_args()

    task_dirs = discover_tasks()
    if args.tasks:
        task_dirs = [
            t for t in task_dirs
            if any(f in t.name for f in args.tasks)
        ]

    if args.list:
        for td in task_dirs:
            meta = load_task(td)
            print(f"  {td.name}: {meta.get('description', '')}")
        return 0

    if not task_dirs:
        print("No tasks found.", file=sys.stderr)
        return 1

    env = build_env()
    model = args.model
    effective_model = model or DEFAULT_MODEL
    print(f"Running {len(task_dirs)} task(s) with default model={effective_model}...\n")

    results = []
    for td in task_dirs:
        meta = load_task(td)
        print(f"  → {td.name}: {meta.get('description', '')} ...", end=" ", flush=True)
        r = run_task(td, meta, env=env, model=model, keep_tmp=args.keep_tmp)
        results.append(r)
        icon = {"PASS": "✓", "FAIL": "✗", "TIMEOUT": "⏱", "SETUP_FAILED": "⚠"}.get(r["status"], "?")
        elapsed = f" ({r.get('elapsed', '?')}s)" if "elapsed" in r else ""
        print(f"{icon} {r['status']}{elapsed}")

    return print_report(results)


if __name__ == "__main__":
    sys.exit(main())

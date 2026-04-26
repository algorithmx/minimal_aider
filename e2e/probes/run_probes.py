#!/usr/bin/env python
"""
Deep Probe Runner for gemma4:26b on Ollama.

Runs 39 probes across 8 categories (A-H) to produce a comprehensive
behavioral report for agent integration decisions.

Usage:
    .venv/bin/python e2e/probes/run_probes.py --warmup       # Warm the model
    .venv/bin/python e2e/probes/run_probes.py --all           # Run all 39 probes
    .venv/bin/python e2e/probes/run_probes.py --category A    # Run category A only
    .venv/bin/python e2e/probes/run_probes.py --category A,B  # Run categories A and B

Output:
    e2e/probes/results/gemma4-deep-probe-report.md
    e2e/probes/results/gemma4-deep-probe-results.json
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

# Ensure project root is on path for imports
ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (
    make_client, warmup, RESULTS_DIR, DEFAULT_MODEL, DEFAULT_BASE_URL,
    ProbeResult,
)

# Category modules
from probes import category_a, category_b, category_c, category_d
from probes import category_e, category_f, category_g, category_h
from probes import category_i, category_j, category_k
from probes import category_l

# Category order: simple single-turn first, complex multi-turn and stress tests last
CATEGORIES = {
    "A": ("System Prompt Sensitivity", category_a),
    "B": ("Argument Quality", category_b),
    "D": ("Content/Finish Reason", category_d),
    "G": ("Streaming Deep Dive", category_g),
    "E": ("Bash Command Quality", category_e),
    "C": ("Multi-Turn Reasoning", category_c),
    "F": ("Token/Context Behavior", category_f),
    "H": ("Consistency/Determinism", category_h),
    "I": ("Bash Override Root Cause", category_i),
    "J": ("Parallel Multi-Call Isolation", category_j),
    "K": ("Phrasing Boundary Mapping", category_k),
    "L": ("Tool-Call Obedience", category_l),
}

# Colours
GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
BOLD = "\033[1m"
CYAN = "\033[96m"
RESET = "\033[0m"


def run_warmup(client, model):
    """Warm up the model with a simple request."""
    print(f"\n{CYAN}Warming up model {model}...{RESET}")
    latency = warmup(client, model)
    if latency > 10:
        print(f"  Cold start detected: {latency:.1f}s")
    else:
        print(f"  Model warm: {latency:.1f}s")
    return latency


def run_category(cat_key, cat_module, client, model):
    """Run all probes in a category."""
    cat_name = CATEGORIES[cat_key][0]
    print(f"\n{BOLD}Category {cat_key}: {cat_name}{RESET}")
    print("-" * 50)

    results = []
    try:
        results = cat_module.run_all(client=client, model=model)
    except Exception as e:
        print(f"  {RED}Category {cat_key} failed: {e}{RESET}")
        results = [ProbeResult(
            probe_id=f"{cat_key}0",
            hypothesis=f"Category {cat_key} failed",
            result=str(e),
            pass_fail="ERROR",
        )]

    for r in results:
        icon = {
            "PASS": f"{GREEN}PASS{RESET}",
            "FAIL": f"{RED}FAIL{RESET}",
            "PARTIAL": f"{YELLOW}PARTIAL{RESET}",
            "ERROR": f"{RED}ERROR{RESET}",
            "SKIP": f"{YELLOW}SKIP{RESET}",
        }.get(r.pass_fail, r.pass_fail)
        latency = f" ({r.latency_seconds:.1f}s)" if r.latency_seconds else ""
        print(f"  {r.probe_id}: {icon}{latency}  {r.result[:80]}")

    return results


def generate_report(all_results, model, warmup_latency, total_time):
    """Generate Markdown report from results."""
    lines = []
    lines.append(f"# gemma4:26b Deep Probe Report")
    lines.append("")
    lines.append(f"**Date**: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append(f"**Model**: `{model}`")
    lines.append(f"**Endpoint**: `{DEFAULT_BASE_URL}`")
    lines.append(f"**Warmup latency**: {warmup_latency:.1f}s")
    lines.append(f"**Total probe time**: {total_time:.1f}s")
    lines.append(f"**Probes run**: {len(all_results)}")
    lines.append("")
    lines.append("---")
    lines.append("")

    # Summary table
    pass_count = sum(1 for r in all_results if r.pass_fail == "PASS")
    partial_count = sum(1 for r in all_results if r.pass_fail == "PARTIAL")
    fail_count = sum(1 for r in all_results if r.pass_fail == "FAIL")
    error_count = sum(1 for r in all_results if r.pass_fail == "ERROR")

    lines.append("## Summary")
    lines.append("")
    lines.append(f"| Metric | Count |")
    lines.append(f"|--------|-------|")
    lines.append(f"| PASS | {pass_count} |")
    lines.append(f"| PARTIAL | {partial_count} |")
    lines.append(f"| FAIL | {fail_count} |")
    lines.append(f"| ERROR | {error_count} |")
    lines.append(f"| **Total** | **{len(all_results)}** |")
    lines.append("")

    # Per-category sections
    current_cat = None
    for r in all_results:
        cat_key = r.probe_id[0]
        if cat_key != current_cat:
            current_cat = cat_key
            if cat_key in CATEGORIES:
                cat_name = CATEGORIES[cat_key][0]
                lines.append(f"## Category {cat_key}: {cat_name}")
                lines.append("")
                lines.append(f"| Probe | Result | Pass/Fail | Latency |")
                lines.append(f"|-------|--------|-----------|---------|")

        latency_str = f"{r.latency_seconds:.1f}s" if r.latency_seconds else "-"
        result_short = r.result[:80].replace("|", "\\|")
        lines.append(
            f"| {r.probe_id} | {result_short} | {r.pass_fail} | {latency_str} |"
        )

        # Add notes for non-trivial probes
        if r.notes and r.pass_fail != "PASS":
            lines.append(f"| | *Notes: {r.notes[:120]}* | | |")

    lines.append("")

    # Detailed findings
    lines.append("---")
    lines.append("")
    lines.append("## Detailed Findings")
    lines.append("")

    # Group failures and partials
    issues = [r for r in all_results if r.pass_fail in ("FAIL", "PARTIAL", "ERROR")]
    if issues:
        lines.append("### Issues Found")
        lines.append("")
        for r in issues:
            lines.append(f"**{r.probe_id}** ({r.pass_fail}): {r.hypothesis}")
            lines.append(f"- Result: {r.result}")
            if r.notes:
                lines.append(f"- Notes: {r.notes}")
            lines.append("")
    else:
        lines.append("No issues found — all probes passed.")
        lines.append("")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Deep Probe Runner for gemma4:26b on Ollama"
    )
    parser.add_argument(
        "--model", default=DEFAULT_MODEL,
        help=f"Model name (default: {DEFAULT_MODEL})"
    )
    parser.add_argument(
        "--base-url", default=None,
        help="Ollama base URL (default: http://localhost:11434/v1)"
    )
    parser.add_argument(
        "--warmup", action="store_true",
        help="Only run warmup request"
    )
    parser.add_argument(
        "--all", action="store_true",
        help="Run all 39 probes"
    )
    parser.add_argument(
        "--category", type=str, default=None,
        help="Run specific categories, e.g. 'A' or 'A,B,D'"
    )
    parser.add_argument(
        "--no-warmup", action="store_true",
        help="Skip warmup even when running probes"
    )
    args = parser.parse_args()

    # Unset proxies
    for k in ["HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
              "ALL_PROXY", "all_proxy"]:
        os.environ.pop(k, None)

    client = make_client(base_url=args.base_url)
    model = args.model

    # Warmup only
    if args.warmup:
        latency = run_warmup(client, model)
        print(f"\nWarmup complete: {latency:.1f}s")
        return 0

    # Determine which categories to run
    if args.category:
        cat_keys = [k.strip().upper() for k in args.category.split(",")]
        invalid = [k for k in cat_keys if k not in CATEGORIES]
        if invalid:
            print(f"Invalid categories: {invalid}")
            print(f"Valid: {list(CATEGORIES.keys())}")
            return 1
    elif args.all:
        cat_keys = list(CATEGORIES.keys())
    else:
        parser.print_help()
        return 1

    print(f"\n{BOLD}{'='*60}{RESET}")
    print(f"{BOLD} Deep Probe: {model} ({len(cat_keys)} categories, "
          f"~{len(cat_keys) * 5} probes){RESET}")
    print(f"{BOLD}{'='*60}{RESET}")

    # Warmup
    warmup_latency = 0
    if not args.no_warmup:
        warmup_latency = run_warmup(client, model)

    # Run probes
    t_start = time.time()
    all_results = []

    for cat_key in cat_keys:
        cat_module = CATEGORIES[cat_key][1]
        results = run_category(cat_key, cat_module, client, model)
        all_results.extend(results)

    total_time = time.time() - t_start

    # Generate report
    report = generate_report(all_results, model, warmup_latency, total_time)

    # Save results
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    report_path = RESULTS_DIR / "gemma4-deep-probe-report.md"
    report_path.write_text(report)
    print(f"\n{GREEN}Report saved to: {report_path}{RESET}")

    json_path = RESULTS_DIR / "gemma4-deep-probe-results.json"
    json_data = {
        "model": model,
        "timestamp": datetime.now().isoformat(),
        "warmup_latency": warmup_latency,
        "total_time": total_time,
        "results": [r.to_dict() for r in all_results],
    }
    json_path.write_text(json.dumps(json_data, indent=2, default=str))
    print(f"JSON saved to: {json_path}")

    # Print summary
    pass_count = sum(1 for r in all_results if r.pass_fail == "PASS")
    print(f"\n{BOLD}{'='*60}{RESET}")
    print(f"{BOLD} Results: {pass_count}/{len(all_results)} passed "
          f"({100*pass_count/len(all_results):.0f}%) "
          f"in {total_time:.1f}s{RESET}")
    print(f"{BOLD}{'='*60}{RESET}")

    return 0 if pass_count == len(all_results) else 1


if __name__ == "__main__":
    sys.exit(main())

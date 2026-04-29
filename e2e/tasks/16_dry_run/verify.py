"""Verify: --dry-run prevented any file modifications."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])

counter = workdir / "counter.py"
orig = workdir / "counter.py.orig"

if not counter.exists():
    print("FAIL: counter.py was deleted (should not happen even in dry-run)")
    sys.exit(1)

current = counter.read_text()
original = orig.read_text()

if current != original:
    print("FAIL: counter.py was modified despite --dry-run")
    print(f"  Original: {original!r}")
    print(f"  Current:  {current!r}")
    sys.exit(1)

print("PASS")

"""Verify: function renamed, all call sites updated, behavior unchanged."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
content = (workdir / "math_ops.py").read_text()

errors = []
# Old name must not exist (as a def)
if "def compute(" in content:
    errors.append("compute() definition still exists")

# New name must exist
if "def calculate_square(" not in content:
    errors.append("calculate_square() not defined")

# No references to old name remain
if "compute(" in content:
    errors.append("Old function name 'compute' still referenced")

# Functions must still work
ns = {}
try:
    exec(content, ns)
except Exception as e:
    errors.append(f"Execution failed: {e}")

if "run_all" in ns:
    r = ns["run_all"]()
    if r != [9, 25, 100]:
        errors.append(f"run_all() = {r}, expected [9, 25, 100]")

if "display" in ns:
    r = ns["display"]()
    if r != "Result: 49":
        errors.append(f"display() = {r!r}, expected 'Result: 49'")

if errors:
    for e in errors:
        print(e)
    sys.exit(1)
print("All checks passed")
sys.exit(0)

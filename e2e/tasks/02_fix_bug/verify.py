"""Verify: average function returns correct results."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
ns = {}
exec((workdir / "stats.py").read_text(), ns)

errors = []
# Core check: the bug was dividing by len-1 instead of len
result = ns["average"]([1, 2, 3, 4, 5])
if result != 3.0:
    errors.append(f"average([1,2,3,4,5]) = {result}, expected 3.0")

result = ns["average"]([10, 20])
if result != 15.0:
    errors.append(f"average([10,20]) = {result}, expected 15.0")

# Other functions should still work
if ns["max_value"]([1, 5, 3]) != 5:
    errors.append("max_value broken")
if ns["min_value"]([1, 5, 3]) != 1:
    errors.append("min_value broken")

if errors:
    for e in errors:
        print(e)
    sys.exit(1)
print("All checks passed")
sys.exit(0)

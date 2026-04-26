"""Verify: check stats.py has correct functions."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
stats_file = workdir / "stats.py"

if not stats_file.exists():
    print("stats.py not found")
    sys.exit(1)

# Execute the file to get functions
ns = {}
exec(stats_file.read_text(), ns)

errors = []

# Test mean
if "mean" not in ns:
    errors.append("mean not defined")
else:
    result = ns["mean"]([1, 2, 3, 4, 5])
    if result != 3.0:
        errors.append(f"mean([1,2,3,4,5]) = {result}, expected 3.0")
    result = ns["mean"]([10, 20])
    if result != 15.0:
        errors.append(f"mean([10,20]) = {result}, expected 15.0")

# Test median
if "median" not in ns:
    errors.append("median not defined")
else:
    result = ns["median"]([1, 2, 3, 4, 5])
    if result != 3:
        errors.append(f"median([1,2,3,4,5]) = {result}, expected 3")
    result = ns["median"]([1, 2, 3, 4])
    if result != 2.5:
        errors.append(f"median([1,2,3,4]) = {result}, expected 2.5")

# Test mode
if "mode" not in ns:
    errors.append("mode not defined")
else:
    result = ns["mode"]([1, 1, 2, 3])
    if result != 1:
        errors.append(f"mode([1,1,2,3]) = {result}, expected 1")

if errors:
    for e in errors:
        print(e)
    sys.exit(1)

print("All checks passed")
sys.exit(0)

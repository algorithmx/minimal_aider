"""Verify: utils/helpers.py has correct functions."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
helpers = workdir / "utils" / "helpers.py"

if not helpers.exists():
    print("utils/helpers.py not found")
    sys.exit(1)

ns = {}
exec(helpers.read_text(), ns)

errors = []
if "flatten" not in ns:
    errors.append("flatten not defined")
else:
    r = ns["flatten"]([[1, 2], [3, 4]])
    if r != [1, 2, 3, 4]:
        errors.append(f"flatten([[1,2],[3,4]]) = {r}, expected [1,2,3,4]")
    r = ns["flatten"]([])
    if r != []:
        errors.append(f"flatten([]) = {r}, expected []")

if "chunk" not in ns:
    errors.append("chunk not defined")
else:
    r = ns["chunk"]([1, 2, 3, 4, 5], 2)
    if r != [[1, 2], [3, 4], [5]]:
        errors.append(f"chunk([1,2,3,4,5], 2) = {r}, expected [[1,2],[3,4],[5]]")
    r = ns["chunk"]([1, 2], 3)
    if r != [[1, 2]]:
        errors.append(f"chunk([1,2], 3) = {r}, expected [[1,2]]")

if errors:
    for e in errors:
        print(e)
    sys.exit(1)
print("All checks passed")
sys.exit(0)

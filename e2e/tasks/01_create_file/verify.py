"""Verify: check calculator.py has correct functions."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
calc_file = workdir / "calculator.py"

if not calc_file.exists():
    print("calculator.py not found")
    sys.exit(1)

# Execute the file to get functions
ns = {}
exec(calc_file.read_text(), ns)

errors = []
for fn_name, args, expected in [
    ("add", (2, 3), 5),
    ("add", (-1, 1), 0),
    ("subtract", (5, 3), 2),
    ("multiply", (4, 3), 12),
    ("divide", (10, 2), 5.0),
]:
    if fn_name not in ns:
        errors.append(f"{fn_name} not defined")
        continue
    result = ns[fn_name](*args)
    if result != expected:
        errors.append(f"{fn_name}{args} = {result}, expected {expected}")

# Check divide by zero
if "divide" in ns:
    try:
        ns["divide"](1, 0)
        errors.append("divide(1,0) did not raise ValueError")
    except ValueError:
        pass
    except Exception as e:
        errors.append(f"divide(1,0) raised {type(e).__name__} instead of ValueError")

if errors:
    for e in errors:
        print(e)
    sys.exit(1)

print("All checks passed")
sys.exit(0)

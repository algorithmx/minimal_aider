"""Verify: shapes.py has no syntax errors and functions work."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
shapes_file = workdir / "shapes.py"

if not shapes_file.exists():
    print("shapes.py not found")
    sys.exit(1)

# First: check it compiles
try:
    code = compile(shapes_file.read_text(), "shapes.py", "exec")
except SyntaxError as e:
    print(f"Syntax error: {e}")
    sys.exit(1)

ns = {}
exec(code, ns)

errors = []
if "circle_area" not in ns:
    errors.append("circle_area missing")
elif abs(ns["circle_area"](1) - 3.14159) > 0.001:
    errors.append(f"circle_area(1) wrong")

if "rectangle_area" not in ns:
    errors.append("rectangle_area missing")
elif ns["rectangle_area"](3, 4) != 12:
    errors.append("rectangle_area(3,4) wrong")

if "triangle_area" not in ns:
    errors.append("triangle_area missing")
elif ns["triangle_area"](6, 4) != 12.0:
    errors.append("triangle_area(6,4) wrong")

if errors:
    for e in errors:
        print(e)
    sys.exit(1)
print("All checks passed")
sys.exit(0)

"""Setup: create shapes.py with syntax errors."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
workdir.mkdir(parents=True, exist_ok=True)

(workdir / "shapes.py").write_text(
    'def circle_area(radius):\n'
    '    return 3.14159 * radius ** 2\n'
    '\n'
    'def rectangle_area(width height):\n'  # missing comma
    '    return width * height\n'
    '\n'
    'def triangle_area(base, height):\n'
    '    return 0.5 * base * height\n'
)
sys.exit(0)

"""Setup: create math_ops.py with compute function and call sites."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
workdir.mkdir(parents=True, exist_ok=True)

(workdir / "math_ops.py").write_text(
    'def compute(x):\n'
    '    return x * x\n'
    '\n'
    'def run_all():\n'
    '    a = compute(3)\n'
    '    b = compute(5)\n'
    '    c = compute(10)\n'
    '    return [a, b, c]\n'
    '\n'
    'def display():\n'
    '    result = compute(7)\n'
    '    return f"Result: {result}"\n'
)
sys.exit(0)

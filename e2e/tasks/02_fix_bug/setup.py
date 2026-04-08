"""Setup: create stats.py with an off-by-one bug."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
workdir.mkdir(parents=True, exist_ok=True)

(workdir / "stats.py").write_text(
    'def average(numbers):\n'
    '    """Return the average of a list of numbers."""\n'
    '    return sum(numbers) / (len(numbers) - 1)\n'
    '\n'
    'def max_value(numbers):\n'
    '    return max(numbers)\n'
    '\n'
    'def min_value(numbers):\n'
    '    return min(numbers)\n'
)
sys.exit(0)

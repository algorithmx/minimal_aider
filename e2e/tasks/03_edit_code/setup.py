"""Setup: create greeter.py with a simple function."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
workdir.mkdir(parents=True, exist_ok=True)

(workdir / "greeter.py").write_text(
    'def greet(name):\n'
    '    return f"Hello, {name}!"\n'
)
sys.exit(0)

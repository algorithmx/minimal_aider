"""Setup: create formatter.py with buggy string functions."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
workdir.mkdir(parents=True, exist_ok=True)

(workdir / "formatter.py").write_text(
    'def title_case(text):\n'
    '    return text.lower()\n'
    '\n'
    'def slug(text):\n'
    '    return text.replace("-", " ").upper()\n'
)
sys.exit(0)

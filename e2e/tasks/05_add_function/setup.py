"""Setup: create text_utils.py with existing functions."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
workdir.mkdir(parents=True, exist_ok=True)

(workdir / "text_utils.py").write_text(
    'def uppercase(text):\n'
    '    return text.upper()\n'
    '\n'
    'def lowercase(text):\n'
    '    return text.lower()\n'
    '\n'
    'def reverse(text):\n'
    '    return text[::-1]\n'
)
sys.exit(0)

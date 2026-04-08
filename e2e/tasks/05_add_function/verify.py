"""Verify: count_words added, existing functions intact."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
ns = {}
exec((workdir / "text_utils.py").read_text(), ns)

errors = []
# New function
if "count_words" not in ns:
    errors.append("count_words not defined")
else:
    for text, expected in [
        ("hello world", 2),
        ("one two three four", 4),
        ("", 0),
        ("single", 1),
        ("  extra   spaces  ", 2),
    ]:
        r = ns["count_words"](text)
        if r != expected:
            errors.append(f"count_words({text!r}) = {r}, expected {expected}")

# Existing functions unchanged
if ns.get("uppercase", None) is None:
    errors.append("uppercase function missing (was it deleted?)")
if ns.get("lowercase", None) is None:
    errors.append("lowercase function missing (was it deleted?)")
if ns.get("reverse", None) is None:
    errors.append("reverse function missing (was it deleted?)")

if errors:
    for e in errors:
        print(e)
    sys.exit(1)
print("All checks passed")
sys.exit(0)

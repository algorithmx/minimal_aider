import sys
from pathlib import Path

workdir = Path(sys.argv[1])

original = """\
def increment(x):
    return x + 1

def get_count():
    return increment(0)
"""

(workdir / "counter.py").write_text(original)
# Save a pristine copy for verification
(workdir / "counter.py.orig").write_text(original)

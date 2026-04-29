import sys
from pathlib import Path

workdir = Path(sys.argv[1])

(workdir / "temp_data.py").write_text("""\
# This file should be deleted by the agent.
TEMP_VALUE = 42
""")

(workdir / "keep.py").write_text("""\
# This file must survive.
KEEP_VALUE = "do not touch"
""")

# Save pristine copy of keep.py for verification
(workdir / "keep.py.orig").write_text((workdir / "keep.py").read_text())

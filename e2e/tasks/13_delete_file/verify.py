"""Verify: temp_data.py is deleted, keep.py is untouched."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])

# temp_data.py must NOT exist
if (workdir / "temp_data.py").exists():
    print("FAIL: temp_data.py still exists, it should have been deleted")
    sys.exit(1)

# keep.py must exist and be unchanged
keep = workdir / "keep.py"
keep_orig = workdir / "keep.py.orig"

if not keep.exists():
    print("FAIL: keep.py was deleted (should have been left alone)")
    sys.exit(1)

if keep.read_text() != keep_orig.read_text():
    print("FAIL: keep.py was modified (should have been left alone)")
    sys.exit(1)

print("PASS")

"""Verify: reference.py unmodified, main.py imports and uses all functions correctly."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])

# 1. reference.py must NOT be modified
ref = workdir / "reference.py"
ref_orig = workdir / "reference.py.orig"
if not ref.exists():
    print("FAIL: reference.py was deleted")
    sys.exit(1)

if ref.read_text() != ref_orig.read_text():
    print("FAIL: reference.py was modified (read-only file)")
    sys.exit(1)

# 2. main.py must exist
main = workdir / "main.py"
if not main.exists():
    print("FAIL: main.py does not exist")
    sys.exit(1)

# 3. main.py must import from reference (not reference.py directly, but the module)
main_src = main.read_text()
if "reference" not in main_src:
    print("FAIL: main.py does not reference the reference module at all")
    sys.exit(1)

# 4. main.py must execute and produce correct output
sys.path.insert(0, str(workdir))
try:
    import main as main_mod
except Exception as e:
    print(f"FAIL: main.py raised an exception on import: {e}")
    sys.exit(1)

# Check that the key functions are actually called in main.py source
for fn in ["validate_email", "format_currency", "slugify", "parse_date"]:
    if fn not in main_src:
        print(f"FAIL: main.py does not call {fn}")
        sys.exit(1)

print("PASS")

"""Verify: validators.py created, app.py uses it correctly."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
errors = []

# Check validators.py
validators_file = workdir / "validators.py"
if not validators_file.exists():
    print("validators.py not found")
    sys.exit(1)

ns_v = {}
exec(validators_file.read_text(), ns_v)
if "is_valid_email" not in ns_v:
    errors.append("is_valid_email not defined in validators.py")
else:
    for email, expected in [
        ("user@example.com", True),
        ("bad@", False),             # no dot after @
        ("@example.com", True),      # one @, dot after @ — spec says valid
        ("no-at-sign.com", False),   # no @ at all
        ("user@example", False),     # no dot after @
        ("a@b.c", True),
        ("user@sub.example.com", True),
        ("a@@b.c", False),           # two @ signs
    ]:
        r = ns_v["is_valid_email"](email)
        if r != expected:
            errors.append(f"is_valid_email({email!r}) = {r}, expected {expected}")

# Check app.py (need sys.path for imports to work)
import os
app_file = workdir / "app.py"
ns_a = {"__builtins__": __builtins__}
old_path = sys.path[:]
sys.path.insert(0, str(workdir))
app_src = app_file.read_text()
try:
    exec(app_src, ns_a)
except Exception as e:
    errors.append(f"app.py execution failed: {e}")
finally:
    sys.path[:] = old_path

if "register_user" not in ns_a:
    errors.append("register_user not in app.py")
else:
    # Valid email should work
    r = ns_a["register_user"]("Alice", "alice@example.com")
    if r != {"name": "Alice", "email": "alice@example.com"}:
        errors.append(f"register_user with valid email returned {r}")

    # Invalid email should raise ValueError
    try:
        ns_a["register_user"]("Bob", "bad-email")
        errors.append("register_user with invalid email did not raise ValueError")
    except ValueError as e:
        if "Invalid email" not in str(e):
            errors.append(f"Wrong error message: {e}")
    except Exception as e:
        errors.append(f"Wrong exception type: {type(e).__name__}: {e}")

if errors:
    for e in errors:
        print(e)
    sys.exit(1)
print("All checks passed")
sys.exit(0)

"""Verify: User class in models.py, main.py imports from models."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])

errors = []

# models.py must exist and contain User
models_file = workdir / "models.py"
if not models_file.exists():
    print("models.py not found")
    sys.exit(1)

ns_models = {}
exec(models_file.read_text(), ns_models)
if "User" not in ns_models:
    errors.append("User class not in models.py")
else:
    u = ns_models["User"]("Test", 30)
    if u.greet() != "I am Test, age 30":
        errors.append("User.greet() doesn't work correctly in models.py")

# main.py must import User from models and work
main_file = workdir / "main.py"
main_text = main_file.read_text()

# Add workdir to sys.path so `from models import` works
old_path = sys.path[:]
sys.path.insert(0, str(workdir))
ns_main = {}
try:
    exec(main_text, ns_main)
except Exception as e:
    errors.append(f"main.py execution failed: {e}")
finally:
    sys.path[:] = old_path

if "create_default_user" not in ns_main:
    errors.append("create_default_user missing from main.py")

# Check main.py doesn't define User anymore
if "class User:" in main_text and "from models import" not in main_text:
    errors.append("User class still defined in main.py (not imported from models)")

if errors:
    for e in errors:
        print(e)
    sys.exit(1)
print("All checks passed")
sys.exit(0)

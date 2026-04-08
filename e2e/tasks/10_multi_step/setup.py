"""Setup: create app.py that needs a validator."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
workdir.mkdir(parents=True, exist_ok=True)

(workdir / "app.py").write_text(
    'def register_user(name, email):\n'
    '    return {"name": name, "email": email}\n'
)
sys.exit(0)

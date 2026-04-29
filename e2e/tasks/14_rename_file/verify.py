"""Verify: config.py was renamed to settings.py, main.py imports from settings."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])

# config.py must NOT exist
if (workdir / "config.py").exists():
    print("FAIL: config.py still exists, it should have been renamed")
    sys.exit(1)

# settings.py must exist
settings = workdir / "settings.py"
if not settings.exists():
    print("FAIL: settings.py does not exist")
    sys.exit(1)

# settings.py must define AppConfig and get_default_config
ns = {}
exec(settings.read_text(), ns)
if "AppConfig" not in ns:
    print("FAIL: AppConfig class not found in settings.py")
    sys.exit(1)
if "get_default_config" not in ns:
    print("FAIL: get_default_config function not found in settings.py")
    sys.exit(1)

cfg = ns["get_default_config"]()
desc = cfg.describe()
if desc != "MyApp v1.0":
    print(f"FAIL: describe() returned {desc!r}, expected 'MyApp v1.0'")
    sys.exit(1)

# main.py must import from settings, NOT from config
main_src = (workdir / "main.py").read_text()
if "from config " in main_src or "from config." in main_src or "import config" in main_src:
    print("FAIL: main.py still imports from config")
    sys.exit(1)
if "settings" not in main_src:
    print("FAIL: main.py does not import from settings")
    sys.exit(1)

# main.py must still execute correctly
sys.path.insert(0, str(workdir))
import main
result = main.run()
if result != "MyApp v1.0":
    print(f"FAIL: main.run() returned {result!r}, expected 'MyApp v1.0'")
    sys.exit(1)

print("PASS")

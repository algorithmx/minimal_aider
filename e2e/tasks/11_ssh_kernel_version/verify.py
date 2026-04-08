"""Verify: kernel_version.txt exists and contains a plausible kernel version string."""
import re
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
kv_file = workdir / "kernel_version.txt"

if not kv_file.exists():
    print("kernel_version.txt not found")
    sys.exit(1)

content = kv_file.read_text().strip()

# A Linux kernel version looks like: X.Y.Z-... (e.g. 5.15.0-91-generic, 6.1.0-custom)
if not re.match(r'^\d+\.\d+', content):
    print(f"kernel_version.txt does not contain a valid kernel version: {content!r}")
    sys.exit(1)

print(f"Kernel version: {content}")
print("All checks passed")
sys.exit(0)

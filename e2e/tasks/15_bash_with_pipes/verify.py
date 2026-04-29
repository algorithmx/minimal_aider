"""Verify: error_count.txt contains the correct case-insensitive error count."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])

count_file = workdir / "error_count.txt"
if not count_file.exists():
    print("FAIL: error_count.txt does not exist")
    sys.exit(1)

content = count_file.read_text().strip()

# Must be a parseable integer
try:
    count = int(content)
except ValueError:
    print(f"FAIL: error_count.txt does not contain a valid integer: {content!r}")
    sys.exit(1)

# data.txt has 6 lines containing "error" case-insensitively:
#   ERROR: Failed to connect to database
#   ERROR: Timeout on request #12345
#   error: invalid config value for 'port'
#   ERROR: Out of memory in worker process
#   debug: error handling middleware loaded
#   ERROR: Permission denied on /var/log/app
expected = 6

if count != expected:
    print(f"FAIL: got count {count}, expected {expected}")
    sys.exit(1)

print("PASS")

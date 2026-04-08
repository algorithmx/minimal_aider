"""Verify: greet supports optional greeting parameter."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
ns = {}
exec((workdir / "greeter.py").read_text(), ns)

errors = []
try:
    r1 = ns["greet"]("Alice")
    if r1 != "Hello, Alice!":
        errors.append(f'greet("Alice") = {r1!r}, expected "Hello, Alice!"')
except TypeError as e:
    errors.append(f'greet("Alice") failed: {e}')

try:
    r2 = ns["greet"]("Alice", greeting="Hi")
    if r2 != "Hi, Alice!":
        errors.append(f'greet("Alice", greeting="Hi") = {r2!r}, expected "Hi, Alice!"')
except TypeError as e:
    errors.append(f'greet("Alice", greeting="Hi") failed: {e}')

try:
    r3 = ns["greet"]("Bob", greeting="Hey")
    if r3 != "Hey, Bob!":
        errors.append(f'greet("Bob", greeting="Hey") = {r3!r}, expected "Hey, Bob!"')
except TypeError as e:
    errors.append(f'greet("Bob", greeting="Hey") failed: {e}')

if errors:
    for e in errors:
        print(e)
    sys.exit(1)
print("All checks passed")
sys.exit(0)

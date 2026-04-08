"""Verify: string functions are fixed."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
ns = {}
exec((workdir / "formatter.py").read_text(), ns)

errors = []

# title_case checks
r = ns["title_case"]("hello world")
if r != "Hello World":
    errors.append(f'title_case("hello world") = {r!r}, expected "Hello World"')

r = ns["title_case"]("PYTHON IS FUN")
if r != "Python Is Fun":
    errors.append(f'title_case("PYTHON IS FUN") = {r!r}, expected "Python Is Fun"')

# slug checks
r = ns["slug"]("Hello World")
if r != "hello-world":
    errors.append(f'slug("Hello World") = {r!r}, expected "hello-world"')

r = ns["slug"]("My Blog Post Title")
if r != "my-blog-post-title":
    errors.append(f'slug("My Blog Post Title") = {r!r}, expected "my-blog-post-title"')

if errors:
    for e in errors:
        print(e)
    sys.exit(1)
print("All checks passed")
sys.exit(0)

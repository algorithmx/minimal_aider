"""Setup: create main.py with User class inline and empty models.py."""
import sys
from pathlib import Path

workdir = Path(sys.argv[1])
workdir.mkdir(parents=True, exist_ok=True)

(workdir / "main.py").write_text(
    'class User:\n'
    '    def __init__(self, name, age):\n'
    '        self.name = name\n'
    '        self.age = age\n'
    '\n'
    '    def greet(self):\n'
    '        return f"I am {self.name}, age {self.age}"\n'
    '\n'
    '\n'
    'def create_default_user():\n'
    '    return User("Default", 25)\n'
)
sys.exit(0)

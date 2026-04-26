"""Rich console for markdown rendering."""
import sys
from rich.console import Console

# Console for markdown / live output — left-aligned, no auto-highlighting.
console = Console(highlight=False)


class StderrConsole:
    """Wrapper around Rich Console that writes to stderr for pytest compatibility."""

    def __init__(self):
        self._console = Console(file=sys.stderr, highlight=False)

    def print(self, *args, **kwargs):
        self._console.print(*args, **kwargs)
        try:
            self._console.file.flush()
        except Exception:
            pass


stderr_console = StderrConsole()

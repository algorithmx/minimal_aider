"""Rich console for markdown rendering and styled output.

All Rich types (Text, Markdown, Live) are confined here so core agent
files never import Rich directly.
"""
import sys
from rich.console import Console
from rich.text import Text
from aider.ui.markdown import Markdown

# Console for markdown / live output — left-aligned, no auto-highlighting.
console = Console(highlight=False)


def print_styled(msg, style):
    """Print a string with a Rich style, safe from markup interpretation."""
    console.print(Text(str(msg), style=style))


def print_markdown(msg):
    """Print a string rendered as Markdown."""
    console.print(Markdown(msg))


def print_thinking_marker(msg):
    """Print [thinking] prefix in yellow, safe from markup interpretation."""
    text = Text()
    text.append("[thinking]", style="yellow")
    text.append(f" {msg}")
    console.print(text)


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

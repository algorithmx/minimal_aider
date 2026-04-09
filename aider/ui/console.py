"""Custom Rich console with neutral markdown theme."""
import sys
from rich.console import Console
from rich.theme import Theme

# Neutral theme - markdown content rendered as-is without extra styling
NEUTRAL_THEME = Theme(
    {
        "markdown.paragraph": "none",
        "markdown.h1": "none",
        "markdown.h2": "none",
        "markdown.h3": "none",
        "markdown.code": "none",
        "markdown.code_block": "none",
        "markdown.item": "none",
        "markdown.item.bullet": "none",
        "markdown.link": "none",
    },
    inherit=True,
)

# Create console instance with neutral theme and no syntax highlighting
console = Console(highlight=False, theme=NEUTRAL_THEME)

# Create stderr console for error messages
# Rich's Console uses the underlying file descriptor which doesn't work with pytest's capsys
# We need to use a wrapper that writes to sys.stderr to ensure pytest capture works
class StderrConsole:
    """Wrapper around Rich Console that writes to stderr for pytest compatibility."""
    
    def __init__(self):
        self._console = Console(file=sys.stderr, highlight=False, theme=NEUTRAL_THEME)
    
    def print(self, *args, **kwargs):
        # Force flush to ensure pytest capture works
        self._console.print(*args, **kwargs)
        try:
            self._console.file.flush()
        except:
            pass

stderr_console = StderrConsole()

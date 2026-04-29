"""Streaming output wrapper around Rich Live (isolated from core)."""
from rich.live import Live
from rich.text import Text
from aider.ui.console import console


class LiveStream:
    """Wraps Rich Live context manager for streaming AI output.

    Usage in core code (no Rich imports needed):
        with LiveStream() as live:
            for chunk in completion:
                live.update(partial_content)
    """

    def __init__(self):
        self._live = Live(
            "",
            console=console,
            transient=True,
            vertical_overflow="visible",
        )

    def __enter__(self):
        self._live.__enter__()
        return self

    def __exit__(self, *args):
        self._live.__exit__(*args)

    def update(self, content):
        """Update the live display with new text content."""
        self._live.update(Text(str(content)))

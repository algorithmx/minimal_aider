"""Markdown renderer for terminal output.

Fixes Rich's default rendering issues:
- Ordered lists: left-aligned ``1. Item`` instead of `` 1 Item``
- Code blocks: zero horizontal padding instead of 1-space inset
- Headings: left-justified instead of centered
"""

from rich.markdown import (
    Markdown as RichMarkdown,
    ListItem,
    CodeBlock,
    Heading,
)
from rich.segment import Segment
from rich.console import Console, ConsoleOptions
from rich._loop import loop_first


# ---------------------------------------------------------------------------
# Patch: left-aligned ordered lists with trailing period
# ---------------------------------------------------------------------------

def _render_number_left_aligned(
    self,
    console: Console,
    options: ConsoleOptions,
    number: int,
    last_number: int,
):
    """Render ordered list item with left-aligned ``N.`` numeral."""
    prefix = f"{number}. "
    prefix_width = len(prefix)
    render_options = options.update(width=options.max_width - prefix_width)
    lines = console.render_lines(self.elements, render_options, style=self.style)
    number_style = console.get_style("markdown.item.number", default="none")

    new_line = Segment("\n")
    padding = Segment(" " * prefix_width, number_style)
    numeral = Segment(prefix, number_style)
    for first, line in loop_first(lines):
        yield numeral if first else padding
        yield from line
        yield new_line


ListItem.render_number = _render_number_left_aligned


# ---------------------------------------------------------------------------
# Custom elements: no-inset code blocks, left-justified headings
# ---------------------------------------------------------------------------

class _NoInsetCodeBlock(CodeBlock):
    """Code block with zero horizontal padding."""

    def __rich_console__(self, console, options):
        from rich.syntax import Syntax

        code = str(self.text).rstrip()
        syntax = Syntax(
            code, self.lexer_name, theme=self.theme,
            word_wrap=True, padding=(1, 0),
        )
        yield syntax


class _LeftHeading(Heading):
    """Heading rendered left-justified instead of centered."""

    def __rich_console__(self, console, options):
        from rich.text import Text
        from rich.panel import Panel
        from rich import box

        text = self.text
        text.justify = "left"
        if self.tag == "h1":
            yield Panel(text, box=box.HEAVY, style="markdown.h1.border", padding=0)
        else:
            if self.tag == "h2":
                yield Text("")
            yield text


# ---------------------------------------------------------------------------
# Markdown subclass using the custom elements
# ---------------------------------------------------------------------------

class Markdown(RichMarkdown):
    """Markdown renderer with left-aligned lists, headings, and no code inset."""

    elements = {
        **RichMarkdown.elements,
        "fence": _NoInsetCodeBlock,
        "code_block": _NoInsetCodeBlock,
        "heading_open": _LeftHeading,
    }

    def __init__(self, markup: str, **kwargs):
        if "code_theme" not in kwargs:
            kwargs["code_theme"] = "monokai"
        super().__init__(markup, **kwargs)

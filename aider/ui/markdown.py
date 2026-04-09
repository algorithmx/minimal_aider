"""Simple markdown renderer with neutral styling."""
from rich.markdown import Markdown as RichMarkdown


class Markdown(RichMarkdown):
    """Simple markdown renderer with neutral styling."""
    
    def __init__(self, markup: str, **kwargs):
        # Use neutral code theme for syntax highlighting
        if "code_theme" not in kwargs:
            kwargs["code_theme"] = "ansi"
        super().__init__(markup, **kwargs)

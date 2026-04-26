"""Parser for extracting shell commands from LLM responses."""

import re

SHELL_LANGUAGES = {"bash", "sh", "shell", "cmd", "powershell"}

_LANGS = "|".join(re.escape(lang) for lang in sorted(SHELL_LANGUAGES))

# Matches a properly closed shell fenced code block
_CLOSED = re.compile(
    r"```(" + _LANGS + r")\s*\n(.*?)```",
    re.DOTALL,
)

# Matches an unclosed shell fenced code block (no closing ```)
_UNCLOSED = re.compile(
    r"```(" + _LANGS + r")\s*\n(.+)",
    re.DOTALL,
)


def extract_shell_commands(content):
    """Extract shell commands from markdown code blocks in LLM responses.

    Recognizes bash, sh, shell, cmd, and powershell fenced code blocks.
    Returns a list of command strings (may contain newlines for multiline blocks).
    Empty blocks are omitted. Deduplication is NOT performed (caller's responsibility).
    """
    if not content:
        return []

    commands = []
    last_end = 0
    for match in _CLOSED.finditer(content):
        body = match.group(2).strip()
        if body:
            commands.append(body)
        last_end = match.end()

    # Check for a trailing unclosed fence after the last closed block.
    # This handles LLM responses truncated by token limits or interruptions.
    tail = content[last_end:]
    match = _UNCLOSED.search(tail)
    if match:
        body = match.group(2).strip()
        if body:
            commands.append(body)

    return commands

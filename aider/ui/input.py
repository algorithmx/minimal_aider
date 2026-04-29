"""
Terminal input via prompt_toolkit (isolated from core io.py).

This module is the sole location where prompt_toolkit touches the codebase.
If prompt_toolkit is missing, the module degrades gracefully so the core
never sees an ImportError.
"""

import os
import sys
from pathlib import Path

_PROMPT_TOOLKIT_AVAILABLE = False
_PROMPT_TOOLKIT_IMPORT_ERROR = None
_PROMPT_TOOLKIT_FAILED_PERMANENTLY = False


def _progname():
    return Path(sys.argv[0]).name if sys.argv else "aider"


def _try_import_prompt_toolkit():
    """Lazy one-shot import of prompt_toolkit."""
    global _PROMPT_TOOLKIT_AVAILABLE, _PROMPT_TOOLKIT_IMPORT_ERROR, _PROMPT_TOOLKIT_FAILED_PERMANENTLY

    if _PROMPT_TOOLKIT_AVAILABLE:
        return True

    try:
        from prompt_toolkit import prompt  # noqa: F401
        from prompt_toolkit.history import FileHistory  # noqa: F401
        _PROMPT_TOOLKIT_AVAILABLE = True
        return True
    except ImportError as e:
        _PROMPT_TOOLKIT_IMPORT_ERROR = str(e)
        _PROMPT_TOOLKIT_FAILED_PERMANENTLY = True
        return False
    except Exception as e:
        _PROMPT_TOOLKIT_IMPORT_ERROR = str(e)
        _PROMPT_TOOLKIT_FAILED_PERMANENTLY = True
        return False


def get_multiline_input(prompt_str="> ", with_history=True):
    """Read multiline input via prompt_toolkit.

    Returns the user's input string on success.

    Returns None when prompt_toolkit is unavailable or can't open a TTY,
    in which case the caller should fall back to plain input().

    Raises EOFError on Ctrl-D.
    """
    global _PROMPT_TOOLKIT_AVAILABLE, _PROMPT_TOOLKIT_FAILED_PERMANENTLY

    if _PROMPT_TOOLKIT_FAILED_PERMANENTLY:
        return None

    if not _PROMPT_TOOLKIT_AVAILABLE and not _try_import_prompt_toolkit():
        return None

    try:
        from prompt_toolkit import prompt
        from prompt_toolkit.history import FileHistory
    except ImportError:
        _PROMPT_TOOLKIT_FAILED_PERMANENTLY = True
        return None

    # History file is a nice-to-have; don't fail if unwritable
    history = None
    if with_history:
        history_path = Path.home() / f".{_progname()}" / "input_history"
        try:
            history_path.parent.mkdir(parents=True, exist_ok=True)
            history = FileHistory(str(history_path))
        except OSError:
            pass

    try:
        result = prompt(
            prompt_str,
            history=history,
            multiline=True,
        )
        if result is None:
            # prompt_toolkit may return None (instead of raising) when
            # there's no TTY, e.g. piped stdin
            _PROMPT_TOOLKIT_FAILED_PERMANENTLY = True
        return result
    except OSError:
        # No TTY (piped stdin, pytest, non-interactive session)
        _PROMPT_TOOLKIT_FAILED_PERMANENTLY = True
        return None
    except EOFError:
        # Can't distinguish Ctrl-D from non-TTY stdin here, so return
        # None and let the caller's fallback input() handle Ctrl-D
        _PROMPT_TOOLKIT_FAILED_PERMANENTLY = True
        return None
    except KeyboardInterrupt:
        # User pressed Ctrl-C — propagate
        raise
    except Exception:
        # Unexpected prompt_toolkit error — don't mark permanent so we retry
        return None


def get_fallback_reason():
    """Return a human-readable reason why prompt_toolkit is unavailable."""
    global _PROMPT_TOOLKIT_IMPORT_ERROR, _PROMPT_TOOLKIT_FAILED_PERMANENTLY
    if _PROMPT_TOOLKIT_IMPORT_ERROR:
        return f"unavailable ({_PROMPT_TOOLKIT_IMPORT_ERROR})"
    if _PROMPT_TOOLKIT_FAILED_PERMANENTLY:
        return "degraded (no TTY)"
    return "unknown"

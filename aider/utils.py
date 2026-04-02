import os
from pathlib import Path


# =============================================================================
# Debug Utilities
# =============================================================================

# Cache the debug flag value to avoid repeated env var lookups
_DEBUG_API_CACHE = None


def is_debug_mode():
    """
    Check if debug mode is enabled via AIDER_DEBUG_API environment variable.
    
    Returns True if AIDER_DEBUG_API is set to any non-empty value.
    Caches the result for performance.
    """
    global _DEBUG_API_CACHE
    if _DEBUG_API_CACHE is None:
        _DEBUG_API_CACHE = bool(os.environ.get("AIDER_DEBUG_API"))
    return _DEBUG_API_CACHE


def debug_print(*args, **kwargs):
    """
    Print debug message to stderr if debug mode is enabled.
    
    Usage:
        debug_print("Debug message")
        debug_print("Key:", value)
    """
    if is_debug_mode():
        import sys
        print(*args, file=sys.stderr, **kwargs)


def touch_file(fname):
    try:
        fname = Path(fname)
        fname.parent.mkdir(parents=True, exist_ok=True)
        fname.touch()
        return True
    except OSError:
        return False


def find_common_root(fnames):
    if not fnames:
        return os.getcwd()
    fnames = [Path(f).resolve() for f in fnames]
    common = os.path.commonpath([str(f.parent) for f in fnames])
    return str(common)


def safe_abs_path(path):
    try:
        return str(Path(path).resolve())
    except OSError:
        return str(path)


def format_content(name, content):
    return f"{name}\n{content}"


def format_messages(messages):
    return str(messages)


def format_tokens(count):
    if count is None:
        return "0"
    return f"{count:,}"


def is_image_file(fname):
    image_exts = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg"}
    return Path(fname).suffix.lower() in image_exts


def split_chat_history_markdown(text):
    """Split chat history from markdown format."""
    messages = []
    # Simple parsing - look for ## User: and ## Assistant: headers
    import re
    
    pattern = r'## (User|Assistant):\s*\n(.*?)(?=## (User|Assistant):|$)'
    matches = re.findall(pattern, text, re.DOTALL)
    
    for role, content, _ in matches:
        role_lower = role.lower()
        if role_lower == 'user':
            messages.append({'role': 'user', 'content': content.strip()})
        elif role_lower == 'assistant':
            messages.append({'role': 'assistant', 'content': content.strip()})
    
    return messages


def show_messages(messages):
    import json
    print(json.dumps(messages, indent=2))


def check_pip_install_extra(io, module, prompt, extra):
    pass

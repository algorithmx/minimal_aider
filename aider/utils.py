import os
from pathlib import Path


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
    return []


def show_messages(messages):
    import json
    print(json.dumps(messages, indent=2))


def check_pip_install_extra(io, module, prompt, extra):
    pass

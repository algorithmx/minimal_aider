"""
Text replacement utilities for minimal_aider.

Core replacement algorithm functions for SEARCH/REPLACE editing.
"""

import difflib
import re
from pathlib import Path

from aider.prompts import Prompts

# Get prompts instance
_prompts = Prompts.get()

DEFAULT_FENCE = _prompts.editblock.default_fence


def prep(content):
    """Prepare content for line-based operations."""
    if content and not content.endswith("\n"):
        content += "\n"
    lines = content.splitlines(keepends=True)
    return content, lines


def perfect_replace(whole_lines, part_lines, replace_lines):
    """Try for a perfect match replacement."""
    part_tup = tuple(part_lines)
    part_len = len(part_lines)

    for i in range(len(whole_lines) - part_len + 1):
        whole_tup = tuple(whole_lines[i : i + part_len])
        if part_tup == whole_tup:
            res = whole_lines[:i] + replace_lines + whole_lines[i + part_len :]
            return "".join(res)
    return None


def replace_part_with_missing_leading_whitespace(whole_lines, part_lines, replace_lines):
    """Handle cases where GPT messes up leading whitespace."""
    # Outdent everything in part_lines and replace_lines by the max fixed amount possible
    leading = [len(p) - len(p.lstrip()) for p in part_lines if p.strip()] + [
        len(p) - len(p.lstrip()) for p in replace_lines if p.strip()
    ]

    if leading and min(leading):
        num_leading = min(leading)
        part_lines = [p[num_leading:] if p.strip() else p for p in part_lines]
        replace_lines = [p[num_leading:] if p.strip() else p for p in replace_lines]

    # Can we find an exact match not including the leading whitespace
    num_part_lines = len(part_lines)

    for i in range(len(whole_lines) - num_part_lines + 1):
        add_leading = match_but_for_leading_whitespace(
            whole_lines[i : i + num_part_lines], part_lines
        )

        if add_leading is None:
            continue

        replace_lines = [add_leading + rline if rline.strip() else rline for rline in replace_lines]
        whole_lines = whole_lines[:i] + replace_lines + whole_lines[i + num_part_lines :]
        return "".join(whole_lines)

    return None


def match_but_for_leading_whitespace(whole_lines, part_lines):
    """Check if lines match except for leading whitespace."""
    num = len(whole_lines)

    # Does the non-whitespace all agree?
    if not all(whole_lines[i].lstrip() == part_lines[i].lstrip() for i in range(num)):
        return None

    # Are they all offset the same?
    add = set(
        whole_lines[i][: len(whole_lines[i]) - len(part_lines[i])]
        for i in range(num)
        if whole_lines[i].strip()
    )

    if len(add) != 1:
        return None

    return add.pop()


def try_dotdotdots(whole, part, replace):
    """
    Handle edit blocks with ... (elision) lines.
    
    The ... lines indicate "skip this part" - they must match in both SEARCH and REPLACE.
    """
    dots_re = re.compile(r"(^\s*\.\.\.\n)", re.MULTILINE | re.DOTALL)

    part_pieces = re.split(dots_re, part)
    replace_pieces = re.split(dots_re, replace)

    if len(part_pieces) != len(replace_pieces):
        raise ValueError(_prompts.errors.unpaired_dots)

    if len(part_pieces) == 1:
        # No dots in this edit block
        return None

    # Compare odd strings in part_pieces and replace_pieces (the ... parts)
    all_dots_match = all(part_pieces[i] == replace_pieces[i] for i in range(1, len(part_pieces), 2))

    if not all_dots_match:
        raise ValueError(_prompts.errors.unmatched_dots)

    # Keep only the non-... pieces
    part_pieces = [part_pieces[i] for i in range(0, len(part_pieces), 2)]
    replace_pieces = [replace_pieces[i] for i in range(0, len(replace_pieces), 2)]

    pairs = zip(part_pieces, replace_pieces)
    for part, replace in pairs:
        if not part and not replace:
            continue

        if not part and replace:
            # Append to end
            if not whole.endswith("\n"):
                whole += "\n"
            whole += replace
            continue

        if whole.count(part) == 0:
            raise ValueError(_prompts.errors.could_not_find.format(text=part[:50]))
        if whole.count(part) > 1:
            raise ValueError(_prompts.errors.multiple_matches.format(text=part[:50]))

        whole = whole.replace(part, replace, 1)

    return whole


def replace_most_similar_chunk(whole, part, replace):
    """
    Best efforts to find the `part` lines in `whole` and replace them with `replace`.
    
    Tries strategies in order of preference:
    1. Perfect match
    2. Leading whitespace flexible match
    3. Skip blank line at start (GPT sometimes adds spurious blank lines)
    4. Handle ... elision markers
    """
    whole, whole_lines = prep(whole)
    part, part_lines = prep(part)
    replace, replace_lines = prep(replace)

    # Try perfect match
    res = perfect_replace(whole_lines, part_lines, replace_lines)
    if res:
        return res

    # Try being flexible about leading whitespace
    res = replace_part_with_missing_leading_whitespace(whole_lines, part_lines, replace_lines)
    if res:
        return res

    # Drop leading empty line, GPT sometimes adds them spuriously
    if len(part_lines) > 2 and not part_lines[0].strip():
        skip_blank_line_part_lines = part_lines[1:]
        res = perfect_replace(whole_lines, skip_blank_line_part_lines, replace_lines)
        if res:
            return res
        
        res = replace_part_with_missing_leading_whitespace(
            whole_lines, skip_blank_line_part_lines, replace_lines
        )
        if res:
            return res

    # Try to handle when it elides code with ...
    try:
        res = try_dotdotdots(whole, part, replace)
        if res:
            return res
    except ValueError:
        pass

    return None


def strip_quoted_wrapping(res, fname=None, fence=DEFAULT_FENCE):
    """
    Given an input string which may have extra "wrapping" around it, remove the wrapping.
    For example:

    filename.ext
    ```
    We just want this content
    Not the filename and triple quotes
    ```
    """
    if not res:
        return res

    res = res.splitlines()

    if fname and res[0].strip().endswith(Path(fname).name):
        res = res[1:]

    if res and res[0].startswith(fence[0]) and res[-1].startswith(fence[1]):
        res = res[1:-1]

    res = "\n".join(res)
    if res and not res.endswith("\n"):
        res += "\n"

    return res


def do_replace(fname, content, before_text, after_text, fence=None):
    """
    Apply a single SEARCH/REPLACE edit.
    
    Args:
        fname: Path to file
        content: Current file content
        before_text: SEARCH block content
        after_text: REPLACE block content  
        fence: Tuple of (opening_fence, closing_fence)
        
    Returns:
        New content string if successful, None if failed
    """
    if fence is None:
        fence = DEFAULT_FENCE
        
    before_text = strip_quoted_wrapping(before_text, fname, fence)
    after_text = strip_quoted_wrapping(after_text, fname, fence)
    fname = Path(fname)

    # Does it want to make a new file?
    if not fname.exists() and not before_text.strip():
        return after_text

    if content is None:
        return None

    if not before_text.strip():
        # Append to existing file, or start a new file
        new_content = content + after_text
    else:
        new_content = replace_most_similar_chunk(content, before_text, after_text)

    return new_content


def find_similar_lines(search_lines, content_lines, threshold=0.6):
    """Find similar lines in content to help with error messages."""
    search_lines = search_lines.splitlines()
    content_lines = content_lines.splitlines()

    best_ratio = 0
    best_match = None

    for i in range(len(content_lines) - len(search_lines) + 1):
        chunk = content_lines[i : i + len(search_lines)]
        ratio = difflib.SequenceMatcher(None, search_lines, chunk).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_match = chunk

    if best_ratio < threshold:
        return ""

    return "\n".join(best_match)

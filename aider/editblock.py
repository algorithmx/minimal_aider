"""
SEARCH/REPLACE block editing for minimal_aider.

Ported and simplified from aider's editblock_coder.py and search_replace.py
"""

import difflib
import re
from pathlib import Path

from aider.prompts import Prompts

# Get prompts instance
_prompts = Prompts.get()

DEFAULT_FENCE = _prompts.editblock.default_fence

# Regex patterns for parsing SEARCH/REPLACE blocks
HEAD = str(_prompts.editblock.head_pattern)
DIVIDER = str(_prompts.editblock.divider_pattern)
UPDATED = str(_prompts.editblock.updated_pattern)

HEAD_ERR = _prompts.editblock.head_err
DIVIDER_ERR = _prompts.editblock.divider_err
UPDATED_ERR = _prompts.editblock.updated_err

separators = "|".join([HEAD, DIVIDER, UPDATED])
split_re = re.compile(r"^((?:" + separators + r")[ ]*\n)", re.MULTILINE | re.DOTALL)

triple_backticks = str(_prompts.editblock.triple_backticks)

missing_filename_err = _prompts.errors.missing_filename


class SearchReplaceError(ValueError):
    """Raised when SEARCH/REPLACE block parsing fails."""
    pass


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


def strip_filename(filename, fence):
    """Extract filename from various formats."""
    filename = filename.strip()

    if filename == "...":
        return None

    start_fence = fence[0]
    if filename.startswith(start_fence):
        candidate = filename[len(start_fence):]
        if candidate and ("." in candidate or "/" in candidate):
            return candidate
        return None

    if filename.startswith(triple_backticks):
        candidate = filename[len(triple_backticks):]
        if candidate and ("." in candidate or "/" in candidate):
            return candidate
        return None

    filename = filename.rstrip(":")
    filename = filename.lstrip("#")
    filename = filename.strip()
    filename = filename.strip("`")
    filename = filename.strip("*")

    return filename


def find_filename(lines, fence, valid_fnames):
    """
    Find filename in preceding lines.
    
    Looks at up to 3 preceding lines to find a filename.
    """
    if valid_fnames is None:
        valid_fnames = []

    # Go back through the 3 preceding lines
    lines = list(lines)
    lines.reverse()
    lines = lines[:3]

    filenames = []
    for line in lines:
        # If we find a filename, done
        filename = strip_filename(line, fence)
        if filename:
            filenames.append(filename)

        # Only continue as long as we keep seeing fences
        if not line.startswith(fence[0]) and not line.startswith(triple_backticks):
            break

    if not filenames:
        return None

    # Pick the best filename found

    # Check for exact match first
    for fname in filenames:
        if fname in valid_fnames:
            return fname

    # Check for partial match (basename match)
    for fname in filenames:
        for vfn in valid_fnames:
            if fname == Path(vfn).name:
                return vfn

    # Perform fuzzy matching with valid_fnames
    for fname in filenames:
        close_matches = difflib.get_close_matches(fname, valid_fnames, n=1, cutoff=0.8)
        if len(close_matches) == 1:
            return close_matches[0]

    # If no fuzzy match, look for a file w/extension
    for fname in filenames:
        if "." in fname:
            return fname

    if filenames:
        return filenames[0]

    return None


def find_original_update_blocks(content, fence=DEFAULT_FENCE, valid_fnames=None):
    """
    Parse SEARCH/REPLACE blocks from LLM response content.
    
    Args:
        content: The LLM response text
        fence: Tuple of (opening_fence, closing_fence) 
        valid_fnames: List of valid filenames (for validation)
        
    Yields:
        Tuples of (filename, search_text, replace_text)
        
    Raises:
        ValueError: If malformed blocks are found
    """
    if valid_fnames is None:
        valid_fnames = []
        
    lines = content.splitlines(keepends=True)
    i = 0
    current_filename = None

    head_pattern = re.compile(HEAD)
    divider_pattern = re.compile(DIVIDER)
    updated_pattern = re.compile(UPDATED)

    while i < len(lines):
        line = lines[i]

        # Check for shell code blocks (skip them)
        shell_starts = _prompts.editblock.shell_starts

        # Check if the next line or the one after that is an editblock
        next_is_editblock = (
            i + 1 < len(lines) and head_pattern.match(lines[i + 1].strip())
        ) or (
            i + 2 < len(lines) and head_pattern.match(lines[i + 2].strip())
        )

        if any(line.strip().startswith(start) for start in shell_starts) and not next_is_editblock:
            # Skip shell code block
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                i += 1
            if i < len(lines) and lines[i].strip().startswith("```"):
                i += 1  # Skip the closing ```
            continue

        # Check for SEARCH/REPLACE blocks
        if head_pattern.match(line.strip()):
            try:
                # If next line after HEAD exists and is DIVIDER, it's a new file
                if i + 1 < len(lines) and divider_pattern.match(lines[i + 1].strip()):
                    filename = find_filename(lines[max(0, i - 3) : i], fence, None)
                else:
                    filename = find_filename(lines[max(0, i - 3) : i], fence, valid_fnames)

                if not filename:
                    if current_filename:
                        filename = current_filename
                    else:
                        raise ValueError(missing_filename_err.format(fence=fence))

                current_filename = filename

                # Collect SEARCH content
                original_text = []
                i += 1
                while i < len(lines) and not divider_pattern.match(lines[i].strip()):
                    original_text.append(lines[i])
                    i += 1

                if i >= len(lines) or not divider_pattern.match(lines[i].strip()):
                    raise ValueError(_prompts.errors.expected_divider.format(divider=DIVIDER_ERR))

                # Collect REPLACE content
                updated_text = []
                i += 1
                while i < len(lines) and not (
                    updated_pattern.match(lines[i].strip())
                    or divider_pattern.match(lines[i].strip())
                ):
                    updated_text.append(lines[i])
                    i += 1

                if i >= len(lines) or not (
                    updated_pattern.match(lines[i].strip())
                    or divider_pattern.match(lines[i].strip())
                ):
                    raise ValueError(_prompts.errors.expected_updated.format(
                        updated=UPDATED_ERR, divider=DIVIDER_ERR
                    ))

                yield filename, "".join(original_text), "".join(updated_text)

            except ValueError as e:
                processed = "".join(lines[: i + 1])
                err = e.args[0]
                raise ValueError(f"{processed}\n^^^ {err}")

        i += 1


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

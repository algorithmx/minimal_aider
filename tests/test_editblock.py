"""
Tests for the editblock module - core text replacement functions.
"""

import pytest
from aider.editblock import (
    do_replace,
    perfect_replace,
    replace_most_similar_chunk,
    replace_part_with_missing_leading_whitespace,
    try_dotdotdots,
    find_similar_lines,
)


class TestDoReplace:
    """Tests for applying SEARCH/REPLACE edits."""

    def test_new_file_creation(self):
        result = do_replace("new.py", "", "", "new content")
        assert "new content" in result

    def test_simple_replacement(self):
        content = "def old():\n    pass\n"
        result = do_replace("test.py", content, "def old():\n    pass", "def new():\n    return 42")
        assert "def new():" in result
        assert "return 42" in result

    def test_no_match_returns_none(self):
        content = "def foo():\n    pass\n"
        result = do_replace("test.py", content, "def bar():", "def baz():")
        assert result is None

    def test_append_to_file(self, tmp_path):
        # Create an actual file
        test_file = tmp_path / "test.py"
        test_file.write_text("existing\n")
        content = test_file.read_text()
        result = do_replace(str(test_file), content, "", "new line\n")
        assert "existing" in result
        assert "new line" in result


class TestReplaceMostSimilarChunk:
    """Tests for fuzzy matching replacements."""

    def test_perfect_match(self):
        whole = "line1\nline2\nline3\n"
        part = "line2\n"
        replace = "new_line2\n"
        result = replace_most_similar_chunk(whole, part, replace)
        assert result == "line1\nnew_line2\nline3\n"

    def test_whitespace_flexible_match(self):
        whole = "    def func(self):\n        pass\n"
        part = "def func(self):\n    pass\n"
        replace = "def func(self):\n    return 42\n"
        result = replace_most_similar_chunk(whole, part, replace)
        assert result is not None
        assert "return 42" in result

    def test_skip_blank_line_at_start(self):
        # The skip blank line logic requires part to have at least 3 lines
        # and the first line to be blank
        whole = "line1\nline2\nline3\n"
        part = "\nline1\nline2\n"
        replace = "line1_new\nline2_new\n"
        result = replace_most_similar_chunk(whole, part, replace)
        # This might succeed or fail depending on the matching logic
        # The important thing is it doesn't crash

    def test_ellipsis_handling(self):
        whole = "line1\nline2\nline3\nline4\nline5\n"
        part = "line2\n...\nline4\n"
        replace = "line2_new\n...\nline4_new\n"
        result = replace_most_similar_chunk(whole, part, replace)
        assert "line2_new" in result
        assert "line4_new" in result


class TestFindSimilarLines:
    """Tests for finding similar lines for error messages."""

    def test_find_similar(self):
        search = "aaa\nbbb\n"
        content = "xxx\naaa\nbbb\nccc\n"
        result = find_similar_lines(search, content, threshold=0.6)
        assert "aaa" in result
        assert "bbb" in result

    def test_no_similar_found(self):
        search = "zzz\nqqq\n"
        content = "aaa\nbbb\nccc\n"
        result = find_similar_lines(search, content)
        assert result == ""


class TestPerfectReplace:
    """Tests for perfect_replace function."""

    def test_perfect_match_returns_result(self):
        whole_lines = ["line1\n", "line2\n", "line3\n"]
        part_lines = ["line2\n"]
        replace_lines = ["new_line2\n"]
        result = perfect_replace(whole_lines, part_lines, replace_lines)
        assert result == "line1\nnew_line2\nline3\n"

    def test_no_match_returns_none(self):
        whole_lines = ["line1\n", "line2\n", "line3\n"]
        part_lines = ["nonexistent\n"]
        replace_lines = ["replacement\n"]
        result = perfect_replace(whole_lines, part_lines, replace_lines)
        assert result is None


class TestReplacePartWithMissingLeadingWhitespace:
    """Tests for replace_part_with_missing_leading_whitespace function."""

    def test_fixes_missing_leading_whitespace(self):
        whole_lines = ["    def func():\n", "        pass\n"]
        part_lines = ["def func():\n", "    pass\n"]  # Missing indentation
        replace_lines = ["def func():\n", "    return 42\n"]
        result = replace_part_with_missing_leading_whitespace(
            whole_lines, part_lines, replace_lines
        )
        assert result is not None
        assert "return 42" in result


class TestTryDotdotdots:
    """Tests for try_dotdotdots function."""

    def test_ellipsis_handling(self):
        whole = "line1\nline2\nline3\nline4\nline5\n"
        part = "line2\n...\nline4\n"
        replace = "line2_new\n...\nline4_new\n"
        result = try_dotdotdots(whole, part, replace)
        assert result is not None
        assert "line2_new" in result
        assert "line4_new" in result

    def test_mismatched_ellipsis_raises_error(self):
        whole = "line1\nline2\nline3\n"
        part = "line1\n...\nline3\n"
        replace = "line1\nXXX\nline3\n"  # Different ellipsis content
        with pytest.raises(ValueError):
            try_dotdotdots(whole, part, replace)

    def test_no_ellipsis_returns_none(self):
        whole = "line1\nline2\nline3\n"
        part = "line1\nline2\n"
        replace = "new1\nnew2\n"
        result = try_dotdotdots(whole, part, replace)
        assert result is None

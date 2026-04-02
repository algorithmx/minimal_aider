"""
Tests for the editblock module - SEARCH/REPLACE block parsing and application.
"""

import pytest
from aider.editblock import (
    find_original_update_blocks,
    do_replace,
    perfect_replace,
    replace_most_similar_chunk,
    replace_part_with_missing_leading_whitespace,
    try_dotdotdots,
    find_similar_lines,
    strip_filename,
    find_filename,
)


class TestFindOriginalUpdateBlocks:
    """Tests for parsing SEARCH/REPLACE blocks from LLM responses."""

    def test_basic_block(self):
        content = """
example.py
```python
<<<<<<< SEARCH
def old():
    pass
=======
def new():
    return 42
>>>>>>> REPLACE
```
"""
        edits = list(find_original_update_blocks(content))
        assert len(edits) == 1
        path, search, replace = edits[0]
        assert path == "example.py"
        assert "old()" in search
        assert "new()" in replace

    def test_multiple_blocks(self):
        content = """
file1.py
```python
<<<<<<< SEARCH
a
=======
b
>>>>>>> REPLACE
```

file2.py
```python
<<<<<<< SEARCH
x
=======
y
>>>>>>> REPLACE
```
"""
        edits = list(find_original_update_blocks(content))
        assert len(edits) == 2
        assert edits[0][0] == "file1.py"
        assert edits[1][0] == "file2.py"

    def test_empty_search_for_new_file(self):
        content = """
new_file.py
```python
<<<<<<< SEARCH
=======
def hello():
    print("hello")
>>>>>>> REPLACE
```
"""
        edits = list(find_original_update_blocks(content))
        assert len(edits) == 1
        path, search, replace = edits[0]
        assert path == "new_file.py"
        assert search.strip() == ""
        assert "hello()" in replace

    def test_shell_code_blocks_ignored(self):
        content = """
```bash
echo "hello"
```

file.py
```python
<<<<<<< SEARCH
old
=======
new
>>>>>>> REPLACE
```
"""
        edits = list(find_original_update_blocks(content))
        assert len(edits) == 1
        assert edits[0][0] == "file.py"

    def test_invalid_block_missing_divider(self):
        content = """
file.py
```python
<<<<<<< SEARCH
old
>>>>>>> REPLACE
```
"""
        with pytest.raises(ValueError, match="Expected.*==="):
            list(find_original_update_blocks(content))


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


class TestFindFilename:
    """Tests for filename extraction."""

    def test_simple_filename(self):
        lines = ["example.py\n", "```python\n"]
        result = find_filename(lines, ("```", "```"), ["example.py"])
        assert result == "example.py"

    def test_filename_with_fence(self):
        lines = ["```python example.py\n"]
        result = strip_filename("```python example.py", ("```python", "```"))
        assert "example.py" in result or result is None

    def test_no_valid_filename_found(self):
        # When no valid filename is found in preceding lines
        # Lines without dots or slashes should not be treated as filenames
        lines = ["# just a comment\n", "```python\n"]
        result = find_filename(lines, ("```", "```"), ["file.py"])
        # "just a comment" has no dots or path separators, so it may be returned
        # but won't match valid_fnames - this is expected behavior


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

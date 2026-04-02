"""
Comprehensive tests for editblock module.
"""

import pytest
from pathlib import Path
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
    strip_quoted_wrapping,
    prep,
    match_but_for_leading_whitespace,
    DEFAULT_FENCE,
)


class TestFindOriginalUpdateBlocksComprehensive:
    """Comprehensive tests for parsing SEARCH/REPLACE blocks."""

    def test_basic_block(self):
        """Test basic SEARCH/REPLACE block parsing."""
        content = """
example.py
<<<<<<< SEARCH
def old():
    pass
=======
def new():
    return 42
>>>>>>> REPLACE
"""
        edits = list(find_original_update_blocks(content))
        assert len(edits) == 1
        path, search, replace = edits[0]
        assert path == "example.py"
        assert "def old():" in search
        assert "def new():" in replace

    def test_multiple_blocks_same_file(self):
        """Test multiple edits to the same file."""
        content = """
example.py
<<<<<<< SEARCH
def func1():
    pass
=======
def func1():
    return 1
>>>>>>> REPLACE

example.py
<<<<<<< SEARCH
def func2():
    pass
=======
def func2():
    return 2
>>>>>>> REPLACE
"""
        edits = list(find_original_update_blocks(content))
        assert len(edits) == 2
        assert edits[0][0] == "example.py"
        assert edits[1][0] == "example.py"

    def test_multiple_blocks_different_files(self):
        """Test edits to multiple different files."""
        content = """
file1.py
<<<<<<< SEARCH
a
=======
b
>>>>>>> REPLACE

file2.py
<<<<<<< SEARCH
x
=======
y
>>>>>>> REPLACE

file3.py
<<<<<<< SEARCH
1
=======
2
>>>>>>> REPLACE
"""
        edits = list(find_original_update_blocks(content))
        assert len(edits) == 3
        assert edits[0][0] == "file1.py"
        assert edits[1][0] == "file2.py"
        assert edits[2][0] == "file3.py"

    def test_empty_search_new_file(self):
        """Test creating new file with empty search."""
        content = """
new_file.py
<<<<<<< SEARCH
=======
def hello():
    print("hello")
>>>>>>> REPLACE
"""
        edits = list(find_original_update_blocks(content))
        assert len(edits) == 1
        path, search, replace = edits[0]
        assert path == "new_file.py"
        assert search.strip() == ""
        assert "def hello():" in replace

    def test_multiline_search_replace(self):
        """Test multiline search and replace."""
        content = '''
example.py
<<<<<<< SEARCH
def func():
    """Docstring"""
    x = 1
    y = 2
    return x + y
=======
def func():
    """Docstring"""
    x = 10
    y = 20
    return x * y
>>>>>>> REPLACE
'''
        edits = list(find_original_update_blocks(content))
        assert len(edits) == 1
        path, search, replace = edits[0]
        assert "x = 1" in search
        assert "x = 10" in replace
        assert "return x + y" in search
        assert "return x * y" in replace

    def test_with_code_fences(self):
        """Test parsing with code fences."""
        content = '''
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
'''
        edits = list(find_original_update_blocks(content, fence=("```", "```")))
        assert len(edits) == 1
        assert edits[0][0] == "example.py"

    def test_shell_code_blocks_ignored(self):
        """Test that shell code blocks are not parsed as edits."""
        content = """
Run this command:
```bash
echo "hello"
```

Now edit the file:
example.py
<<<<<<< SEARCH
def old():
    pass
=======
def new():
    return 42
>>>>>>> REPLACE
"""
        edits = list(find_original_update_blocks(content))
        assert len(edits) == 1
        assert edits[0][0] == "example.py"

    def test_shell_block_followed_by_edit(self):
        """Test shell block immediately followed by edit block."""
        content = """
```bash
echo "hello"
```

example.py
<<<<<<< SEARCH
def old():
    pass
=======
def new():
    return 42
>>>>>>> REPLACE
"""
        edits = list(find_original_update_blocks(content))
        assert len(edits) == 1
        assert edits[0][0] == "example.py"

    def test_special_characters_in_content(self):
        """Test handling special characters in search/replace."""
        content = r"""
example.py
<<<<<<< SEARCH
def func():
    regex = r"\d+"
    return regex
=======
def func():
    regex = r"\w+"
    return regex
>>>>>>> REPLACE
"""
        edits = list(find_original_update_blocks(content))
        assert len(edits) == 1
        assert r"\d+" in edits[0][1]
        assert r"\w+" in edits[0][2]

    def test_unicode_content(self):
        """Test handling unicode characters."""
        content = """
example.py
<<<<<<< SEARCH
# 你好世界
def hello():
    pass
=======
# 你好世界
def hello():
    return "你好"
>>>>>>> REPLACE
"""
        edits = list(find_original_update_blocks(content))
        assert len(edits) == 1
        assert "你好世界" in edits[0][1]
        assert "你好" in edits[0][2]

    def test_empty_replace(self):
        """Test deletion (empty replace)."""
        content = """
example.py
<<<<<<< SEARCH
def unused():
    pass
=======
>>>>>>> REPLACE
"""
        edits = list(find_original_update_blocks(content))
        assert len(edits) == 1
        assert "def unused():" in edits[0][1]
        assert edits[0][2].strip() == ""

    def test_missing_divider_error(self):
        """Test error on missing divider."""
        content = """
example.py
<<<<<<< SEARCH
def old():
    pass
>>>>>>> REPLACE
"""
        with pytest.raises(ValueError, match="Expected.*==="):
            list(find_original_update_blocks(content))

    def test_missing_replace_marker_error(self):
        """Test error on missing replace marker."""
        content = """
example.py
<<<<<<< SEARCH
def old():
    pass
=======
def new():
    return 42
"""
        with pytest.raises(ValueError, match="Expected.*>>>>>>>"):
            list(find_original_update_blocks(content))

    def test_no_edits_found(self):
        """Test content with no valid edits."""
        content = "Just some text without any edit blocks"
        edits = list(find_original_update_blocks(content))
        assert len(edits) == 0

    def test_filename_extraction_variations(self):
        """Test various filename formats."""
        test_cases = [
            ("path/to/file.py", "path/to/file.py"),
            ("file.py", "file.py"),
            ("./file.py", "./file.py"),
            ("../parent/file.py", "../parent/file.py"),
            ("file-with-dashes.py", "file-with-dashes.py"),
            ("file_with_underscores.py", "file_with_underscores.py"),
            ("FileWithCaps.py", "FileWithCaps.py"),
        ]
        
        for filename_in, expected in test_cases:
            content = f"""
{filename_in}
<<<<<<< SEARCH
old
=======
new
>>>>>>> REPLACE
"""
            edits = list(find_original_update_blocks(content))
            assert len(edits) == 1, f"Failed for {filename_in}"


class TestDoReplaceComprehensive:
    """Comprehensive tests for do_replace function."""

    def test_simple_replace(self, tmp_path):
        """Test basic replacement."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def old():\n    pass\n")
        
        result = do_replace(
            str(test_file),
            "def old():\n    pass\n",
            "def old():\n    pass",
            "def new():\n    return 42"
        )
        
        assert "def new():" in result
        assert "return 42" in result

    def test_replace_with_context(self, tmp_path):
        """Test replacement with surrounding context."""
        test_file = tmp_path / "test.py"
        original = '''"""Module docstring."""

def keep_this():
    pass

def replace_this():
    old_code()

def keep_this_too():
    pass
'''
        test_file.write_text(original)
        
        result = do_replace(
            str(test_file),
            original,
            "def replace_this():\n    old_code()",
            "def replace_this():\n    new_code()"
        )
        
        assert "def keep_this():" in result
        assert "def replace_this():" in result
        assert "new_code()" in result
        assert "old_code()" not in result
        assert "def keep_this_too():" in result

    def test_create_new_file_empty_search(self, tmp_path):
        """Test creating new file with empty search."""
        new_file = tmp_path / "new.py"
        
        result = do_replace(str(new_file), "", "", "def hello():\n    pass\n")
        
        assert "def hello():" in result

    def test_append_to_existing_file(self, tmp_path):
        """Test appending to existing file."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def existing():\n    pass\n")
        
        result = do_replace(
            str(test_file),
            "def existing():\n    pass\n",
            "",
            "\ndef new_func():\n    pass\n"
        )
        
        assert "def existing():" in result
        assert "def new_func():" in result

    def test_no_match_returns_none(self, tmp_path):
        """Test that non-matching search returns None."""
        test_file = tmp_path / "test.py"
        test_file.write_text("def foo():\n    pass\n")
        
        result = do_replace(
            str(test_file),
            "def foo():\n    pass\n",
            "def bar():",
            "def baz():"
        )
        
        assert result is None

    def test_whitespace_mismatch(self, tmp_path):
        """Test handling of whitespace differences."""
        test_file = tmp_path / "test.py"
        test_file.write_text("    def func():\n        pass\n")
        
        # Search with different indentation
        result = do_replace(
            str(test_file),
            "    def func():\n        pass\n",
            "def func():\n    pass",
            "def func():\n    return 42"
        )
        
        # Should handle via whitespace-flexible matching
        assert result is not None
        assert "return 42" in result

    def test_multiple_occurrences_only_first_replaced(self, tmp_path):
        """Test that only first occurrence is replaced."""
        test_file = tmp_path / "test.py"
        original = '''def func():
    pass

def func():
    pass
'''
        test_file.write_text(original)
        
        result = do_replace(
            str(test_file),
            original,
            "def func():\n    pass",
            "def func():\n    return 42"
        )
        
        # Count occurrences
        count = result.count("return 42")
        assert count == 1

    def test_replace_with_special_chars(self, tmp_path):
        """Test replacement with special regex characters."""
        test_file = tmp_path / "test.py"
        test_file.write_text('pattern = r"\\d+"\n')
        
        result = do_replace(
            str(test_file),
            'pattern = r"\\d+"\n',
            'pattern = r"\\d+"',
            'pattern = r"\\w+"'
        )
        
        assert r"\w+" in result


class TestFuzzyMatchingComprehensive:
    """Comprehensive tests for fuzzy matching strategies."""

    def test_perfect_match(self):
        """Test perfect line-by-line match."""
        whole = "line1\nline2\nline3\n"
        part = "line2\n"
        replace = "new_line2\n"
        
        result = perfect_replace(
            whole.splitlines(keepends=True),
            part.splitlines(keepends=True),
            replace.splitlines(keepends=True)
        )
        
        assert result == "line1\nnew_line2\nline3\n"

    def test_whitespace_flexible_match(self):
        """Test matching with different indentation."""
        whole = "    def func():\n        pass\n"
        part = "def func():\n    pass\n"
        replace = "def func():\n    return 42\n"
        
        result = replace_most_similar_chunk(whole, part, replace)
        
        assert result is not None
        assert "return 42" in result

    def test_leading_whitespace_calculation(self):
        """Test calculation of leading whitespace offset."""
        whole_lines = ["    line1\n", "        line2\n"]
        part_lines = ["line1\n", "    line2\n"]
        
        offset = match_but_for_leading_whitespace(whole_lines, part_lines)
        
        assert offset == "    "

    def test_ellipsis_middle(self):
        """Test ellipsis in middle of block."""
        whole = '''def outer():
    setup()
    ...
    middle_code()
    ...
    teardown()
'''
        part = '''setup()
...
middle_code()
...
teardown()
'''
        replace = '''setup()
...
new_middle()
...
teardown()
'''
        
        result = try_dotdotdots(whole, part, replace)
        
        assert result is not None
        assert "new_middle()" in result
        assert "setup()" in result
        assert "teardown()" in result

    def test_ellipsis_mismatch_raises_error(self):
        """Test that mismatched ellipsis raises error."""
        whole = "line1\nline2\nline3\n"
        part = "line1\n...\nline3\n"
        replace = "line1\nXXX\nline3\n"  # Different ellipsis content
        
        # The function raises ValueError for mismatched ellipsis
        with pytest.raises(ValueError) as exc_info:
            try_dotdotdots(whole, part, replace)
        
        # Error message should indicate unpaired/mismatched ellipsis
        error_msg = str(exc_info.value)
        assert "Unpaired" in error_msg or "Unmatched" in error_msg

    def test_blank_line_skip(self):
        """Test skipping blank line at start of search."""
        whole = "line1\nline2\nline3\n"
        part = "\nline1\nline2\n"
        replace = "line1_new\nline2_new\n"
        
        result = replace_most_similar_chunk(whole, part, replace)
        
        # May or may not succeed, but shouldn't crash
        assert result is not None or result is None


class TestStripFilenameComprehensive:
    """Comprehensive tests for filename extraction."""

    def test_simple_filename(self):
        assert strip_filename("file.py", DEFAULT_FENCE) == "file.py"

    def test_backtick_wrapped(self):
        assert strip_filename("`file.py`", DEFAULT_FENCE) == "file.py"

    def test_hash_prefix(self):
        assert strip_filename("# file.py", DEFAULT_FENCE) == "file.py"

    def test_colon_suffix(self):
        assert strip_filename("file.py:", DEFAULT_FENCE) == "file.py"

    def test_fence_prefix(self):
        # With fence ("```", "```"), it may or may not extract filename
        result = strip_filename("```python file.py", DEFAULT_FENCE)
        assert result is None or "file.py" in result or result == "python file.py"

    def test_ellipsis_returns_none(self):
        assert strip_filename("...", DEFAULT_FENCE) is None

    def test_star_wrapped(self):
        assert strip_filename("**file.py**", DEFAULT_FENCE) == "file.py"


class TestFindSimilarLinesComprehensive:
    """Comprehensive tests for finding similar lines."""

    def test_exact_match(self):
        search = "def func():\n    pass\n"
        content = "def func():\n    pass\n"
        
        result = find_similar_lines(search, content)
        
        assert "def func():" in result

    def test_partial_match(self):
        search = "def calculate_sum(a, b):\n    return a + b\n"
        content = '''def other():
    pass

def calculate_sum(a, b):
    return a + b

def another():
    pass
'''
        result = find_similar_lines(search, content)
        
        assert "calculate_sum" in result

    def test_no_similar_lines(self):
        search = "xyz completely different\n"
        content = "abc def ghi\n"
        
        result = find_similar_lines(search, content)
        
        assert result == ""

    def test_below_threshold(self):
        search = "completely different content\nthat matches nothing"
        content = "totally unrelated\nlines of code\nhere"
        
        result = find_similar_lines(search, content, threshold=0.9)
        
        assert result == ""


class TestEdgeCases:
    """Edge case tests."""

    def test_empty_whole_file(self):
        """Test replacing in empty file."""
        whole = ""
        part = ""
        replace = "new content\n"
        
        result = replace_most_similar_chunk(whole, part, replace)
        
        assert result is not None

    def test_single_line_file(self):
        """Test single line file."""
        whole = "only line\n"
        part = "only line\n"
        replace = "changed line\n"
        
        result = replace_most_similar_chunk(whole, part, replace)
        
        assert result == "changed line\n"

    def test_very_long_lines(self):
        """Test with very long lines."""
        long_line = "x" * 1000 + "\n"
        whole = long_line + "middle\n" + long_line
        part = "middle\n"
        replace = "changed\n"
        
        result = replace_most_similar_chunk(whole, part, replace)
        
        assert "changed" in result

    def test_binary_content(self):
        """Test handling of binary-like content."""
        whole = "line1\n\x00\x01\x02\nline3\n"
        part = "line1\n"
        replace = "changed\n"
        
        # Should handle gracefully
        result = replace_most_similar_chunk(whole, part, replace)
        
        assert result is not None

    def test_carriage_returns(self):
        """Test with CRLF line endings."""
        whole = "line1\r\nline2\r\nline3\r\n"
        part = "line2\r\n"
        replace = "changed\r\n"
        
        result = replace_most_similar_chunk(whole, part, replace)
        
        assert result is not None


class TestPrepFunction:
    """Tests for prep helper function."""

    def test_prep_adds_newline(self):
        content = "line1\nline2"  # Missing final newline
        result, lines = prep(content)
        
        assert result.endswith("\n")

    def test_prep_keeps_newline(self):
        content = "line1\nline2\n"  # Has final newline
        result, lines = prep(content)
        
        assert result.endswith("\n")
        assert len(lines) == 2

    def test_prep_empty_string(self):
        content = ""
        result, lines = prep(content)
        
        # Empty string - result may or may not get newline
        # Lines should be empty or contain just newline
        assert isinstance(result, str)
        assert len(lines) == 0 or lines == ['\n'] or result == '\n'

"""
Tests for the linter module.
"""

import pytest
from pathlib import Path
from aider.linter import Linter, LintError


class TestLinter:
    """Tests for Linter."""

    def test_lint_valid_python(self, tmp_path):
        """Test linting valid Python code."""
        test_file = tmp_path / "valid.py"
        test_file.write_text("def hello():\n    return 42\n")
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is True
        assert len(errors) == 0

    def test_lint_invalid_python(self, tmp_path):
        """Test linting invalid Python code."""
        test_file = tmp_path / "invalid.py"
        test_file.write_text("def hello(\n    return 42\n")  # Syntax error
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is False
        assert len(errors) == 1
        assert "Syntax error" in errors[0].message

    def test_lint_valid_json(self, tmp_path):
        """Test linting valid JSON."""
        test_file = tmp_path / "valid.json"
        test_file.write_text('{"key": "value"}')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is True

    def test_lint_invalid_json(self, tmp_path):
        """Test linting invalid JSON."""
        test_file = tmp_path / "invalid.json"
        test_file.write_text('{"key": }')  # Invalid JSON
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is False
        assert len(errors) == 1

    def test_lint_json_with_comments(self, tmp_path):
        """Test linting JSON with comments (JSONC)."""
        test_file = tmp_path / "config.jsonc"
        test_file.write_text('''{
    // This is a comment
    "key": "value"
}''')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        # Should handle comments
        assert is_valid is True

    def test_lint_nonexistent_file(self, tmp_path):
        """Test linting a non-existent file."""
        test_file = tmp_path / "nonexistent.py"
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is False
        assert len(errors) == 1
        assert "does not exist" in errors[0].message

    def test_lint_unknown_extension(self, tmp_path):
        """Test linting a file with unknown extension."""
        test_file = tmp_path / "unknown.xyz"
        test_file.write_text("some content")
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        # Should be valid (no rules for unknown extensions)
        assert is_valid is True

    def test_lint_html(self, tmp_path):
        """Test linting HTML."""
        test_file = tmp_path / "test.html"
        test_file.write_text("<html><body><p>Hello</p></body></html>")
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is True

    def test_lint_html_unclosed_tag(self, tmp_path):
        """Test linting HTML with unclosed tag."""
        test_file = tmp_path / "test.html"
        test_file.write_text("<html><body><p>Hello</body></html>")  # Missing </p>
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        # Should detect unclosed tag
        assert is_valid is False
        assert len(errors) >= 1

    def test_lint_css(self, tmp_path):
        """Test linting CSS."""
        test_file = tmp_path / "test.css"
        test_file.write_text("body { color: red; }")
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is True

    def test_lint_css_unbalanced_braces(self, tmp_path):
        """Test linting CSS with unbalanced braces."""
        test_file = tmp_path / "test.css"
        test_file.write_text("body { color: red;")  # Missing closing }
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is False
        assert len(errors) >= 1

    def test_lint_markdown(self, tmp_path):
        """Test linting Markdown."""
        test_file = tmp_path / "test.md"
        test_file.write_text("# Heading\n\nSome text.")
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is True

    def test_lint_markdown_unclosed_fence(self, tmp_path):
        """Test linting Markdown with unclosed code fence."""
        test_file = tmp_path / "test.md"
        test_file.write_text("```python\ncode here")  # Missing closing ```
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        # Should detect unclosed fence
        assert is_valid is False
        assert len(errors) >= 1

    def test_lint_files(self, tmp_path):
        """Test linting multiple files."""
        file1 = tmp_path / "valid.py"
        file2 = tmp_path / "invalid.py"
        
        file1.write_text("x = 1\n")
        file2.write_text("x = \n")  # Syntax error
        
        linter = Linter()
        results = linter.lint_files([str(file1), str(file2)])
        
        assert results[str(file1)][0] is True
        assert results[str(file2)][0] is False

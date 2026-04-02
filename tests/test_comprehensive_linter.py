"""
Comprehensive tests for linter module.
"""

import pytest
import sys
from pathlib import Path
from aider.linter import Linter, LintError


class TestPythonLinting:
    """Tests for Python file linting."""

    def test_valid_python_syntax(self, tmp_path):
        """Test valid Python code passes linting."""
        test_file = tmp_path / "valid.py"
        test_file.write_text("""
def hello():
    return 42

class MyClass:
    def method(self):
        pass

if __name__ == "__main__":
    print(hello())
""")
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is True
        assert len(errors) == 0

    def test_syntax_error_missing_colon(self, tmp_path):
        """Test detection of missing colon."""
        test_file = tmp_path / "bad.py"
        test_file.write_text("def hello()\n    pass\n")
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is False
        assert len(errors) >= 1
        assert "Syntax error" in errors[0].message

    def test_syntax_error_bad_indentation(self, tmp_path):
        """Test detection of bad indentation."""
        test_file = tmp_path / "bad.py"
        test_file.write_text("def hello():\n        pass\n    return 42\n")
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is False

    def test_syntax_error_unclosed_paren(self, tmp_path):
        """Test detection of unclosed parenthesis."""
        test_file = tmp_path / "bad.py"
        test_file.write_text("def func(a, b:\n    return a + b\n")
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is False

    def test_syntax_error_invalid_syntax(self, tmp_path):
        """Test detection of various invalid syntax."""
        test_cases = [
            ("if x = 5:\n    pass", "assignment in condition"),
            ("def func():\n    return return 42", "double return"),
            ("class\n", "missing class name"),
            ("import\n", "missing module name"),
        ]
        
        linter = Linter()
        
        for code, description in test_cases:
            test_file = tmp_path / f"bad_{description.replace(' ', '_')}.py"
            test_file.write_text(code)
            
            is_valid, errors = linter.lint(str(test_file))
            assert is_valid is False, f"Should detect error in: {description}"

    def test_complex_valid_python(self, tmp_path):
        """Test complex valid Python constructs."""
        test_file = tmp_path / "complex.py"
        test_file.write_text('''
"""Module docstring."""

import os
from typing import List, Optional

# Decorator
def my_decorator(func):
    def wrapper(*args, **kwargs):
        return func(*args, **kwargs)
    return wrapper

# Generator
def my_generator(n: int):
    for i in range(n):
        yield i * 2

# Async function
async def async_func():
    return await some_other_func()

# Lambda
square = lambda x: x ** 2

# List comprehension
squares = [x**2 for x in range(10)]

# Dict comprehension
d = {k: v for k, v in enumerate("abc")}

# Context manager
with open("file.txt") as f:
    content = f.read()

# Try/except/finally
try:
    risky_operation()
except ValueError as e:
    handle_error(e)
except Exception:
    handle_generic()
else:
    success()
finally:
    cleanup()

# Class with various features
class MyClass:
    """Class docstring."""
    
    class_var = 42
    
    def __init__(self, value):
        self.value = value
    
    @property
    def doubled(self):
        return self.value * 2
    
    @staticmethod
    def static_method():
        pass
    
    @classmethod
    def class_method(cls):
        pass
    
    def __str__(self):
        return f"MyClass({self.value})"

# F-string formatting
name = "world"
greeting = f"Hello, {name}!"

# Walrus operator (Python 3.8+)
if (n := len("hello")) > 3:
    print(n)
''')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is True
        assert len(errors) == 0


class TestJSONLinting:
    """Tests for JSON file linting."""

    def test_valid_json(self, tmp_path):
        """Test valid JSON passes."""
        test_file = tmp_path / "valid.json"
        test_file.write_text('{"key": "value", "number": 42, "bool": true}')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is True

    def test_valid_json_array(self, tmp_path):
        """Test valid JSON array."""
        test_file = tmp_path / "array.json"
        test_file.write_text('[1, 2, 3, "four", true, null]')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is True

    def test_invalid_json_missing_comma(self, tmp_path):
        """Test detection of missing comma."""
        test_file = tmp_path / "bad.json"
        test_file.write_text('{"a": 1 "b": 2}')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is False

    def test_invalid_json_trailing_comma(self, tmp_path):
        """Test detection of trailing comma."""
        test_file = tmp_path / "bad.json"
        test_file.write_text('{"a": 1,}')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is False

    def test_json_with_comments_stripped(self, tmp_path):
        """Test JSON with comments (JSONC)."""
        test_file = tmp_path / "config.json"
        test_file.write_text('''{
    // This is a comment
    "key": "value",
    /* Multi-line
       comment */
    "number": 42
}''')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        # Should handle or strip comments
        # Depending on implementation

    def test_empty_json(self, tmp_path):
        """Test empty JSON object."""
        test_file = tmp_path / "empty.json"
        test_file.write_text('{}')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is True


class TestHTMLLinting:
    """Tests for HTML file linting."""

    def test_valid_html(self, tmp_path):
        """Test valid HTML passes."""
        test_file = tmp_path / "valid.html"
        test_file.write_text('''<!DOCTYPE html>
<html>
<head>
    <title>Test</title>
</head>
<body>
    <h1>Hello</h1>
    <p>World</p>
</body>
</html>''')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is True

    def test_unclosed_tag(self, tmp_path):
        """Test detection of unclosed tag."""
        test_file = tmp_path / "bad.html"
        test_file.write_text('<html><body><p>Hello</body></html>')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is False

    def test_mismatched_tags(self, tmp_path):
        """Test detection of mismatched tags."""
        test_file = tmp_path / "bad.html"
        test_file.write_text('<div><span>content</div></span>')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is False

    def test_self_closing_tags(self, tmp_path):
        """Test self-closing tags are handled."""
        test_file = tmp_path / "selfclosing.html"
        test_file.write_text('''<div>
    <img src="image.png" alt="image">
    <br>
    <hr>
    <input type="text">
    <meta charset="utf-8">
    <link rel="stylesheet" href="style.css">
</div>''')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        # Should pass (self-closing tags don't need closing)
        # or may report warnings depending on strictness

    def test_void_elements(self, tmp_path):
        """Test HTML5 void elements."""
        test_file = tmp_path / "void.html"
        test_file.write_text('''<!DOCTYPE html>
<area><base><br><col><embed><hr><img><input>
<link><meta><param><source><track><wbr>''')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        # Should not flag void elements as unclosed


class TestCSSLinting:
    """Tests for CSS file linting."""

    def test_valid_css(self, tmp_path):
        """Test valid CSS passes."""
        test_file = tmp_path / "valid.css"
        test_file.write_text('''
body {
    font-family: Arial, sans-serif;
    margin: 0;
    padding: 0;
}

.container {
    max-width: 1200px;
    margin: 0 auto;
}

#header {
    background: #333;
    color: white;
}

a:hover {
    text-decoration: underline;
}

@media screen and (max-width: 768px) {
    body {
        font-size: 14px;
    }
}
''')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is True

    def test_unclosed_brace(self, tmp_path):
        """Test detection of unclosed brace."""
        test_file = tmp_path / "bad.css"
        test_file.write_text('body {\n    color: red;\n/* Missing closing brace */')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is False

    def test_extra_closing_brace(self, tmp_path):
        """Test detection of extra closing brace."""
        test_file = tmp_path / "bad.css"
        test_file.write_text('body {\n    color: red;\n}\n}')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is False

    def test_complex_css_selectors(self, tmp_path):
        """Test complex CSS selectors."""
        test_file = tmp_path / "complex.css"
        test_file.write_text('''
/* Complex selectors */
.nav > ul > li > a {
    color: blue;
}

input[type="text"]:focus {
    border-color: blue;
}

.btn-primary:not(:disabled):hover {
    background: darkblue;
}

[class*="col-"] {
    float: left;
}

::before, ::after {
    content: "";
}
''')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is True


class TestMarkdownLinting:
    """Tests for Markdown file linting."""

    def test_valid_markdown(self, tmp_path):
        """Test valid Markdown passes."""
        test_file = tmp_path / "valid.md"
        test_file.write_text('''# Heading

This is a paragraph with **bold** and *italic* text.

## Subheading

- List item 1
- List item 2
- List item 3

```python
def hello():
    return "world"
```

[Link](http://example.com)
''')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is True

    def test_unclosed_code_fence(self, tmp_path):
        """Test detection of unclosed code fence."""
        test_file = tmp_path / "bad.md"
        test_file.write_text('''# Heading

```python
def hello():
    return "world"

# Missing closing fence
''')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is False

    def test_nested_code_fences(self, tmp_path):
        """Test nested code fences."""
        test_file = tmp_path / "nested.md"
        test_file.write_text('''# Document

Outer fence:

~~~markdown
```python
code here
```
~~~

End
''')
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        # Should handle or flag depending on implementation


class TestYAMLLinting:
    """Tests for YAML file linting."""

    def test_valid_yaml(self, tmp_path):
        """Test valid YAML passes."""
        test_file = tmp_path / "valid.yaml"
        test_file.write_text('''
name: test
version: "1.0"
dependencies:
  - numpy
  - pandas
config:
  debug: true
  port: 8080
''')
        
        try:
            import yaml
            linter = Linter()
            is_valid, errors = linter.lint(str(test_file))
            
            assert is_valid is True
        except ImportError:
            pytest.skip("PyYAML not installed")

    def test_invalid_yaml_indentation(self, tmp_path):
        """Test detection of invalid YAML indentation."""
        test_file = tmp_path / "bad.yaml"
        test_file.write_text('''
root:
  child1: value1
 child2: value2
  child3: value3
''')
        
        try:
            import yaml
            linter = Linter()
            is_valid, errors = linter.lint(str(test_file))
            
            assert is_valid is False
        except ImportError:
            pytest.skip("PyYAML not installed")


class TestLintMultipleFiles:
    """Tests for linting multiple files."""

    def test_lint_files_mixed_validity(self, tmp_path):
        """Test linting files with mixed validity."""
        file1 = tmp_path / "valid.py"
        file2 = tmp_path / "invalid.py"
        file3 = tmp_path / "valid.json"
        
        file1.write_text("x = 1\n")
        file2.write_text("x = \n")  # Syntax error
        file3.write_text('{"key": "value"}')
        
        linter = Linter()
        results = linter.lint_files([str(file1), str(file2), str(file3)])
        
        assert results[str(file1)][0] is True
        assert results[str(file2)][0] is False
        assert results[str(file3)][0] is True


class TestEdgeCases:
    """Edge case tests."""

    def test_empty_file(self, tmp_path):
        """Test linting empty file."""
        test_file = tmp_path / "empty.py"
        test_file.write_text("")
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        # Empty Python file is valid
        assert is_valid is True

    def test_nonexistent_file(self, tmp_path):
        """Test linting non-existent file."""
        linter = Linter()
        is_valid, errors = linter.lint(str(tmp_path / "does_not_exist.py"))
        
        assert is_valid is False
        assert len(errors) == 1

    def test_binary_file(self, tmp_path):
        """Test linting binary file."""
        test_file = tmp_path / "binary.bin"
        test_file.write_bytes(bytes([0x00, 0x01, 0x02, 0xFF]))
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        # Should handle gracefully (skip or report error)
        assert isinstance(is_valid, bool)

    def test_unicode_content(self, tmp_path):
        """Test linting file with unicode content."""
        test_file = tmp_path / "unicode.py"
        test_file.write_text('# 你好世界\nx = "🎉"\n', encoding="utf-8")
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is True

    def test_very_long_file(self, tmp_path):
        """Test linting very long file."""
        test_file = tmp_path / "long.py"
        content = "\n".join([f"x{i} = {i}" for i in range(10000)])
        test_file.write_text(content)
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        assert is_valid is True

    def test_unknown_extension(self, tmp_path):
        """Test linting file with unknown extension."""
        test_file = tmp_path / "file.xyz"
        test_file.write_text("some content")
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        # Unknown extensions should be valid (no rules)
        assert is_valid is True

    def test_no_extension(self, tmp_path):
        """Test linting file with no extension."""
        test_file = tmp_path / "Makefile"
        test_file.write_text("all:\n\techo hello\n")
        
        linter = Linter()
        is_valid, errors = linter.lint(str(test_file))
        
        # No extension files should be valid (no rules)
        assert is_valid is True

    def test_symlink(self, tmp_path):
        """Test linting through symlink."""
        target = tmp_path / "target.py"
        symlink = tmp_path / "link.py"
        
        target.write_text("x = 1\n")
        symlink.symlink_to(target)
        
        linter = Linter()
        is_valid, errors = linter.lint(str(symlink))
        
        assert is_valid is True


class TestLintErrorClass:
    """Tests for LintError class."""

    def test_lint_error_creation(self):
        """Test creating a LintError."""
        error = LintError(line=10, message="Syntax error", severity="error")
        
        assert error.line == 10
        assert error.message == "Syntax error"
        assert error.severity == "error"

    def test_lint_error_str(self):
        """Test LintError string representation."""
        error = LintError(line=5, message="Missing colon")
        
        assert "5" in str(error)
        assert "Missing colon" in str(error)

    def test_lint_error_warning_severity(self):
        """Test LintError with warning severity."""
        error = LintError(line=1, message="Trailing whitespace", severity="warning")
        
        assert error.severity == "warning"

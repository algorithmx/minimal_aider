"""
Minimal linting for post-edit validation.
Checks that edited files are syntactically valid.
"""

import ast
import json
import re
import subprocess
from pathlib import Path

from aider.prompts import Prompts


class LintError:
    """Represents a lint error."""
    
    def __init__(self, line, message, severity="error"):
        self.line = line
        self.message = message
        self.severity = severity  # "error", "warning"
    
    def __str__(self):
        p = Prompts.get()
        return f"Line {self.line}: {self.message}"


class Linter:
    """
    Linter for validating file edits.
    
    Provides syntax checking for common file types without requiring
    external dependencies (except for some optional advanced checks).
    """
    
    def __init__(self, io=None):
        self.io = io
        self.prompts = Prompts.get()
    
    def lint(self, filepath):
        """
        Check file for errors.
        
        Args:
            filepath: Path to file to check
            
        Returns:
            Tuple of (is_valid, list_of_errors)
        """
        path = Path(filepath)
        
        if not path.exists():
            return False, [LintError(0, self.prompts.errors.lint_file_not_exist)]
        
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            # Binary file - skip linting
            return True, []
        except IOError as e:
            return False, [LintError(0, self.prompts.errors.lint_cannot_read.format(error=e))]
        
        # Route to appropriate linter based on extension
        ext = path.suffix.lower()
        
        if ext == '.py':
            return self._lint_python(content)
        elif ext in ('.json', '.jsonc'):
            return self._lint_json(content)
        elif ext in ('.js', '.jsx', '.ts', '.tsx'):
            return self._lint_javascript(content, path)
        elif ext in ('.html', '.htm'):
            return self._lint_html(content)
        elif ext in ('.css', '.scss', '.sass', '.less'):
            return self._lint_css(content)
        elif ext in ('.yml', '.yaml'):
            return self._lint_yaml(content)
        elif ext in ('.md', '.markdown'):
            return self._lint_markdown(content)
        elif ext in ('.sh', '.bash'):
            return self._lint_bash(content, path)
        
        # Unknown file type - assume valid
        return True, []
    
    def _lint_python(self, content):
        """Check Python syntax using AST."""
        try:
            ast.parse(content)
            return True, []
        except SyntaxError as e:
            error = LintError(
                e.lineno or 1,
                self.prompts.errors.lint_syntax_error.format(msg=e.msg),
                "error"
            )
            return False, [error]
        except ValueError as e:
            # Handle null bytes and other encoding issues
            error = LintError(1, self.prompts.errors.lint_parse_error.format(error=e), "error")
            return False, [error]
    
    def _lint_json(self, content):
        """Check JSON syntax."""
        # Remove comments for JSONC (JSON with comments)
        cleaned = self._remove_json_comments(content)
        
        try:
            json.loads(cleaned)
            return True, []
        except json.JSONDecodeError as e:
            # Try to find the line number
            line = content[:e.pos].count('\n') + 1 if e.pos else 1
            error = LintError(line, self.prompts.errors.lint_json_error.format(msg=e.msg), "error")
            return False, [error]
    
    def _remove_json_comments(self, content):
        """Remove comments from JSONC."""
        # Remove single-line comments
        lines = []
        for line in content.split('\n'):
            # Remove // comments but not inside strings
            cleaned = re.sub(r'(?<!:)//.*$', '', line)
            lines.append(cleaned)
        return '\n'.join(lines)
    
    def _lint_javascript(self, content, path):
        """Check JavaScript syntax using node if available."""
        # Try node --check if available
        try:
            result = subprocess.run(
                ['node', '--check', '-'],
                input=content,
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.returncode == 0:
                return True, []
            
            # Parse error output
            errors = self._parse_node_errors(result.stderr)
            return False, errors
        except (subprocess.TimeoutExpired, FileNotFoundError):
            # node not available - do basic brace/paren balance check
            return self._check_brace_balance(content, ['{', '('], ['}', ')'])
    
    def _lint_html(self, content):
        """Basic HTML validation."""
        errors = []
        
        # Check for unmatched tags (basic)
        # This is a simplified check - won't catch all issues
        tag_pattern = re.compile(r'<(/?)(\w+)[^>]*>')
        stack = []
        
        for match in tag_pattern.finditer(content):
            is_close = match.group(1) == '/'
            tag = match.group(2).lower()
            
            # Skip void elements
            if tag in ('br', 'hr', 'img', 'input', 'meta', 'link', 'area', 'base', 'col', 'embed', 'param', 'source', 'track', 'wbr'):
                continue
            
            if is_close:
                if stack and stack[-1] == tag:
                    stack.pop()
                else:
                    line = content[:match.start()].count('\n') + 1
                    errors.append(LintError(
                        line,
                        self.prompts.errors.lint_html_unexpected_close.format(tag=tag),
                        "error"
                    ))
            else:
                stack.append(tag)
        
        if stack:
            errors.append(LintError(1, self.prompts.errors.lint_html_unclosed_tags.format(tags=stack), "error"))
        
        return len(errors) == 0, errors
    
    def _lint_css(self, content):
        """Basic CSS validation."""
        # Basic brace balance check
        return self._check_brace_balance(content, ['{'], ['}'])
    
    def _lint_yaml(self, content):
        """Check YAML syntax."""
        try:
            import yaml
            yaml.safe_load(content)
            return True, []
        except ImportError:
            # PyYAML not installed - skip
            return True, []
        except yaml.YAMLError as e:
            if hasattr(e, 'problem_mark'):
                line = e.problem_mark.line + 1
            else:
                line = 1
            error = LintError(line, self.prompts.errors.lint_yaml_error.format(error=e), "error")
            return False, [error]
    
    def _lint_markdown(self, content):
        """Basic markdown validation."""
        # Markdown is very permissive, just check for common issues
        errors = []
        
        # Check for unmatched code fences
        fence_pattern = re.compile(r'^```', re.MULTILINE)
        fences = list(fence_pattern.finditer(content))
        
        if len(fences) % 2 != 0:
            # Find the unclosed fence
            last_fence = fences[-1]
            line = content[:last_fence.start()].count('\n') + 1
            errors.append(LintError(line, self.prompts.errors.lint_unclosed_fence, "warning"))
        
        return len(errors) == 0, errors
    
    def _lint_bash(self, content, path):
        """Check bash syntax using bash -n if available."""
        try:
            result = subprocess.run(
                ['bash', '-n'],
                input=content,
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.returncode == 0:
                return True, []
            
            # Parse error output
            errors = []
            for line in result.stderr.split('\n'):
                if 'line' in line.lower() and ':' in line:
                    match = re.search(r'line\s+(\d+)', line, re.IGNORECASE)
                    if match:
                        line_num = int(match.group(1))
                        errors.append(LintError(line_num, line.strip(), "error"))
            
            return False, errors if errors else [LintError(1, result.stderr, "error")]
        except (subprocess.TimeoutExpired, FileNotFoundError):
            # bash not available - skip
            return True, []
    
    def _check_brace_balance(self, content, open_chars, close_chars):
        """Check that braces/parens are balanced."""
        stack = []
        line = 1
        
        for i, char in enumerate(content):
            if char == '\n':
                line += 1
            
            if char in open_chars:
                stack.append((char, line))
            elif char in close_chars:
                idx = close_chars.index(char)
                expected_open = open_chars[idx]
                
                if stack and stack[-1][0] == expected_open:
                    stack.pop()
                else:
                    error = LintError(
                        line,
                        self.prompts.errors.lint_unexpected_close_brace.format(char=char),
                        "error"
                    )
                    return False, [error]
        
        if stack:
            unclosed = [f"'{c}' (line {l})" for c, l in stack]
            error = LintError(
                1,
                self.prompts.errors.lint_unclosed_braces.format(braces=', '.join(unclosed)),
                "error"
            )
            return False, [error]
        
        return True, []
    
    def _parse_node_errors(self, stderr):
        """Parse node.js error output."""
        errors = []
        
        # Typical format: "[stdin]:line:col: message"
        pattern = re.compile(r'\[stdin\]:(\d+):(\d+):\s*(.+)$', re.MULTILINE)
        
        for match in pattern.finditer(stderr):
            line = int(match.group(1))
            message = match.group(3).strip()
            errors.append(LintError(line, message, "error"))
        
        return errors if errors else [LintError(1, stderr, "error")]
    
    def lint_files(self, filepaths):
        """
        Lint multiple files.
        
        Args:
            filepaths: List of file paths to lint
            
        Returns:
            Dict mapping filepath -> (is_valid, errors)
        """
        results = {}
        for filepath in filepaths:
            results[filepath] = self.lint(filepath)
        return results
    
    def format_lint_errors(self, errors):
        """
        Format lint errors for display.
        
        Args:
            errors: List of LintError objects
            
        Returns:
            Formatted string with all errors
        """
        return "\n".join(str(e) for e in errors)

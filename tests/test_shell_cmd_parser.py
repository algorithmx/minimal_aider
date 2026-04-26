"""Tests for shell command suggestion parser."""

import pytest

from aider.shell_cmd_parser import extract_shell_commands


class TestExtractShellCommands:
    """Test shell command extraction from LLM responses."""

    def test_basic_bash_block(self):
        content = "Here is a command:\n```bash\necho hello\n```\nDone."
        result = extract_shell_commands(content)
        assert result == ["echo hello"]

    def test_sh_block(self):
        content = "```sh\nls -la\n```"
        result = extract_shell_commands(content)
        assert result == ["ls -la"]

    def test_shell_block(self):
        content = "```shell\npwd\n```"
        result = extract_shell_commands(content)
        assert result == ["pwd"]

    def test_multiple_blocks(self):
        content = (
            "```bash\necho first\n```\n"
            "```sh\necho second\n```\n"
            "```shell\necho third\n```"
        )
        result = extract_shell_commands(content)
        assert result == ["echo first", "echo second", "echo third"]

    def test_multiline_command(self):
        content = "```bash\n# Install deps\npip install pytest\n```"
        result = extract_shell_commands(content)
        assert result == ["# Install deps\npip install pytest"]

    def test_no_shell_blocks(self):
        content = "Just some text without commands"
        result = extract_shell_commands(content)
        assert result == []

    def test_empty_content(self):
        assert extract_shell_commands("") == []

    def test_none_content(self):
        assert extract_shell_commands(None) == []

    def test_code_block_not_shell(self):
        content = "```python\nprint('hello')\n```"
        result = extract_shell_commands(content)
        assert result == []

    def test_cmd_block(self):
        content = "```cmd\ndir\n```"
        result = extract_shell_commands(content)
        assert result == ["dir"]

    def test_powershell_block(self):
        content = "```powershell\nGet-ChildItem\n```"
        result = extract_shell_commands(content)
        assert result == ["Get-ChildItem"]

    def test_block_without_closing_fence(self):
        content = "```bash\necho hello"
        result = extract_shell_commands(content)
        assert result == ["echo hello"]

    def test_empty_shell_block(self):
        content = "```bash\n```"
        result = extract_shell_commands(content)
        assert result == []

    def test_deduplication_not_done_by_parser(self):
        """Parser returns raw blocks; deduplication is done by caller."""
        content = "```bash\necho dup\n```\n```bash\necho dup\n```"
        result = extract_shell_commands(content)
        assert result == ["echo dup", "echo dup"]

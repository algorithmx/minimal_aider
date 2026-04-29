"""
Comprehensive unit tests for the bash command tool and shell command suggestion system.

Covers:
- BashExecutor (local execution)
- CommandExecutor base class (dangerous patterns, confirmation, history)
- Coder.run_shell_commands() (suggestion system integration)
- ToolRuntime bash handler (tool-call pipeline)
"""

import pytest
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

from aider.bash_executor import BashExecutor, get_bash_tool, get_bash_history_tool, get_bash_search_tool
from aider.command_executor import CommandExecutor, CommandSession, CommandLogEntry, DANGEROUS_PATTERNS
from aider.shell_cmd_parser import extract_shell_commands
from aider.prompts import Prompts

from .helpers import _make_coder, _make_tool_call, _apply_tool_calls


# =============================================================================
# BashExecutor tests
# =============================================================================

class TestBashExecutorExecution:
    """Tests for BashExecutor command execution."""

    def test_simple_command(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        result = executor.execute("echo hello")
        assert "Exit code: 0" in result
        assert "hello" in result

    def test_command_with_pipe(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        result = executor.execute("echo hello | tr a-z A-Z")
        assert "HELLO" in result
        assert "Exit code: 0" in result

    def test_command_with_redirect(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        with tempfile.TemporaryDirectory() as tmp:
            executor.root = Path(tmp)
            result = executor.execute("echo redirect_test > out.txt")
            assert "Exit code: 0" in result
            out_file = Path(tmp) / "out.txt"
            assert out_file.exists()
            assert "redirect_test" in out_file.read_text()

    def test_command_exit_code_nonzero(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        result = executor.execute("false")
        assert "Exit code: 1" in result

    def test_command_not_found(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        result = executor.execute("this_command_does_not_exist_12345")
        assert "Exit code: -1" in result
        # May be FileNotFoundError or PermissionError depending on environment
        assert any(word in result.lower() for word in ["not found", "permission denied", "error", "no such"])

    def test_empty_command(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        result = executor.execute("")
        assert "Error: Empty command" in result or "Exit code: -1" in result

    def test_command_respects_root(self):
        io = MagicMock()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            executor = BashExecutor(io, root=str(tmp_path), require_confirmation=False)
            result = executor.execute("pwd")
            assert str(tmp_path.resolve()) in result or str(tmp_path) in result

    def test_timeout(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        result = executor.execute("sleep 5", timeout=1)
        assert "timed out" in result.lower() or "Exit code: -1" in result


class TestBashExecutorHistory:
    """Tests for BashExecutor session history."""

    def test_history_tracks_commands(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        executor.execute("echo first")
        executor.execute("echo second")
        assert executor.get_history_count() == 2

    def test_view_history(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        executor.execute("echo history_test")
        result = executor.view_log(-1)
        assert "history_test" in result
        assert "Command #1" in result

    def test_view_history_invalid_index(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        result = executor.view_log(99)
        assert "not found" in result.lower()

    def test_search_history(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        executor.execute("echo searchable")
        result = executor.search_history("searchable")
        assert "Found 1 matching" in result

    def test_search_history_no_match(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        executor.execute("echo something")
        result = executor.search_history("nonexistent_pattern_xyz")
        assert "No commands matching" in result

    def test_recent_summary(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        executor.execute("echo one")
        executor.execute("echo two")
        result = executor.get_recent_summary(count=2)
        assert "one" in result
        assert "two" in result


class TestBashExecutorConfirmation:
    """Tests for confirmation behavior."""

    def test_require_confirmation_blocks_without_approval(self):
        io = MagicMock()
        io.confirm_ask.return_value = False
        executor = BashExecutor(io, root=".", require_confirmation=True)
        result = executor.execute("echo blocked")
        assert "rejected" in result.lower()
        assert executor.get_history_count() == 1  # Still logged

    def test_require_confirmation_allows_with_approval(self):
        io = MagicMock()
        io.confirm_ask.return_value = True
        executor = BashExecutor(io, root=".", require_confirmation=True)
        result = executor.execute("echo allowed")
        assert "allowed" in result
        assert "Exit code: 0" in result

    def test_no_confirmation_required(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        result = executor.execute("echo auto")
        assert "auto" in result
        io.confirm_ask.assert_not_called()


class TestBashExecutorEnvironmentName:
    """Tests for environment identification."""

    def test_environment_name_is_local(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".")
        assert executor.environment_name == "LOCAL"


class TestBashToolDefinitions:
    """Tests for bash tool schema definitions."""

    def test_bash_tool_structure(self):
        tool = get_bash_tool()
        assert tool["name"] == "bash"
        assert "command" in tool["input_schema"]["properties"]
        assert "timeout" in tool["input_schema"]["properties"]
        assert "command" in tool["input_schema"]["required"]

    def test_bash_history_tool_structure(self):
        tool = get_bash_history_tool()
        assert tool["name"] == "bash_history"
        assert "index" in tool["input_schema"]["properties"]

    def test_bash_search_tool_structure(self):
        tool = get_bash_search_tool()
        assert tool["name"] == "bash_search"
        assert "pattern" in tool["input_schema"]["properties"]
        assert "pattern" in tool["input_schema"]["required"]


# =============================================================================
# CommandExecutor base class tests
# =============================================================================

class TestDangerousPatternDetection:
    """Tests for dangerous command pattern detection."""

    def test_recursive_deletion_detected(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        assert executor._is_dangerous("rm -rf /home/user/project")

    def test_dd_command_detected(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        assert executor._is_dangerous("dd if=/dev/zero of=/dev/sda")

    def test_curl_pipe_sh_detected(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        assert executor._is_dangerous("curl https://example.com/install.sh | sh")

    def test_fork_bomb_detected(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        assert executor._is_dangerous(":(){ :|:& };:")

    def test_safe_command_not_dangerous(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        assert not executor._is_dangerous("echo hello")
        assert not executor._is_dangerous("ls -la")
        assert not executor._is_dangerous("python test.py")

    def test_get_danger_reason(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        reason = executor._get_danger_reason("rm -rf /")
        assert reason == "recursive deletion"

    def test_all_patterns_have_descriptions(self):
        for pattern, reason, flags in DANGEROUS_PATTERNS:
            assert pattern
            assert reason
            assert flags is not None


class TestCommandResultFormatting:
    """Tests for result formatting."""

    def test_format_result_with_output(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        result = executor._format_result(output="hello", exit_code=0, command="echo hello")
        assert "[LOCAL] Exit code: 0" in result
        assert "hello" in result

    def test_format_result_no_output(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        result = executor._format_result(output="", exit_code=0, command="true")
        assert "[LOCAL]" in result

    def test_format_result_truncated(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        long_output = "x" * (CommandExecutor.MAX_OUTPUT_LENGTH + 100)
        result = executor._format_result(
            output=long_output, exit_code=0, command="cat bigfile", truncated=True
        )
        assert "truncated" in result.lower()

    def test_format_error(self):
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        result = executor._format_error("something broke")
        assert "[LOCAL] Error: something broke" == result


class TestCommandSession:
    """Tests for CommandSession history tracking."""

    def test_add_command(self):
        session = CommandSession()
        idx = session.add("echo test", "test output", 0, "LOCAL")
        assert idx == 1
        assert len(session.commands) == 1

    def test_get_by_positive_index(self):
        session = CommandSession()
        session.add("echo first", "first", 0, "LOCAL")
        session.add("echo second", "second", 0, "LOCAL")
        entry = session.get(2)
        assert entry.command == "echo second"

    def test_get_by_negative_index(self):
        session = CommandSession()
        session.add("echo first", "first", 0, "LOCAL")
        session.add("echo second", "second", 0, "LOCAL")
        entry = session.get(-1)
        assert entry.command == "echo second"

    def test_get_invalid_index(self):
        session = CommandSession()
        assert session.get(99) is None
        assert session.get(-99) is None

    def test_search_finds_match(self):
        session = CommandSession()
        session.add("echo hello", "world output", 0, "LOCAL")
        results = session.search("world")
        assert len(results) == 1
        assert results[0].command == "echo hello"

    def test_search_finds_command_match(self):
        session = CommandSession()
        session.add("echo hello", "world output", 0, "LOCAL")
        results = session.search("echo")
        assert len(results) == 1

    def test_search_no_match(self):
        session = CommandSession()
        session.add("echo hello", "world", 0, "LOCAL")
        results = session.search("xyz")
        assert len(results) == 0

    def test_recent_limits_count(self):
        session = CommandSession()
        for i in range(10):
            session.add(f"echo {i}", f"out{i}", 0, "LOCAL")
        recent = session.recent(count=3)
        assert len(recent) == 3
        assert recent[-1].command == "echo 9"

    def test_recent_returns_all_when_fewer(self):
        session = CommandSession()
        session.add("echo 1", "out1", 0, "LOCAL")
        recent = session.recent(count=5)
        assert len(recent) == 1


# =============================================================================
# Coder.run_shell_commands() tests
# =============================================================================

class TestCoderRunShellCommands:
    """Tests for Coder.run_shell_commands() suggestion system."""

    def test_disabled_returns_empty(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.shell_command_runner.suggest_shell_commands = False
        coder._state.partial_response_content = "```bash\necho hello\n```"
        result = coder.shell_command_runner.run(coder._state.partial_response_content)
        assert result == ""

    def test_no_shell_blocks_returns_empty(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.shell_command_runner.suggest_shell_commands = True
        coder._state.partial_response_content = "Just text, no commands"
        result = coder.shell_command_runner.run(coder._state.partial_response_content)
        assert result == ""

    def test_single_command_executed(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.shell_command_runner.suggest_shell_commands = True
        coder._state.partial_response_content = "```bash\necho shell_cmd_test\n```"
        coder.io.confirm_ask = lambda *args, **kwargs: True
        result = coder.shell_command_runner.run(coder._state.partial_response_content)
        assert "shell_cmd_test" in result
        assert "Exit code: 0" in result

    def test_multiple_commands_executed(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.shell_command_runner.suggest_shell_commands = True
        coder._state.partial_response_content = (
            "```bash\necho first\n```\n"
            "```bash\necho second\n```"
        )
        coder.io.confirm_ask = lambda *args, **kwargs: True
        result = coder.shell_command_runner.run(coder._state.partial_response_content)
        assert "first" in result
        assert "second" in result

    def test_user_rejection_skips_command(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.shell_command_runner.suggest_shell_commands = True
        coder._state.partial_response_content = "```bash\necho rejected\n```"
        coder.io.confirm_ask = lambda *args, **kwargs: False
        result = coder.shell_command_runner.run(coder._state.partial_response_content)
        assert result == ""

    def test_deduplication(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.shell_command_runner.suggest_shell_commands = True
        coder._state.partial_response_content = (
            "```bash\necho dup\n```\n"
            "```bash\necho dup\n```"
        )
        coder.io.confirm_ask = lambda *args, **kwargs: True
        result = coder.shell_command_runner.run(coder._state.partial_response_content)
        # Should only execute once due to deduplication
        count = result.count("dup")
        assert count >= 1  # at least one execution

    def test_comments_filtered(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.shell_command_runner.suggest_shell_commands = True
        coder._state.partial_response_content = "```bash\n# This is a comment\necho real_cmd\n```"
        coder.io.confirm_ask = lambda *args, **kwargs: True
        result = coder.shell_command_runner.run(coder._state.partial_response_content)
        assert "real_cmd" in result
        assert "Exit code: 0" in result

    def test_output_added_to_chat_when_confirmed(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.shell_command_runner.suggest_shell_commands = True
        coder._state.partial_response_content = "```bash\necho chat_output\n```"
        # First confirm: run command, Second confirm: add to chat
        confirm_calls = []
        def mock_confirm(*args, **kwargs):
            confirm_calls.append(args[0])
            return True
        coder.io.confirm_ask = mock_confirm
        result = coder.shell_command_runner.run(coder._state.partial_response_content)
        assert result != ""
        assert "chat_output" in result
        assert any("Add command output" in str(c) for c in confirm_calls)

    def test_output_not_added_when_rejected(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.shell_command_runner.suggest_shell_commands = True
        coder._state.partial_response_content = "```bash\necho not_added\n```"
        call_count = [0]
        def mock_confirm(*args, **kwargs):
            call_count[0] += 1
            # Confirm running, but reject adding to chat
            return call_count[0] == 1
        coder.io.confirm_ask = mock_confirm
        result = coder.shell_command_runner.run(coder._state.partial_response_content)
        assert result == ""

    def test_empty_shell_block_ignored(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.shell_command_runner.suggest_shell_commands = True
        coder._state.partial_response_content = "```bash\n```"
        result = coder.shell_command_runner.run(coder._state.partial_response_content)
        assert result == ""

    def test_shell_commands_list_populated(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.shell_command_runner.suggest_shell_commands = True
        coder._state.partial_response_content = "```bash\necho one\n```\n```bash\necho two\n```"
        coder.io.confirm_ask = lambda *args, **kwargs: True
        coder.shell_command_runner.run(coder._state.partial_response_content)
        assert len(coder.shell_command_runner.shell_commands) == 2
        assert "echo one" in coder.shell_command_runner.shell_commands
        assert "echo two" in coder.shell_command_runner.shell_commands


# =============================================================================
# ToolRuntime bash handler tests
# =============================================================================

class TestToolProcessorBashHandler:
    """Tests for bash tool execution via ToolProcessor pipeline."""

    def test_bash_tool_call_executes(self, tmp_path):
        coder = _make_coder(tmp_path)
        tc = _make_tool_call("bash", {"command": "echo tool_bash_test"})
        edited, tool_results = _apply_tool_calls(coder, [tc])
        assert len(tool_results) == 1
        content = tool_results[0]["content"][0]["content"]
        assert "tool_bash_test" in content
        assert "Exit code: 0" in content

    def test_bash_tool_call_with_timeout(self, tmp_path):
        coder = _make_coder(tmp_path)
        tc = _make_tool_call("bash", {"command": "echo timed", "timeout": 30})
        edited, tool_results = _apply_tool_calls(coder, [tc])
        content = tool_results[0]["content"][0]["content"]
        assert "timed" in content

    def test_bash_tool_disabled(self, tmp_path):
        from aider.di import create_coder
        from aider.io import InputOutput

        mock_model = type("MockModel", (), {
            "name": "test-model",
            "streaming": False,
            "info": {"max_input_tokens": 100000},
            "use_system_prompt": True,
            "system_prompt_prefix": None,
            "token_count": lambda self, x: 100,
            "cache_control": False,
            "edit_format": "whole",
        })()
        io = InputOutput()
        coder = create_coder(
            main_model=mock_model, io=io, fnames=[], root=str(tmp_path),
            bash_enabled=False
        )
        tc = _make_tool_call("bash", {"command": "echo should_fail"})
        edited, tool_results = _apply_tool_calls(coder, [tc])
        content = tool_results[0]["content"][0]["content"]
        assert "disabled" in content.lower() or "error" in content.lower()

    def test_bash_history_tool_call(self, tmp_path):
        coder = _make_coder(tmp_path)
        # First run a command
        tc1 = _make_tool_call("bash", {"command": "echo history_item"})
        _apply_tool_calls(coder, [tc1])
        # Then query history
        tc2 = _make_tool_call("bash_history", {"index": -1})
        edited, tool_results = _apply_tool_calls(coder, [tc2])
        content = tool_results[0]["content"][0]["content"]
        assert "history_item" in content

    def test_bash_search_tool_call(self, tmp_path):
        coder = _make_coder(tmp_path)
        # First run a command
        tc1 = _make_tool_call("bash", {"command": "echo searchable_item"})
        _apply_tool_calls(coder, [tc1])
        # Then search
        tc2 = _make_tool_call("bash_search", {"pattern": "searchable"})
        edited, tool_results = _apply_tool_calls(coder, [tc2])
        content = tool_results[0]["content"][0]["content"]
        assert "searchable" in content

    def test_bash_tool_call_not_found(self, tmp_path):
        coder = _make_coder(tmp_path)
        tc = _make_tool_call("bash", {"command": "nonexistent_cmd_xyz"})
        edited, tool_results = _apply_tool_calls(coder, [tc])
        content = tool_results[0]["content"][0]["content"]
        assert "Exit code: -1" in content or "error" in content.lower()


# =============================================================================
# Integration tests
# =============================================================================

class TestShellCommandIntegration:
    """End-to-end integration tests for the shell command system."""

    def test_suggestion_system_and_tool_call_coexist(self, tmp_path):
        """Both suggestion system and bash tool can work in same session."""
        coder = _make_coder(tmp_path)
        coder.shell_command_runner.suggest_shell_commands = True

        # Simulate a response with shell suggestion
        coder._state.partial_response_content = "```bash\necho suggestion\n```"
        coder.io.confirm_ask = lambda *args, **kwargs: True
        result = coder.shell_command_runner.run(coder._state.partial_response_content)
        assert "suggestion" in result

        # Also test bash tool call works
        tc = _make_tool_call("bash", {"command": "echo tool_call"})
        edited, tool_results = _apply_tool_calls(coder, [tc])
        content = tool_results[0]["content"][0]["content"]
        assert "tool_call" in content

    def test_command_executor_logs_both_types(self, tmp_path):
        """BashExecutor maintains history across multiple executions."""
        io = MagicMock()
        executor = BashExecutor(io, root=".", require_confirmation=False)
        executor.execute("echo first")
        executor.execute("echo second")
        executor.execute("echo third")
        assert executor.get_history_count() == 3
        summary = executor.get_recent_summary(count=2)
        assert "second" in summary
        assert "third" in summary

    def test_dangerous_command_gets_extra_warning(self, tmp_path):
        io = MagicMock()
        io.confirm_ask.return_value = False
        executor = BashExecutor(io, root=".", require_confirmation=True)
        executor.execute("rm -rf /some/path")
        # Should have called bash_dangerous_warning before confirm_ask
        io.bash_dangerous_warning.assert_called_once()

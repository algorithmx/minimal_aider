"""
Local bash command execution using CommandExecutor base class.
"""

import shlex
import subprocess
from pathlib import Path
from typing import Optional

from aider.command_executor import CommandExecutor


class BashExecutor(CommandExecutor):
    """Executes bash commands locally with session history."""
    
    def __init__(self, io, root: str = ".", require_confirmation: bool = True):
        super().__init__(io, require_confirmation)
        self.root = Path(root).resolve()
    
    @property
    def environment_name(self) -> str:
        return "LOCAL"
    
    def _execute_raw(self, command: str, timeout: int) -> dict:
        """Execute command locally via subprocess."""
        # Determine if we need shell=True
        shell_metacharacters = set('|><;&$`(){}~\n!')
        needs_shell = any(ch in command for ch in shell_metacharacters)
        
        try:
            if needs_shell:
                result = subprocess.run(
                    command,
                    shell=True,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    cwd=self.root
                )
            else:
                result = subprocess.run(
                    shlex.split(command),
                    shell=False,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    cwd=self.root
                )
            
            # Combine stdout and stderr
            output_parts = []
            if result.stdout:
                output_parts.append(result.stdout)
            if result.stderr:
                output_parts.append(f"--- stderr ---\n{result.stderr}")
            
            return {
                'output': '\n'.join(output_parts),
                'exit_code': result.returncode,
                'error': None
            }
            
        except subprocess.TimeoutExpired:
            return {'output': '', 'exit_code': -1, 'error': f"Command timed out after {timeout} seconds"}
        except FileNotFoundError as e:
            return {'output': '', 'exit_code': -1, 'error': f"Command not found: {e.filename}"}
        except Exception as e:
            return {'output': '', 'exit_code': -1, 'error': str(e)}
    
    def view_history(self, index: int = -1) -> str:
        """View command from local bash history."""
        return self.view_log(index)

    def search_history(self, pattern: str) -> str:
        """Search local bash history."""
        return CommandExecutor.search_history(self, pattern)


def get_bash_tool() -> dict:
    """Get bash tool definition for Anthropic API."""
    from aider.prompts import Prompts
    prompts = Prompts.get()
    
    return {
        "name": "bash",
        "description": prompts.tools.bash,
        "input_schema": {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "The shell command to execute"
                },
                "timeout": {
                    "type": "integer",
                    "description": "Timeout in seconds (default: 60)",
                    "default": 60
                }
            },
            "required": ["command"]
        }
    }


def get_bash_history_tool() -> dict:
    """Get tool to view bash command history."""
    return {
        "name": "bash_history",
        "description": """View command history from local bash execution.

Use this to:
- Review output from earlier commands  
- See full output that was truncated
- Find results from previous runs

Indices: 1 = first command, -1 = most recent, -2 = second most recent, etc.""",
        "input_schema": {
            "type": "object",
            "properties": {
                "index": {
                    "type": "integer",
                    "description": "Command index: 1=first, -1=most recent (default: -1)",
                    "default": -1
                }
            },
            "required": []
        }
    }


def get_bash_search_tool() -> dict:
    """Get tool to search bash history."""
    return {
        "name": "bash_search",
        "description": "Search through local bash command history for a pattern.",
        "input_schema": {
            "type": "object",
            "properties": {
                "pattern": {
                    "type": "string",
                    "description": "Pattern to search for in commands and outputs"
                }
            },
            "required": ["pattern"]
        }
    }

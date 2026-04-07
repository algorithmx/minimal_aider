"""
Bash command execution with security controls.

This module provides secure shell command execution for minimal_aider,
with user confirmation, dangerous pattern detection, timeouts, and
output limits.
"""

import re
import shlex
import subprocess
from pathlib import Path
from typing import Optional


# Dangerous command patterns that require extra confirmation
DANGEROUS_PATTERNS = [
    (r'rm\s+-[a-zA-Z]*r', "recursive deletion"),
    (r'dd\s+if=', "disk write operation"),
    (r'mkfs', "filesystem creation"),
    (r'>\s*/dev/[sh]d[a-z]', "raw device write"),
    (r':\s*\)\s*\{\s*:\s*:\s*};', "fork bomb"),
    (r'curl\s+.*\|\s*sh', "pipe from network to shell"),
    (r'curl\s+.*\|\s*bash', "pipe from network to bash"),
    (r'wget\s+.*\|\s*sh', "pipe from network to shell"),
    (r'wget\s+.*\|\s*bash', "pipe from network to bash"),
    (r'\brm\s+-rf\s+/', "root deletion"),
    (r'\brm\s+-rf\s+~', "home directory deletion"),
    (r'\brm\s+-rf\s+\*', "wildcard deletion in current dir"),
]


class BashExecutor:
    """Executes bash commands with security controls."""
    
    MAX_OUTPUT_LENGTH = 10000  # Truncate output after this many chars
    DEFAULT_TIMEOUT = 60
    
    def __init__(self, io, root: str = ".", require_confirmation: bool = True):
        """
        Initialize BashExecutor.
        
        Args:
            io: InputOutput instance for user interaction
            root: Working directory for command execution
            require_confirmation: Whether to ask user before executing
        """
        self.io = io
        self.root = Path(root).resolve()
        self.require_confirmation = require_confirmation
    
    def execute(self, command: str, timeout: Optional[int] = None) -> str:
        """
        Execute a bash command with user confirmation.
        
        Args:
            command: The shell command to execute
            timeout: Command timeout in seconds
            
        Returns:
            Command output (stdout + stderr) with exit code info
        """
        if timeout is None:
            timeout = self.DEFAULT_TIMEOUT
        
        # Security check: validate command isn't empty
        if not command or not command.strip():
            return "Error: Empty command"
        
        command = command.strip()
        
        # Check if dangerous
        is_dangerous = self._is_dangerous(command)
        
        # Get user confirmation
        if self.require_confirmation:
            should_run = self._confirm_command(command, is_dangerous)
            if not should_run:
                return "Command rejected by user"
        
        # Print status
        self.io.bash_running(command)
        
        try:
            result = self._run_command(command, timeout)
            return result
        except Exception as e:
            return f"Error executing command: {str(e)}"
    
    def _is_dangerous(self, command: str) -> bool:
        """
        Check if command matches dangerous patterns.
        
        Args:
            command: The command to check
            
        Returns:
            True if command appears dangerous
        """
        for pattern, _ in DANGEROUS_PATTERNS:
            if re.search(pattern, command, re.IGNORECASE):
                return True
        return False
    
    def _get_dangerous_reason(self, command: str) -> Optional[str]:
        """
        Get the reason why a command is considered dangerous.
        
        Args:
            command: The command to check
            
        Returns:
            Reason string or None if not dangerous
        """
        for pattern, reason in DANGEROUS_PATTERNS:
            if re.search(pattern, command, re.IGNORECASE):
                return reason
        return None
    
    def _confirm_command(self, command: str, is_dangerous: bool) -> bool:
        """
        Ask user for confirmation before running command.
        
        Args:
            command: The command to confirm
            is_dangerous: Whether command matches dangerous patterns
            
        Returns:
            True if user confirms, False otherwise
        """
        # Show dangerous warning if applicable
        if is_dangerous:
            reason = self._get_dangerous_reason(command)
            self.io.bash_dangerous_warning(reason)
        
        # Ask for confirmation
        return self.io.confirm_ask("Execute this command?", subject=command)
    
    def _run_command(self, command: str, timeout: int) -> str:
        """
        Actually run the command using subprocess.
        
        Args:
            command: The command to run
            timeout: Timeout in seconds
            
        Returns:
            Command output string
        """
        # Determine if we need shell=True
        # Use shell=False for simple commands, shell=True for pipes/redirects
        shell_metacharacters = set('|><;&$`')
        needs_shell = any(ch in command for ch in shell_metacharacters)
        
        try:
            if needs_shell:
                # Complex command with pipes/redirects - use shell=True
                result = subprocess.run(
                    command,
                    shell=True,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    cwd=self.root
                )
            else:
                # Simple command - use shell=False for safety
                result = subprocess.run(
                    shlex.split(command),
                    shell=False,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    cwd=self.root
                )
            
            # Build output with [LOCAL] prefix for anti-brain-split design
            output_parts = []
            output_parts.append(f"[LOCAL] Exit code: {result.returncode}")
            
            if result.stdout:
                output_parts.append(result.stdout)
            
            if result.stderr:
                output_parts.append(f"--- stderr ---\n{result.stderr}")
            
            full_output = "\n".join(output_parts)
            
            # Truncate if too long
            if len(full_output) > self.MAX_OUTPUT_LENGTH:
                full_output = full_output[:self.MAX_OUTPUT_LENGTH]
                full_output += f"\n\n... [output truncated at {self.MAX_OUTPUT_LENGTH} chars]"
            
            return full_output or "[LOCAL] (no output)"
            
        except subprocess.TimeoutExpired:
            self.io.bash_timeout(timeout)
            return f"Error: Command timed out after {timeout} seconds"
        except FileNotFoundError as e:
            return f"Error: Command not found: {e.filename}"
        except Exception as e:
            return f"Error: {str(e)}"


def get_bash_tool() -> dict:
    """
    Get bash tool definition for Anthropic API.
    
    Returns:
        Tool definition dictionary
    """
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

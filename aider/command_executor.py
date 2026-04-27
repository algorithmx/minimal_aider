"""
Base command executor with session history logging.

Provides common functionality for both local bash and remote SSH execution,
including history tracking, user confirmation, output limits, and result formatting.
"""

import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from pathlib import Path


@dataclass
class CommandLogEntry:
    """Single command execution log entry."""
    index: int
    timestamp: float
    command: str
    output: str
    exit_code: int
    environment: str  # "LOCAL" or "REMOTE: host"


@dataclass  
class CommandSession:
    """Session tracking for command history."""
    session_id: str = field(default_factory=lambda: str(int(time.time())))
    commands: List[CommandLogEntry] = field(default_factory=list)
    
    def add(self, command: str, output: str, exit_code: int, environment: str) -> int:
        """Add command to history. Returns the index (1-based)."""
        entry = CommandLogEntry(
            index=len(self.commands) + 1,
            timestamp=time.time(),
            command=command,
            output=output,
            exit_code=exit_code,
            environment=environment
        )
        self.commands.append(entry)
        return entry.index
    
    def get(self, index: int) -> Optional[CommandLogEntry]:
        """Get command by index (1-based, negative for reverse)."""
        if index < 0:
            idx = len(self.commands) + index
        else:
            idx = index - 1
        
        if 0 <= idx < len(self.commands):
            return self.commands[idx]
        return None
    
    def search(self, pattern: str) -> List[CommandLogEntry]:
        """Search command outputs for pattern."""
        results = []
        for entry in self.commands:
            if pattern.lower() in entry.output.lower() or pattern.lower() in entry.command.lower():
                results.append(entry)
        return results
    
    def recent(self, count: int = 10) -> List[CommandLogEntry]:
        """Get recent commands."""
        return self.commands[-count:] if count < len(self.commands) else self.commands.copy()


# Dangerous command patterns that require extra confirmation
DANGEROUS_PATTERNS = [
    (r'rm\s+-[a-zA-Z]*r', "recursive deletion", 0),
    (r'dd\s+if=', "disk write operation", 0),
    (r'mkfs', "filesystem creation", 0),
    (r'>\s*/dev/[sh]d[a-z]', "raw device write", re.IGNORECASE),
    (r':\(\)\s*\{[^}]*\}\s*;', "fork bomb", re.IGNORECASE),
    (r'curl\s+.*\|\s*sh', "pipe from network to shell", 0),
    (r'curl\s+.*\|\s*bash', "pipe from network to bash", 0),
    (r'wget\s+.*\|\s*sh', "pipe from network to shell", 0),
    (r'wget\s+.*\|\s*bash', "pipe from network to bash", 0),
    (r'\brm\s+-rf\s+/', "root deletion", 0),
    (r'\brm\s+-rf\s+~', "home directory deletion", 0),
    (r'\brm\s+-rf\s+\*', "wildcard deletion in current dir", 0),
]


class CommandExecutor(ABC):
    """
    Base command executor with session history and common functionality.
    
    Subclasses implement _execute_raw() for actual command execution.
    This base class handles confirmation, logging, truncation, and formatting.
    """
    
    MAX_OUTPUT_LENGTH = 10000
    DEFAULT_TIMEOUT = 60
    
    def __init__(self, io, require_confirmation: bool = True):
        self.io = io
        self.require_confirmation = require_confirmation
        self._session = CommandSession()
    
    @property
    @abstractmethod
    def environment_name(self) -> str:
        """Return environment identifier: 'LOCAL' or 'REMOTE: hostname'"""
        pass
    
    @abstractmethod
    def _execute_raw(self, command: str, timeout: int) -> Dict[str, Any]:
        """
        Execute command raw. Subclasses implement this.
        
        Returns dict with:
        - output: str (combined stdout/stderr)
        - exit_code: int
        - error: Optional[str] (if execution failed)
        """
        pass
    
    def execute(self, command: str, timeout: Optional[int] = None) -> str:
        """
        Execute command with full lifecycle: validation, confirmation, execution, logging.
        """
        if timeout is None:
            timeout = self.DEFAULT_TIMEOUT
        
        # Validate
        if not command or not command.strip():
            return self._format_error("Empty command")
        
        command = command.strip()
        
        # Check if dangerous
        is_dangerous = self._is_dangerous(command)
        
        # Get user confirmation
        if self.require_confirmation:
            if not self._confirm_command(command, is_dangerous):
                result = self._format_result(
                    output="Command rejected by user",
                    exit_code=-1,
                    command=command
                )
                self._session.add(command, result, -1, self.environment_name)
                return result
        
        # Execute
        result = self._execute_raw(command, timeout)
        
        # Handle execution error
        if result.get('error'):
            output = self._format_result(
                output=result['error'],
                exit_code=result.get('exit_code', -1),
                command=command
            )
            # Still log it
            self._session.add(command, output, result.get('exit_code', -1), self.environment_name)
            return output
        
        # Truncate if needed
        raw_output = result['output']
        truncated = False
        if len(raw_output) > self.MAX_OUTPUT_LENGTH:
            raw_output = raw_output[:self.MAX_OUTPUT_LENGTH]
            truncated = True
        
        # Format final output
        formatted = self._format_result(
            output=raw_output,
            exit_code=result['exit_code'],
            command=command,
            truncated=truncated
        )
        
        # Log to session history
        self._session.add(command, formatted, result['exit_code'], self.environment_name)
        
        return formatted
    
    def _is_dangerous(self, command: str) -> bool:
        """Check if command matches dangerous patterns."""
        for pattern, _, flags in DANGEROUS_PATTERNS:
            if re.search(pattern, command, flags):
                return True
        return False

    def _get_danger_reason(self, command: str) -> Optional[str]:
        """Get the reason why a command is considered dangerous."""
        for pattern, reason, flags in DANGEROUS_PATTERNS:
            if re.search(pattern, command, flags):
                return reason
        return None
    
    def _confirm_command(self, command: str, is_dangerous: bool) -> bool:
        """Ask user for confirmation before running command."""
        if is_dangerous:
            reason = self._get_danger_reason(command)
            self.io.bash_dangerous_warning(reason)
        
        return self.io.confirm_ask("Execute this command?", subject=command)
    
    def _format_result(self, output: str, exit_code: int, command: str = "", 
                       truncated: bool = False) -> str:
        """Format result with environment prefix."""
        parts = [f"[{self.environment_name}] Exit code: {exit_code}"]
        
        if output:
            parts.append(output)
        
        if truncated:
            parts.append(f"\n... [output truncated at {self.MAX_OUTPUT_LENGTH} chars]")
        
        return "\n".join(parts)
    
    def _format_error(self, message: str) -> str:
        """Format error message."""
        return f"[{self.environment_name}] Error: {message}"
    
    # Session history interface
    
    def get_history_count(self) -> int:
        """Get number of commands in history."""
        return len(self._session.commands)
    
    def view_log(self, index: int) -> str:
        """View specific command from history by index."""
        entry = self._session.get(index)
        if entry is None:
            return f"[{self.environment_name}] Error: Command #{index} not found in history"
        
        return (
            f"[{entry.environment}] Command #{entry.index} (exit: {entry.exit_code})\n"
            f"Command: {entry.command}\n"
            f"---\n"
            f"{entry.output}"
        )
    
    def search_history(self, pattern: str) -> str:
        """Search through command history."""
        results = self._session.search(pattern)
        if not results:
            return f"[{self.environment_name}] No commands matching '{pattern}' found"
        
        lines = [f"[{self.environment_name}] Found {len(results)} matching commands:"]
        for entry in results:
            lines.append(f"\n#{entry.index}: {entry.command}")
            # Show matching snippet
            if pattern.lower() in entry.output.lower():
                # Find matching line
                for line in entry.output.split('\n'):
                    if pattern.lower() in line.lower():
                        lines.append(f"  >> {line[:100]}")
                        break
        return '\n'.join(lines)
    
    def get_recent_summary(self, count: int = 5) -> str:
        """Get summary of recent commands."""
        recent = self._session.recent(count)
        if not recent:
            return f"[{self.environment_name}] No commands in history"
        
        lines = [f"[{self.environment_name}] Recent commands:"]
        for entry in recent:
            lines.append(f"  #{entry.index}: {entry.command[:60]}")
        return '\n'.join(lines)


def get_command_history_tool(environment: str) -> dict:
    """Get tool schema for viewing command history."""
    return {
        "name": f"{environment.lower()}_history",
        "description": f"""View command history for {environment} environment.

Use this to:
- Review output from earlier commands
- Find results from previous runs
- Check what commands were executed

Indices: 1 = first command, -1 = most recent, -2 = second most recent, etc.""",
        "input_schema": {
            "type": "object",
            "properties": {
                "index": {
                    "type": "integer",
                    "description": "Command index: 1=first, -1=most recent (default: -1)"
                }
            },
            "required": []
        }
    }


def get_command_search_tool(environment: str) -> dict:
    """Get tool schema for searching command history."""
    return {
        "name": f"{environment.lower()}_search",
        "description": f"Search through {environment} command history for a pattern.",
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

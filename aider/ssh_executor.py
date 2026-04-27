"""
Remote SSH command execution using CommandExecutor base class.

Uses subprocess + OpenSSH for zero additional dependencies.
Shares session history logging with local bash execution.
"""

import subprocess
import os
from dataclasses import dataclass
from typing import Optional, List

from aider.command_executor import CommandExecutor


@dataclass
class SSHConfig:
    """SSH connection configuration with optional ControlMaster persistence."""
    host: str
    user: Optional[str] = None
    port: int = 22
    key_file: Optional[str] = None
    timeout: int = 60
    
    # ControlMaster settings for persistent connections
    # These use SSH's built-in connection multiplexing (no code complexity)
    control_master: bool = True  # Enable ControlMaster auto
    control_path: str = "~/.ssh/controlmasters/%r@%h:%p"  # Socket path
    control_persist: str = "30m"  # How long to keep connection alive after last use


class SSHExecutor(CommandExecutor):
    """Execute commands on remote machines via SSH."""
    
    # SSH security options
    # Base SSH security options (always applied)
    SSH_OPTIONS = [
        "-o", "BatchMode=yes",           # Prevent password prompts
        "-o", "ConnectTimeout=10",       # Fail fast on network issues
        "-o", "StrictHostKeyChecking=accept-new",  # Verify known hosts
    ]
    
    def __init__(self, io, ssh_config: SSHConfig, require_confirmation: bool = True):
        super().__init__(io, require_confirmation)
        self.config = ssh_config
    
    @property
    def environment_name(self) -> str:
        return f"REMOTE: {self.config.host}"
    
    def _build_ssh_command(self, remote_command: str) -> List[str]:
        """Build SSH command with security and ControlMaster options."""
        cmd = ["ssh"]
        cmd.extend(self.SSH_OPTIONS)
        
        # Add ControlMaster options for persistent connections
        if self.config.control_master:
            control_path = self.config.control_path
            # Expand ~ in control path
            if control_path.startswith("~"):
                import os
                control_path = os.path.expanduser(control_path)
            
            cmd.extend(["-o", f"ControlMaster=auto"])
            cmd.extend(["-o", f"ControlPath={control_path}"])
            cmd.extend(["-o", f"ControlPersist={self.config.control_persist}"])
        
        cmd.extend(["-p", str(self.config.port)])
        
        if self.config.key_file:
            cmd.extend(["-i", os.path.expanduser(self.config.key_file)])
        
        target = f"{self.config.user}@{self.config.host}" if self.config.user else self.config.host
        cmd.append(target)
        cmd.append(remote_command)
        
        return cmd
    
    def _execute_raw(self, command: str, timeout: int) -> dict:
        """Execute command on remote host via SSH."""
        ssh_cmd = self._build_ssh_command(command)
        
        try:
            result = subprocess.run(
                ssh_cmd,
                capture_output=True,
                text=True,
                timeout=timeout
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
        except Exception as e:
            return {'output': '', 'exit_code': -1, 'error': str(e)}


def get_ssh_exec_tool() -> dict:
    """Get ssh_exec tool definition."""
    return {
        "name": "ssh_exec",
        "description": """Execute commands on a REMOTE SERVER via SSH.

Use this for:
- Production server checks: systemctl status, docker ps
- CI/CD pipeline triggers
- Remote deployment: docker-compose up, kubectl apply
- Debugging on specific servers: journalctl, logs

DO NOT use for:
- Local file operations (use 'bash' tool instead)
- Local builds or tests (use 'bash' tool instead)

Requirements:
- SSH keys must be pre-configured in ~/.ssh/ or SSH agent
- Host should be defined in ~/.ssh/config (recommended)

Result format: [REMOTE: <hostname>] Exit code: N""",
        "input_schema": {
            "type": "object",
            "properties": {
                "host": {
                    "type": "string",
                    "description": "Remote hostname or IP address (should match SSH config Host)"
                },
                "command": {
                    "type": "string",
                    "description": "Shell command to execute on remote host"
                },
                "user": {
                    "type": "string",
                    "description": "SSH username (optional, uses SSH config or current user if not set)"
                },
                "timeout": {
                    "type": "integer",
                    "description": "Command timeout in seconds (default: 60)",
                    "default": 60
                }
            },
            "required": ["host", "command"]
        }
    }


def get_ssh_history_tool() -> dict:
    """Get tool to view SSH command history."""
    return {
        "name": "ssh_history",
        "description": """View command history from remote SSH execution.

Use this to:
- Review output from earlier remote commands
- See full output that was truncated
- Find results from previous runs

Indices: 1 = first command, -1 = most recent, -2 = second most recent, etc.""",
        "input_schema": {
            "type": "object",
            "properties": {
                "host": {
                    "type": "string",
                    "description": "Remote hostname (must match ssh_exec host)"
                },
                "index": {
                    "type": "integer",
                    "description": "Command index: 1=first, -1=most recent (default: -1)",
                    "default": -1
                }
            },
            "required": ["host"]
        }
    }


def get_ssh_search_tool() -> dict:
    """Get tool to search SSH history."""
    return {
        "name": "ssh_search",
        "description": "Search through remote SSH command history for a pattern.",
        "input_schema": {
            "type": "object",
            "properties": {
                "host": {
                    "type": "string",
                    "description": "Remote hostname (must match ssh_exec host)"
                },
                "pattern": {
                    "type": "string",
                    "description": "Pattern to search for in commands and outputs"
                }
            },
            "required": ["host", "pattern"]
        }
    }

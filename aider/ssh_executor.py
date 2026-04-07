"""
Remote SSH command execution with security controls.

Uses subprocess + OpenSSH for zero additional dependencies.
Implements anti-brain-split design with clear [REMOTE: host] prefixes.
"""

import subprocess
from dataclasses import dataclass
from typing import Optional, List


@dataclass
class SSHConfig:
    """SSH connection configuration."""
    host: str
    user: Optional[str] = None
    port: int = 22
    key_file: Optional[str] = None
    timeout: int = 30


class SSHExecutor:
    """Execute commands on remote machines via SSH using system OpenSSH."""
    
    MAX_OUTPUT_LENGTH = 10000
    DEFAULT_TIMEOUT = 60
    
    # SSH security options (from Maestro pattern)
    SSH_OPTIONS = [
        "-o", "BatchMode=yes",           # Prevent password prompts
        "-o", "ConnectTimeout=10",       # Fail fast on network issues
        "-o", "StrictHostKeyChecking=accept-new",  # Verify known hosts
    ]
    
    def __init__(self, io, ssh_config: SSHConfig, require_confirmation: bool = True):
        self.io = io
        self.config = ssh_config
        self.require_confirmation = require_confirmation
    
    def execute(self, command: str, timeout: Optional[int] = None) -> str:
        """Execute command on remote host via SSH."""
        if timeout is None:
            timeout = self.DEFAULT_TIMEOUT
        
        # Security: User confirmation
        if self.require_confirmation:
            display = f"[{self.config.host}] {command}"
            if not self.io.confirm_ask("Execute on remote?", subject=display):
                return "[REMOTE] Command rejected by user"
        
        # Build SSH command
        ssh_cmd = self._build_ssh_command(command)
        
        # Execute via subprocess (uses system OpenSSH)
        try:
            result = subprocess.run(
                ssh_cmd,
                capture_output=True,
                text=True,
                timeout=timeout
            )
            
            # Format output with anti-brain-split prefix
            return self._format_result(result)
            
        except subprocess.TimeoutExpired:
            return f"[REMOTE: {self.config.host}] Error: Command timed out after {timeout}s"
        except Exception as e:
            return f"[REMOTE: {self.config.host}] Error: {str(e)}"
    
    def _build_ssh_command(self, remote_command: str) -> List[str]:
        """Build SSH command with security options."""
        cmd = ["ssh"]
        
        # Security options
        cmd.extend(self.SSH_OPTIONS)
        cmd.extend(["-p", str(self.config.port)])
        
        if self.config.key_file:
            cmd.extend(["-i", self.config.key_file])
        
        # Target (use user@host if user specified, else rely on SSH config)
        target = f"{self.config.user}@{self.config.host}" if self.config.user else self.config.host
        cmd.append(target)
        cmd.append(remote_command)
        
        return cmd
    
    def _format_result(self, result: subprocess.CompletedProcess) -> str:
        """Format result with anti-brain-split [REMOTE: host] prefix."""
        parts = []
        parts.append(f"[REMOTE: {self.config.host}] Exit code: {result.returncode}")
        
        if result.stdout:
            parts.append(result.stdout)
        
        if result.stderr:
            parts.append(f"--- stderr ---\n{result.stderr}")
        
        full_output = "\n".join(parts)
        
        # Truncate if needed
        if len(full_output) > self.MAX_OUTPUT_LENGTH:
            full_output = full_output[:self.MAX_OUTPUT_LENGTH]
            full_output += f"\n\n... [output truncated at {self.MAX_OUTPUT_LENGTH} chars]"
        
        return full_output or f"[REMOTE: {self.config.host}] (no output)"


def get_ssh_exec_tool() -> dict:
    """Get ssh_exec tool definition for Anthropic API."""
    return {
        "name": "ssh_exec",
        "description": """Execute commands on a REMOTE SERVER via SSH.

Use this for:
- Production server checks: systemctl status, docker ps
- CI/CD pipeline triggers
- Remote deployment: docker-compose up, kubectl apply
- Debugging on specific servers: journalctl, logs
- Resource-intensive builds on powerful remote machines

DO NOT use for:
- Local file operations (use 'bash' tool instead)
- Local builds or tests (use 'bash' tool instead)
- Operations on the machine where aider is running

Requirements:
- SSH keys must be pre-configured in ~/.ssh/ or SSH agent
- Host should be defined in ~/.ssh/config (recommended)
- Known host key must be accepted (first connection)

Result format: [REMOTE: <hostname>] Exit code: N

Examples:
- Check production status: {"host": "prod.example.com", "command": "systemctl status app"}
- Run tests on CI: {"host": "ci.internal", "command": "cd /app && pytest", "timeout": 300}
- Deploy application: {"host": "api-server-01", "command": "docker-compose up -d"}""",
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

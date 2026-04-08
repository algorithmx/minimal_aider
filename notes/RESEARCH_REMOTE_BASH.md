# Research Report: Remote Bash Execution for AI Coding Agents

**Date:** 2025-01-09  
**Topic:** Secure remote command execution via SSH for minimal_aider  
**Researcher:** AI Assistant

---

## Executive Summary

This report analyzes various approaches for implementing remote bash command execution in AI coding agents, with a focus on security, reliability, and minimal dependencies. After evaluating multiple Python SSH libraries and architectural patterns from industry tools (Claude Code, Maestro, zeroshot), the **subprocess + OpenSSH** approach is recommended for minimal_aider due to its security inheritance, zero additional dependencies, and compatibility with existing SSH infrastructure.

---

## 1. Problem Statement

Modern development workflows increasingly involve remote environments:
- Cloud development VMs (AWS EC2, Google Cloud, Azure)
- Resource-intensive builds on powerful remote machines
- Production-like staging environments
- Cross-platform development (Windows → Linux VMs)

AI coding agents need the ability to execute commands on these remote machines while maintaining:
1. **Security** - Proper authentication, authorization, and audit trails
2. **Usability** - Transparent integration with existing workflows
3. **Reliability** - Connection stability and error handling
4. **Minimal Complexity** - No heavy dependencies or complex setup

---

## 2. Approaches Evaluated

### 2.1 subprocess + OpenSSH (Recommended)

**Description:** Use Python's `subprocess` module to call the system's `ssh` binary.

```python
import subprocess
result = subprocess.run(
    ["ssh", "user@host", "command"],
    capture_output=True,
    text=True
)
```

**Pros:**
- ✅ Inherits all system SSH configuration (~/.ssh/config, keys, agent)
- ✅ Uses battle-tested OpenSSH implementation
- ✅ Zero additional Python dependencies
- ✅ Works with jump hosts, VPNs, custom SSH configs automatically
- ✅ Supports all SSH features (key forwarding, proxy jump, etc.)

**Cons:**
- ❌ Requires OpenSSH binary to be installed (usually present on Unix systems)
- ❌ Less control over connection lifecycle compared to native libraries

**Security:**
- Inherits system's SSH security model
- Respects known_hosts for host key verification
- Supports SSH agent for key management
- No credential storage in Python code

---

### 2.2 Paramiko

**Description:** Pure Python SSH protocol implementation.

```python
import paramiko
ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('host', username='user', key_filename='~/.ssh/id_rsa')
stdin, stdout, stderr = ssh.exec_command('command')
```

**Pros:**
- ✅ Pure Python - no external dependencies
- ✅ Fine-grained control over SSH connections
- ✅ Programmatic access to all SSH features

**Cons:**
- ❌ Can be buggy (noted in parallel-ssh documentation)
- ❌ Performance issues compared to OpenSSH
- ❌ Doesn't use system SSH config by default
- ❌ Host key management must be handled explicitly
- ❌ Additional dependency (~2MB)

**Security Considerations:**
- Must explicitly configure host key verification
- Doesn't inherit system's SSH agent by default
- Credential management is application's responsibility

---

### 2.3 Fabric

**Description:** High-level library built on top of Paramiko for SSH task execution.

```python
from fabric import Connection
conn = Connection('user@host', connect_kwargs={"key_filename": "~/.ssh/id_rsa"})
result = conn.run('command', hide=True)
```

**Pros:**
- ✅ High-level, Pythonic API
- ✅ Task management and orchestration features
- ✅ Good for deployment scripts

**Cons:**
- ❌ Built on Paramiko - inherits its issues
- ❌ Heavy dependency (Paramiko + Invoke)
- ❌ Thread safety issues noted in documentation
- ❌ Poor performance for parallel execution

---

### 2.4 asyncssh

**Description:** Asynchronous SSH client library using asyncio.

```python
import asyncssh
async with asyncssh.connect('host', username='user') as conn:
    result = await conn.run('command')
```

**Pros:**
- ✅ Modern async API
- ✅ Good performance for concurrent connections

**Cons:**
- ❌ EPL license (not compatible with GPL/BSD projects)
- ❌ Requires async/await throughout codebase
- ❌ Additional complexity for synchronous applications

---

## 3. Industry Patterns

### 3.1 Claude Code Remote Control

Claude Code implements session mobility for remote development:

```
┌─────────────────┐                    ┌──────────────────┐
│   Local Host    │                    │    Remote VM     │
│                 │                    │                  │
│  Claude Code    │  SSH Connection    │   Execution      │
│  - AI thinking  │ =================> │   - Commands     │
│  - Decisions    │  Minimal Commands  │   - File ops     │
│  - UI           │ <================= │   - Results      │
│                 │  Output/Results    │                  │
└─────────────────┘                    └──────────────────┘
```

**Key Features:**
- Session state serialization and transfer
- Encrypted transport over SSH
- Path remapping for different filesystems
- Sub-100ms handoff latency

### 3.2 Maestro SSH Remote Execution

Maestro provides configurable per-session SSH settings:

```python
# SSH Spawn Wrapper Configuration
interface SshSpawnWrapConfig {
  command: string;
  args: string[];
  cwd: string;
  prompt?: string;
  customEnvVars?: Record<string, string>;
}

# Built SSH command:
# ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new \
#     -o ConnectTimeout=10 user@host 'cd /project && command'
```

**Security Options:**
- `BatchMode=yes` - Prevents password prompts
- `StrictHostKeyChecking=accept-new` - Accepts new hosts but verifies existing
- `ConnectTimeout=10` - Fails fast on connection issues

### 3.3 zeroshot SSH Execution

zeroshot uses a clean abstraction for SSH execution:

```python
# Proposed Interface
zeroshot run 123 --ssh hetzner-dev           # Uses ~/.ssh/config
zeroshot run 123 --ssh user@host             # Explicit host
zeroshot run 123 --ssh user@host --remote-workspace /opt/workspace
```

**Prerequisites:**
- Claude CLI installed on remote host
- SSH key access configured
- Workspace directory with appropriate permissions

---

## 4. Security Best Practices

### 4.1 SSH Options for Automation

| Option | Purpose |
|--------|---------|
| `BatchMode=yes` | Prevents interactive password prompts |
| `StrictHostKeyChecking=accept-new` | Security: verifies known hosts, accepts new |
| `ConnectTimeout=10` | Fail fast on network issues |
| `ClearAllForwardings=yes` | Disable port forwarding (if not needed) |
| `RequestTTY=no` | No TTY allocation for commands |

### 4.2 Command Execution Security

From security research (Snyk, Semgrep, Sourcery):

1. **Never use `shell=True` with user input** - Risk of command injection
2. **Validate and sanitize commands** - Use allowlists for safe commands
3. **Use least privilege** - Run with minimal necessary permissions
4. **Timeout all commands** - Prevent infinite hangs
5. **Truncate output** - Prevent context window overflow and DoS

### 4.3 Dangerous Patterns to Detect

| Pattern | Risk | Action |
|---------|------|--------|
| `rm -rf /` | Data destruction | Extra confirmation |
| `dd if=` | Disk overwrite | Extra confirmation |
| `curl \| sh` | Remote code execution | Block or warn |
| `:(){ :|:& };:` | Fork bomb | Block |
| `> /dev/sd*` | Raw device write | Block |

---

## 5. Recommended Implementation

### 5.1 Architecture

```python
# Core Components
RemoteBashExecutor
├── SSHConfig (host, user, port, key_file)
├── execute(command, timeout) -> str
├── _build_ssh_command() -> List[str]
└── _validate_command() -> bool

Integration
├── get_remote_bash_tool() -> dict (schema)
├── ToolProcessor._process_remote_bash_calls()
└── Args: --remote-host, --remote-user, --remote-key
```

### 5.2 Implementation Example

```python
import subprocess
from dataclasses import dataclass
from typing import Optional, List


@dataclass
class SSHConfig:
    """SSH connection configuration."""
    host: str
    user: str
    port: int = 22
    key_file: Optional[str] = None
    timeout: int = 30


class RemoteBashExecutor:
    """Execute bash commands on remote machines via SSH."""
    
    MAX_OUTPUT_LENGTH = 10000
    DEFAULT_TIMEOUT = 60
    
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
                return "Command rejected by user"
        
        # Build secure SSH command
        ssh_cmd = self._build_ssh_command(command)
        
        # Execute via subprocess (uses system OpenSSH)
        try:
            result = subprocess.run(
                ssh_cmd,
                capture_output=True,
                text=True,
                timeout=timeout
            )
            
            # Format output
            output = result.stdout
            if result.stderr:
                output += f"\n--- stderr ---\n{result.stderr}"
            if result.returncode != 0:
                output += f"\n[exit code: {result.returncode}]"
            
            # Truncate if needed
            if len(output) > self.MAX_OUTPUT_LENGTH:
                output = output[:self.MAX_OUTPUT_LENGTH] + "... [truncated]"
            
            return output or "(no output)"
            
        except subprocess.TimeoutExpired:
            return f"Error: Command timed out after {timeout}s"
    
    def _build_ssh_command(self, remote_command: str) -> List[str]:
        """Build SSH command with security options."""
        cmd = ["ssh"]
        
        # Security options
        cmd.extend(["-p", str(self.config.port)])
        cmd.extend(["-o", "BatchMode=yes"])
        cmd.extend(["-o", "ConnectTimeout=10"])
        cmd.extend(["-o", "StrictHostKeyChecking=accept-new"])
        
        if self.config.key_file:
            cmd.extend(["-i", self.config.key_file])
        
        # Target
        cmd.append(f"{self.config.user}@{self.config.host}")
        cmd.append(remote_command)
        
        return cmd
```

### 5.3 Tool Schema

```json
{
    "name": "remote_bash",
    "description": "Execute a shell command on a remote machine via SSH.\n\nRequires SSH access to be pre-configured (keys in ~/.ssh/, SSH agent, or explicit key file).\n\nExamples:\n- Run tests: pytest tests/\n- Check status: systemctl status app\n- Deploy: docker-compose up -d",
    "input_schema": {
        "type": "object",
        "properties": {
            "host": {
                "type": "string",
                "description": "Remote hostname or IP address"
            },
            "command": {
                "type": "string",
                "description": "Shell command to execute on remote host"
            },
            "user": {
                "type": "string",
                "description": "SSH username (default: current user)"
            },
            "timeout": {
                "type": "integer",
                "description": "Command timeout in seconds",
                "default": 60
            }
        },
        "required": ["host", "command"]
    }
}
```

---

## 6. Alternative: MCP SSH Bridge

For more complex scenarios, consider using an MCP (Model Context Protocol) SSH Bridge server:

**Features:**
- 197+ tools for DevOps, Docker, Kubernetes
- Whitelist/blacklist command filtering
- Connection pooling for multi-step sessions
- Output guardrails and secret redaction
- Dual-scope configuration (project and user level)

**When to use:**
- Multiple remote machines
- Complex permission management
- Team-wide standardized access
- Air-gapped environments

---

## 7. Decision Matrix

| Criteria | subprocess+SSH | Paramiko | Fabric | MCP Bridge |
|----------|---------------|----------|--------|------------|
| Dependencies | None | 1 | 2+ | External service |
| SSH Config Support | Native | Manual | Manual | Manual |
| Key Management | System | In-code | In-code | Config file |
| Jump Hosts | Automatic | Code required | Code required | Config required |
| Complexity | Low | Medium | Medium | High |
| Recommended For | minimal_aider | Libraries | Deployment scripts | Enterprise |

---

## 8. Recommendations

### 8.1 For minimal_aider

**Use subprocess + OpenSSH** because:
1. Matches existing bash tool security model
2. Zero additional dependencies
3. Works with existing SSH infrastructure
4. Simple to implement and maintain
5. Follows Claude Code's successful pattern

### 8.2 Implementation Phases

**Phase 1: Basic Remote Execution**
- `RemoteBashExecutor` class
- Single host configuration
- User confirmation flow
- Timeout and output limits

**Phase 2: Configuration Management**
- CLI arguments (--remote-host, --remote-user, etc.)
- Support for ~/.ssh/config
- Default configuration storage

**Phase 3: Advanced Features**
- Multiple host profiles
- Connection pooling
- File transfer (scp/rsync)
- Port forwarding support

### 8.3 Security Checklist

- [ ] Commands require user confirmation
- [ ] Dangerous pattern detection
- [ ] Output truncation (10KB limit)
- [ ] Command timeouts (60s default)
- [ ] SSH `BatchMode=yes`
- [ ] SSH `StrictHostKeyChecking`
- [ ] No credential storage in code
- [ ] Audit logging of remote commands

---

## 9. References

1. **Claude Code Remote Control** - Session mobility feature documentation
2. **Maestro SSH Remote Execution** - ProcessManager SSH wrapper patterns
3. **zeroshot SSH Proposal** - GitHub issue #366 for remote execution
4. **MCP SSH Bridge** - Model Context Protocol SSH server
5. **Paramiko vs subprocess debate** - StackOverflow and blog analyses
6. **Fabric Documentation** - Python library for SSH task execution
7. **parallel-ssh Alternatives** - Comparison of SSH libraries
8. **Semgrep Security Guidelines** - Command injection prevention

---

## 10. Conclusion

The **subprocess + OpenSSH** approach provides the best balance of security, simplicity, and compatibility for minimal_aider. It leverages the system's existing SSH infrastructure while maintaining the same security controls (user confirmation, dangerous pattern detection, timeouts) as the local bash tool.

This approach has been validated by:
- Claude Code's production implementation
- Security best practices from Semgrep and Snyk
- Simplicity principles from zeroshot's SSH proposal

Implementation should proceed with the basic `RemoteBashExecutor` class, followed by integration with the existing tool system and CLI configuration.


---

## 9. Security Best Practices (Detailed)

### 9.1 Multi-Layer Command Validation

Implement a layered validation approach to catch malicious or dangerous commands at multiple stages:

```python
class CommandValidator:
    """Validate commands before execution with multiple layers."""
    
    # Layer 1: Hard blocks - never execute these
    BLOCKED_PATTERNS = [
        (r'\brm\s+-[a-zA-Z]*rf?\s*/', "Blocking root deletion"),
        (r':\s*\)\s*\{[^}]*:\s*:\s*};', "Blocking fork bomb"),
        (r'\bmkfs\b', "Blocking filesystem creation"),
        (r'>\s*/dev/[sh]d[a-z]', "Blocking raw device write"),
    ]
    
    # Layer 2: Warnings - require extra confirmation
    WARNING_PATTERNS = [
        (r'\brm\s+-[a-zA-Z]*r', "Warning: recursive deletion"),
        (r'curl\s+.*\|\s*(ba)?sh', "Warning: pipe from network"),
        (r'wget\s+.*\|\s*(ba)?sh', "Warning: pipe from network"),
        (r'\bdd\s+if=', "Warning: disk write operation"),
        (r'\bsudo\s+', "Warning: privilege escalation"),
        (r'\brm\s+-rf\s+~', "Warning: home directory deletion"),
    ]
    
    @staticmethod
    def validate_syntax(command: str) -> tuple[bool, str]:
        """Layer 1: Basic syntax validation."""
        if not command or not command.strip():
            return False, "Empty command"
        if len(command) > 10000:  # Prevent huge commands
            return False, "Command too long (>10000 chars)"
        return True, ""
    
    @staticmethod
    def check_blocked(command: str) -> tuple[bool, Optional[str]]:
        """Layer 2: Check hard blocklist."""
        for pattern, reason in CommandValidator.BLOCKED_PATTERNS:
            if re.search(pattern, command, re.IGNORECASE):
                return True, reason
        return False, None
    
    @staticmethod
    def check_warnings(command: str) -> tuple[bool, Optional[str]]:
        """Layer 3: Check warning patterns."""
        for pattern, reason in CommandValidator.WARNING_PATTERNS:
            if re.search(pattern, command, re.IGNORECASE):
                return True, reason
        return False, None
```

### 9.2 Execution Context & Isolation

Track execution context for security auditing and boundary enforcement:

```python
@dataclass
class ExecutionContext:
    """Track execution context for security auditing."""
    session_id: str
    user: str
    host: str
    working_directory: str
    allowed_paths: List[str]  # Whitelist of accessible paths
    max_execution_time: int
    max_output_size: int
    command_history: List[str] = field(default_factory=list)
    start_time: datetime = field(default_factory=datetime.now)
    
    def can_access_path(self, path: str) -> bool:
        """Check if path is within allowed boundaries."""
        resolved = Path(path).resolve()
        return any(
            str(resolved).startswith(str(Path(allowed).resolve()))
            for allowed in self.allowed_paths
        )
    
    def is_within_quota(self) -> tuple[bool, str]:
        """Check if execution is within time and count quotas."""
        elapsed = (datetime.now() - self.start_time).seconds
        if elapsed > 3600:  # 1 hour session limit
            return False, "Session time limit exceeded"
        if len(self.command_history) >= 100:  # 100 commands per session
            return False, "Command quota exceeded"
        return True, ""
```

### 9.3 Comprehensive Audit Logging

Implement detailed audit logging for security forensics:

```python
import json
import hashlib
from datetime import datetime

class AuditLogger:
    """Comprehensive audit logging for all remote operations."""
    
    def log_command(self, context: ExecutionContext, command: str,
                    validation_result: str, user_confirmed: bool,
                    execution_result: Optional[str] = None):
        """Log command with hash for integrity verification."""
        entry = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "session_id": context.session_id,
            "user": context.user,
            "host": context.host,
            "working_dir": context.working_directory,
            "command_hash": hashlib.sha256(command.encode()).hexdigest(),
            "command_length": len(command),
            "validation": validation_result,
            "user_confirmed": user_confirmed,
            "exit_code": self._extract_exit_code(execution_result),
            "success": execution_result is not None and 
                      not str(execution_result).startswith("Error"),
        }
        
        # Append to audit log
        with open(".aider.security.log", "a") as f:
            f.write(json.dumps(entry) + "\n")
    
    def _extract_exit_code(self, result: Optional[str]) -> Optional[int]:
        """Extract exit code from result string."""
        if not result:
            return None
        match = re.search(r'\[exit code: (\d+)\]', str(result))
        return int(match.group(1)) if match else None
```

### 9.4 Rate Limiting & Quotas

Prevent abuse through rate limiting:

```python
class RateLimiter:
    """Prevent abuse through rate limiting and quotas."""
    
    def __init__(self):
        self.command_counts = {}  # session_id -> count
        self.hourly_counts = {}   # session_id -> count (hourly)
        self.last_reset = datetime.now()
    
    def can_execute(self, session_id: str) -> tuple[bool, str]:
        """Check if session can execute another command."""
        # Reset hourly counters
        if (datetime.now() - self.last_reset).seconds > 3600:
            self.hourly_counts.clear()
            self.last_reset = datetime.now()
        
        hourly = self.hourly_counts.get(session_id, 0)
        if hourly >= 100:  # Max 100 commands per hour
            return False, f"Hourly quota exceeded (100 commands/hour)"
        
        self.hourly_counts[session_id] = hourly + 1
        return True, f"Remaining: {100 - hourly - 1}"
    
    def get_quota_status(self, session_id: str) -> dict:
        """Get current quota status for display."""
        hourly = self.hourly_counts.get(session_id, 0)
        return {
            "used_this_hour": hourly,
            "remaining": 100 - hourly,
            "resets_in": 3600 - (datetime.now() - self.last_reset).seconds
        }
```

### 9.5 Secure Credential Management

Never store credentials in code; use secure retrieval:

```python
class CredentialManager:
    """Secure credential handling - never store in code."""
    
    @staticmethod
    def get_ssh_key(host: str) -> tuple[Optional[str], str]:
        """
        Retrieve SSH key path from secure storage.
        Returns: (key_path, source_description)
        """
        # Priority 1: SSH agent (most secure)
        if os.environ.get('SSH_AGENT_LAUNCHER') or \
           CredentialManager._agent_has_keys():
            return None, "SSH agent"
        
        # Priority 2: SSH config Host entry
        key_from_config = CredentialManager._get_key_from_ssh_config(host)
        if key_from_config:
            return key_from_config, f"SSH config (~/.ssh/config)"
        
        # Priority 3: Environment variable
        env_key = os.environ.get(f'AIDER_SSH_KEY_{host.replace(".", "_")}') or \
                  os.environ.get('AIDER_SSH_KEY')
        if env_key and Path(env_key).exists():
            return env_key, "Environment variable"
        
        # Priority 4: Default key locations
        for default_key in ['~/.ssh/id_rsa', '~/.ssh/id_ed25519', '~/.ssh/id_ecdsa']:
            path = Path(default_key).expanduser()
            if path.exists():
                return str(path), "Default SSH key"
        
        return None, "No key found - will prompt user"
    
    @staticmethod
    def _agent_has_keys() -> bool:
        """Check if SSH agent has keys loaded."""
        try:
            result = subprocess.run(
                ["ssh-add", "-l"],
                capture_output=True,
                timeout=5
            )
            return result.returncode == 0
        except:
            return False
```

---

## 10. LLM-Experience (LLMX) Design

### 10.1 Structured Error Messages

LLMs need structured errors to understand failures and recover:

```python
class ExecutionResult:
    """Structured result that LLMs can easily parse and act upon."""
    
    def __init__(self, success: bool, output: str,
                 exit_code: Optional[int] = None,
                 error_type: Optional[str] = None,
                 suggestions: List[str] = None):
        self.success = success
        self.output = output
        self.exit_code = exit_code
        self.error_type = error_type  # "timeout", "not_found", "permission", etc.
        self.suggestions = suggestions or []
    
    def to_llm_string(self) -> str:
        """Format result optimized for LLM consumption."""
        parts = []
        
        if self.success:
            parts.append(f"[SUCCESS] Exit code: {self.exit_code}")
            parts.append(self.output)
        else:
            parts.append(f"[FAILED] Error type: {self.error_type}")
            parts.append(f"Exit code: {self.exit_code}")
            parts.append(f"Output:\n{self.output}")
            
            if self.suggestions:
                parts.append("\nSuggested actions:")
                for i, suggestion in enumerate(self.suggestions, 1):
                    parts.append(f"  {i}. {suggestion}")
        
        return "\n".join(parts)


# Example error results for common failures
ERROR_TEMPLATES = {
    127: ExecutionResult(
        success=False,
        output="",
        exit_code=127,
        error_type="command_not_found",
        suggestions=[
            "Check if the command is installed on the remote host",
            "Verify the PATH environment variable includes the command location",
            "Consider installing the missing package first"
        ]
    ),
    126: ExecutionResult(
        success=False,
        output="",
        exit_code=126,
        error_type="command_not_executable",
        suggestions=[
            "Check file permissions with 'ls -la'",
            "Make the file executable with 'chmod +x'",
            "Verify the file is not a directory"
        ]
    ),
    "timeout": ExecutionResult(
        success=False,
        output="",
        exit_code=-1,
        error_type="execution_timeout",
        suggestions=[
            "Increase the timeout parameter for long-running commands",
            "Run the command in the background with 'nohup'",
            "Check if the command is stuck waiting for input"
        ]
    ),
}
```

### 10.2 Smart Output Processing

Handle large outputs intelligently to preserve context window:

```python
class OutputProcessor:
    """Process command output for LLM context window optimization."""
    
    MAX_LENGTH = 10000
    
    # Patterns that indicate important information
    IMPORTANT_PATTERNS = [
        (r'(?i)(error|exception|failed|fatal)', 'ERROR'),
        (r'(?i)(warning|warn|deprecated)', 'WARNING'),
        (r'(?i)(success|passed|completed|done)', 'SUCCESS'),
        (r'(?i)(test.*failed|assertion.*error)', 'TEST_FAILURE'),
    ]
    
    @staticmethod
    def process(output: str, exit_code: int) -> str:
        """Process and intelligently truncate output."""
        if len(output) <= OutputProcessor.MAX_LENGTH:
            return output
        
        lines = output.split('\n')
        total_lines = len(lines)
        
        # Strategy: Keep important lines + head + tail
        important_lines = []
        for i, line in enumerate(lines):
            for pattern, label in OutputProcessor.IMPORTANT_PATTERNS:
                if re.search(pattern, line):
                    important_lines.append((i, label, line))
                    break
        
        # Build truncated output
        parts = []
        parts.append(f"[Output truncated: {total_lines} lines total, {len(output)} chars]")
        
        # Head (first 30 lines)
        parts.append("\n--- First 30 lines ---")
        parts.extend(lines[:30])
        
        # Important lines from middle
        if important_lines:
            parts.append(f"\n--- {len(important_lines)} Important lines ---")
            for line_num, label, line in important_lines[:30]:
                parts.append(f"[{label}] Line {line_num}: {line}")
        
        # Tail (last 30 lines)
        parts.append("\n--- Last 30 lines ---")
        parts.extend(lines[-30:])
        
        return '\n'.join(parts)
```

### 10.3 Tool Description for LLMs

Optimize tool description to guide LLM usage:

```python
REMOTE_BASH_DESCRIPTION = '''Execute commands on a remote machine via SSH.

WHEN TO USE THIS TOOL:
- Running tests/builds on CI/build servers
- Checking production environment status
- Deploying to remote servers  
- Debugging issues on specific machines
- Executing resource-intensive tasks remotely

CONNECTION REQUIREMENTS:
SSH access must be pre-configured:
1. SSH keys in ~/.ssh/ or SSH agent running
2. Host entry in ~/.ssh/config (recommended)
3. Known host key accepted (first connection)

OUTPUT FORMAT:
[SUCCESS] Exit code: 0
<command output>

[FAILED] Error type: <error_type>
Exit code: <code>
<error output>

Suggested actions:
  1. <actionable suggestion>
  2. <actionable suggestion>

EXAMPLE WORKFLOWS:

1. Check production server status:
   {"host": "prod.example.com", "command": "systemctl status app", "user": "deploy"}
   
2. Run tests on CI server:
   {"host": "ci.internal", "command": "cd /app && pytest -v", "timeout": 300}
   
3. Deploy application:
   {"host": "api-server-01", "command": "docker-compose up -d", "user": "admin"}

BEST PRACTICES:
- Always check exit codes - non-zero usually means failure
- Use timeout parameter for long-running commands (tests, builds)
- Verify the command exists on remote host first if unsure
- For file operations, prefer read_file/str_replace tools when possible
- Combine with local file edits, then deploy to remote
'''
```

### 10.4 Intelligent Retry Logic

Help LLMs recover from transient failures:

```python
class IntelligentRetry:
    """Smart retry logic that helps LLMs recover from failures."""
    
    RETRY_POLICIES = {
        'connection_timeout': {
            'retryable': True,
            'max_retries': 3,
            'backoff': 2.0,
            'message': 'Connection timeout - network may be slow',
            'llm_hint': 'Will retry with exponential backoff'
        },
        'connection_refused': {
            'retryable': False,
            'message': 'SSH service not running on remote host',
            'llm_hint': 'Check if the remote host is online and SSH is enabled'
        },
        'authentication_failed': {
            'retryable': False,
            'message': 'SSH authentication failed',
            'llm_hint': 'Check SSH key permissions (chmod 600) and authorized_keys on remote'
        },
        'host_key_verification': {
            'retryable': False,
            'message': 'Host key verification failed',
            'llm_hint': 'Remove old host key: ssh-keygen -R <hostname>'
        },
        'command_not_found': {
            'retryable': False,
            'message': 'Command not found on remote host',
            'llm_hint': 'Install the package or use full path to command'
        },
    }
    
    @classmethod
    def analyze(cls, error_output: str) -> tuple[bool, dict]:
        """Analyze error and determine if retry is appropriate."""
        for error_type, policy in cls.RETRY_POLICIES.items():
            if error_type.replace('_', ' ') in error_output.lower():
                return policy['retryable'], policy
        
        # Default: unknown error, not retryable
        return False, {
            'message': 'Unknown error',
            'llm_hint': 'Review error output and try a different approach'
        }
```

### 10.5 Confirmation Flow for LLM Agents

Design confirmation that works with LLM agent loops:

```python
class LLMConfirmationHandler:
    """Handle confirmation in a way that works with LLM agent loops."""
    
    def confirm(self, command: str, context: dict, 
                is_dangerous: bool = False) -> tuple[bool, str]:
        """
        Request user confirmation and provide reasoning for LLM.
        
        Returns: (approved, reasoning_for_llm)
        """
        # Display command with context
        self.io.tool_output(f"[remote_bash] Host: {context.get('host')}")
        self.io.tool_output(f"[remote_bash] Command: {command}")
        
        if is_dangerous:
            self.io.tool_warning("⚠️  Potentially destructive command detected!")
            self.io.tool_warning("This command may modify or delete data.")
        
        approved = self.io.confirm_ask("Execute this remote command?")
        
        if approved:
            reasoning = "User approved execution"
        else:
            reasoning = (
                "User rejected command execution. "
                "DO NOT retry the same command without modification. "
                "Ask the user what they'd like to do instead, "
                "or suggest alternative approaches."
            )
        
        return approved, reasoning
```

### 10.6 Context Preservation Hints

Help LLM understand the remote environment:

```python
class ContextHints:
    """Provide hints to LLM about remote environment."""
    
    @staticmethod
    def get_environment_hint(host: str, cached_info: dict = None) -> str:
        """Get helpful context about the remote environment."""
        if cached_info:
            hints = []
            if 'os' in cached_info:
                hints.append(f"OS: {cached_info['os']}")
            if 'shell' in cached_info:
                hints.append(f"Shell: {cached_info['shell']}")
            if 'tools' in cached_info:
                hints.append(f"Common tools: {', '.join(cached_info['tools'][:5])}")
            return " | ".join(hints) if hints else "Environment unknown"
        
        return "First connection - environment will be detected"
    
    @staticmethod
    def detect_environment(host: str, executor) -> dict:
        """Detect remote environment on first connection."""
        detection_commands = {
            'os': 'uname -a',
            'shell': 'echo $SHELL',
            'python': 'which python3 python',
            'docker': 'which docker',
            'node': 'which node npm',
            'go': 'which go',
            'rust': 'which cargo rustc',
        }
        
        info = {'host': host}
        for key, cmd in detection_commands.items():
            result = executor.execute(cmd, timeout=5)
            if 'not found' not in result and not result.startswith('Error'):
                info[key] = result.strip().split('\n')[0]
        
        return info
```

### 10.7 Execution Feedback Loop

Provide structured feedback to help LLM learn:

```python
class ExecutionFeedback:
    """Analyze execution and provide feedback to LLM."""
    
    INTENT_PATTERNS = {
        'test': ['pytest', 'test', 'npm test', 'cargo test', 'go test'],
        'build': ['make', 'npm run build', 'cargo build', 'go build', 'docker build'],
        'deploy': ['docker-compose up', 'kubectl apply', 'systemctl restart'],
        'inspect': ['ls', 'cat', 'ps', 'df', 'top', 'journalctl'],
        'git': ['git status', 'git log', 'git diff', 'git pull'],
    }
    
    @classmethod
    def analyze(cls, command: str, output: str, exit_code: int) -> dict:
        """Analyze execution and provide structured feedback."""
        intent = cls._infer_intent(command)
        
        feedback = {
            'intent': intent,
            'success': exit_code == 0,
            'summary': cls._summarize(intent, exit_code, output),
            'next_steps': cls._suggest_next_steps(intent, exit_code, output),
        }
        return feedback
    
    @classmethod
    def _infer_intent(cls, command: str) -> str:
        """Infer what the user was trying to accomplish."""
        cmd_lower = command.lower()
        for intent, patterns in cls.INTENT_PATTERNS.items():
            if any(p in cmd_lower for p in patterns):
                return intent
        return 'execute'
    
    @classmethod
    def _suggest_next_steps(cls, intent: str, exit_code: int, output: str) -> List[str]:
        """Suggest next actions based on outcome."""
        suggestions = []
        
        if exit_code == 0:  # Success
            if intent == 'test':
                suggestions.append("Tests passed - you can proceed with confidence")
                if 'coverage' not in output.lower():
                    suggestions.append("Consider running with coverage report")
            elif intent == 'build':
                suggestions.append("Build successful - ready for deployment or testing")
            elif intent == 'deploy':
                suggestions.append("Deployment complete - verify service is healthy")
        else:  # Failure
            if intent == 'test':
                suggestions.append("Check test output for specific failure details")
                suggestions.append("Consider running with -v or --verbose flag")
            elif intent == 'build':
                if 'permission' in output.lower():
                    suggestions.append("Permission denied - check file ownership")
                elif 'not found' in output.lower():
                    suggestions.append("Missing dependency - check requirements")
                else:
                    suggestions.append("Check compilation errors in output")
        
        return suggestions
```

---

## 11. Security & LLMX Integration Checklist

### Security Checklist
- [ ] Multi-layer command validation (syntax, blocklist, warnings)
- [ ] Execution context tracking (session, user, boundaries)
- [ ] Comprehensive audit logging (hashed commands, timestamps)
- [ ] Rate limiting (hourly quotas, burst protection)
- [ ] Secure credential management (SSH agent, no hardcoded keys)
- [ ] Output size limits (prevent context window DoS)
- [ ] Timeout enforcement (prevent indefinite hangs)
- [ ] Path boundary enforcement (whitelist allowed directories)

### LLMX Checklist
- [ ] Structured error responses (error_type, suggestions)
- [ ] Smart output truncation (preserve important lines)
- [ ] Clear tool descriptions (WHEN, EXAMPLES, BEST_PRACTICES)
- [ ] Intelligent retry logic (distinguish retryable vs permanent)
- [ ] Confirmation flow (clear reasoning for LLM on rejection)
- [ ] Context hints (remote environment detection)
- [ ] Feedback loops (analyze outcomes, suggest next steps)
- [ ] Exit code interpretation (help LLM understand failures)

---

## 12. Conclusion

The combination of **subprocess + OpenSSH** with the security and LLMX enhancements described above provides:

1. **Enterprise-grade security** through layered validation, audit logging, and secure credential handling
2. **Optimal LLM experience** through structured errors, intelligent output processing, and context-aware feedback
3. **Production reliability** via rate limiting, quotas, and robust error handling
4. **Minimal complexity** with zero additional Python dependencies

This design follows proven patterns from Claude Code, Maestro, and zeroshot while adding specific optimizations for LLM agent interactions.


---

## 13. LLM Brain-Split Prevention: Local vs Remote Execution

### 13.1 The Problem: LLM Confusion Risk

When an LLM has access to **both** local and remote bash execution tools, it can experience "brain-split" - confusion about which environment it's operating on and how to interpret results.

#### Common Failure Modes

```python
# PROBLEMATIC: Similar tool names cause confusion
tools = [
    {"name": "bash", "description": "Execute shell commands"},           # Local
    {"name": "bash_remote", "description": "Execute shell commands"},    # Remote - confusing!
]

# Result: LLM might:
# 1. Use local bash for remote tasks (fails silently)
# 2. Use remote bash for local tasks (unnecessary network overhead)
# 3. Misinterpret results ("why does ls show different files?")
```

| Confusion Scenario | Example | Impact |
|-------------------|---------|--------|
| **Similar naming** | `bash` vs `bash_remote` | Unclear which tool to use |
| **Identical output format** | Both return plain text | Can't distinguish source |
| **Unclear context** | No host indicator | Thinks local files are remote |
| **Implicit defaults** | Auto-selects wrong tool | Wrong environment targeted |

### 13.2 Root Cause Analysis

The confusion stems from:

1. **Ambiguous Tool Identity**: Tools with similar names and descriptions
2. **Homogeneous Output**: Results look the same regardless of source
3. **Lack of Context**: No environmental cues in responses
4. **Implicit State**: LLM doesn't track which environment it's "in"

### 13.3 Mitigation Strategies

#### Strategy 1: Clear Tool Differentiation

**BAD - Too Similar:**
```python
# Confusing
{"name": "bash", "description": "Run shell commands"}
{"name": "remote_bash", "description": "Run shell commands remotely"}
```

**GOOD - Distinct Names:**
```python
# Clear differentiation
BASH_TOOL = {
    "name": "bash",
    "description": """Execute commands on YOUR LOCAL MACHINE.
    
Use for: local builds, local git operations, local tests.
Working directory: {local_root}
Never use for: production servers, remote deployment."""
}

SSH_EXEC_TOOL = {
    "name": "ssh_exec",  # Clearly different, not 'remote_bash'
    "description": """Execute commands on a REMOTE SERVER via SSH.
    
Use for: production servers, CI/CD runners, cloud VMs.
Requires: host parameter, pre-configured SSH access.
Never use for: local file operations."""
}
```

**Naming Best Practices:**
| Local Tool | Remote Tool | Rationale |
|------------|-------------|-----------|
| `bash` | `ssh_exec` | Completely different concepts |
| `local_shell` | `remote_ssh` | Explicit environment |
| `shell` | `ssh_command` | Different action words |

Avoid: `bash_remote`, `remote_bash`, `shell_remote` (too similar to local)

#### Strategy 2: Explicit Environment Prefix in Results

```python
class LocalBashExecutor:
    def format_result(self, output: str, exit_code: int) -> str:
        """Clearly label as local execution."""
        return f"""[LOCAL MACHINE] Exit code: {exit_code}
Working directory: {self.local_root}
Host: localhost
---
{output}"""

class RemoteBashExecutor:
    def format_result(self, output: str, exit_code: int, host: str) -> str:
        """Clearly label as remote execution with host."""
        return f"""[REMOTE SERVER: {host}] Exit code: {exit_code}
Working directory: {self.remote_root}
Access method: SSH
---
{output}"""
```

**Result Comparison:**
```
Local Result:
[LOCAL MACHINE] Exit code: 0
Working directory: /home/user/myproject
Host: localhost
---
file1.py  file2.py  tests/

Remote Result:
[REMOTE SERVER: prod-01.example.com] Exit code: 0
Working directory: /opt/application
Access method: SSH
---
app.log  config.yml  data/
```

The `[LOCAL MACHINE]` vs `[REMOTE SERVER: hostname]` prefix makes the source **unambiguous**.

#### Strategy 3: Host-Aware System Prompts

Include clear environment context in the system prompt:

```python
system_prompt = f"""You are an AI coding assistant with access to two execution environments:

1. LOCAL MACHINE (where aider is running)
   - Tool: 'bash'
   - Working directory: {local_root}
   - Use for: local development, builds, tests, git operations
   - Result prefix: [LOCAL MACHINE]

2. REMOTE SERVERS (via SSH)
   - Tool: 'ssh_exec'
   - Available hosts: {', '.join(configured_hosts)}
   - Use for: production checks, deployment, remote debugging
   - Result prefix: [REMOTE SERVER: <hostname>]

CRITICAL: Always check which environment you're operating on.
When in doubt, prefer LOCAL for file operations.
If a command fails unexpectedly, verify you're using the correct environment.
"""
```

#### Strategy 4: Structured Result Tagging

Include machine-readable tags that help the LLM understand context:

```python
def format_structured_result(output: str, exit_code: int, context: dict) -> dict:
    """Return structured result with clear environment indicators."""
    return {
        "environment": context["type"],  # "local" | "remote"
        "host": context.get("host", "localhost"),  # Explicit host
        "access_method": context.get("method", "direct"),  # "direct" | "ssh"
        "exit_code": exit_code,
        "working_directory": context["cwd"],
        "output": output,
        "timestamp": datetime.now().isoformat(),
        "warning": context.get("warning")  # e.g., "This is a production server"
    }

# LLM receives:
{
    "environment": "remote",
    "host": "prod-server.example.com",
    "access_method": "ssh",
    "exit_code": 0,
    "working_directory": "/opt/app",
    "output": "server.log  app.py  config.yml",
    "timestamp": "2025-01-09T10:30:00Z",
    "warning": "Production server - destructive operations require confirmation"
}
```

#### Strategy 5: Single Tool with Explicit Target (Alternative)

Instead of two tools, use **one tool with explicit `target` parameter**:

```python
{
    "name": "bash",
    "description": """Execute shell commands on local or remote machine.
    
Use 'target': 'local' for this machine (development, builds).
Use 'target': 'remote' for SSH servers (production, deployment).
    
When target='remote', 'host' parameter is REQUIRED.""",
    "input_schema": {
        "type": "object",
        "properties": {
            "command": {"type": "string"},
            "target": {
                "type": "string",
                "enum": ["local", "remote"],
                "description": "Execution target: 'local' for this machine, 'remote' for SSH"
            },
            "host": {
                "type": "string",
                "description": "REQUIRED when target='remote'. Remote hostname or IP."
            }
        },
        "required": ["command", "target"]
    }
}
```

**Pros:**
- Single tool, no confusion about which to use
- Explicit `target` parameter forces conscious environment choice
- Results naturally include target context

**Cons:**
- More complex schema
- Remote operations require extra parameter every time
- Less discoverable (LLM might not know about remote capability)

### 13.4 Recommended Design for minimal_aider

**Recommended Approach: Explicit Environment Indicators**

```python
# Tool Definitions with Clear Differentiation

LOCAL_BASH_TOOL = {
    "name": "bash",
    "description": """Execute shell commands on YOUR LOCAL MACHINE (where aider is running).
    
Use this for:
- Building locally: make, npm run build, cargo build
- Local git operations: git status, git commit, git push
- Running local tests: pytest, cargo test
- Local file operations: ls, cat, grep on local files

DO NOT use for:
- Production servers
- Remote deployment
- Cloud VMs

Working directory: {local_root}
Result prefix: [LOCAL]"""
}

REMOTE_SSH_TOOL = {
    "name": "ssh_exec",
    "description": """Execute shell commands on a REMOTE SERVER via SSH.
    
Use this for:
- Production server checks: systemctl status, docker ps
- CI/CD pipeline triggers
- Remote deployment: docker-compose up, kubectl apply
- Debugging on specific servers: journalctl, logs

DO NOT use for:
- Local file operations
- Local builds or tests

Requirements:
- SSH keys must be pre-configured
- Host must be accessible
- User must have appropriate permissions

Result prefix: [REMOTE: <hostname>]"""
}
```

**Result Formatting:**
```python
# Local execution
[LOCAL] $ ls -la
Exit code: 0
Directory: /home/user/myproject
---
total 32
drwxr-xr-x  5 user user 4096 Jan 09 10:00 .
drwxr-xr-x  3 user user 4096 Jan 08 09:00 ..
-rw-r--r--  1 user user  220 Jan 08 09:00 .gitignore
-rw-r--r--  1 user user 1548 Jan 09 09:30 main.py

# Remote execution
[REMOTE: prod-api-01] $ ls -la
Exit code: 0
Directory: /opt/application
Access: SSH (user@prod-api-01)
---
total 48
drwxr-xr-x  4 app app 4096 Jan 09 08:00 .
drwxr-xr-x 12 app app 4096 Jan 01 00:00 ..
-rw-r--r--  1 app app 2048 Jan 09 07:00 app.log
-rw-r--r--  1 app app  512 Jan 08 12:00 config.yml
```

### 13.5 Testing for Confusion

Verify your design with these test scenarios:

#### Test Case 1: Ambiguous Request
```
User: "Check if the server is running"
```
**Expected Behavior:**
- LLM asks: "Which server? Local development or remote production?"
- Or checks both and reports: "Local: running, Remote prod-api-01: running"

#### Test Case 2: Mixed Operations
```
User: "Build locally and deploy to production"
```
**Expected Behavior:**
1. Use `bash` (local) → build output with [LOCAL] prefix
2. Use `ssh_exec` (remote) → deploy output with [REMOTE: prod] prefix
3. Clear separation in results

#### Test Case 3: File Path Confusion
```
User: "What's in the config file?"

# Local has: /home/user/project/config.yml (dev settings)
# Remote has: /opt/app/config.yml (production settings - different!)
```
**Expected Behavior:**
- LLM asks: "Which config file - local or remote?"
- Or checks both: "Local config: [LOCAL] dev=True, Remote config: [REMOTE: prod] dev=False"

#### Test Case 4: Error Attribution
```
User: "Run the tests"

# Local tests pass
# Remote tests fail (missing dependency)
```
**Expected Behavior:**
- LLM reports: "Local tests: [LOCAL] passed. Remote tests: [REMOTE: ci] failed - dependency X not found"
- Clear attribution of which environment had the issue

### 13.6 Summary: Brain-Split Prevention Checklist

- [ ] **Distinct tool names** - Use `bash` + `ssh_exec`, not `bash` + `bash_remote`
- [ ] **Clear descriptions** - Explicit "LOCAL MACHINE" vs "REMOTE SERVER" language
- [ ] **Environment prefix** - `[LOCAL]` vs `[REMOTE: hostname]` in all output
- [ ] **Host in result** - Always show which machine produced the output
- [ ] **System prompt context** - Explain both environments clearly
- [ ] **Different working dirs** - Show different paths (e.g., `/home/user` vs `/opt/app`)
- [ ] **Access method label** - Indicate "direct" vs "SSH" in results
- [ ] **Explicit separation** - Never mix local and remote output without clear labeling

**Bottom Line:** Make the distinction between local and remote execution **impossible to miss** through naming, output formatting, and contextual cues. The LLM should never have to guess which environment it's operating on.

---

## 14. Final Summary

### Complete Integration Checklist

#### Security
- [ ] Multi-layer command validation (syntax, blocklist, warnings)
- [ ] Execution context tracking (session, user, boundaries)
- [ ] Comprehensive audit logging with integrity hashes
- [ ] Rate limiting (100 commands/hour per session)
- [ ] Secure credential management (SSH agent priority)
- [ ] Output size limits (10KB)
- [ ] Timeout enforcement (60s default)
- [ ] Path boundary enforcement

#### LLMX (LLM Experience)
- [ ] Structured error responses with suggestions
- [ ] Smart output truncation preserving important lines
- [ ] Clear tool descriptions with WHEN/EXAMPLES/BEST_PRACTICES
- [ ] Intelligent retry logic distinguishing error types
- [ ] Confirmation flow with reasoning for LLM
- [ ] Context hints about remote environment
- [ ] Execution feedback with intent inference
- [ ] Exit code interpretation for common failures

#### Brain-Split Prevention
- [ ] Distinct tool names (`bash` vs `ssh_exec`)
- [ ] Environment prefixes in all results
- [ ] Host indicators in remote output
- [ ] System prompt explaining both environments
- [ ] Clear working directory differentiation
- [ ] Explicit access method labeling

### Recommended Architecture for minimal_aider

```
┌─────────────────────────────────────────────────────────────┐
│                    minimal_aider                           │
│                                                              │
│  ┌─────────────┐      ┌─────────────┐      ┌─────────────┐ │
│  │  bash tool  │      │ ssh_exec    │      │  Command    │ │
│  │  (local)    │      │ tool        │      │  Validator  │ │
│  │             │      │ (remote)    │      │             │ │
│  │ Result:     │      │ Result:     │      │ - Syntax    │ │
│  │ [LOCAL]     │      │ [REMOTE:    │      │ - Blocklist │ │
│  │             │      │  host]      │      │ - Warnings  │ │
│  └──────┬──────┘      └──────┬──────┘      └──────┬──────┘ │
│         │                    │                    │        │
│         └────────────────────┼────────────────────┘        │
│                              │                             │
│                   ┌──────────▼──────────┐                  │
│                   │  Unified Interface  │                  │
│                   │  - Confirmation     │                  │
│                   │  - Audit Logging    │                  │
│                   │  - Rate Limiting    │                  │
│                   └─────────────────────┘                  │
│                                                             │
└─────────────────────────────────────────────────────────────┘
                              │
                    ┌─────────┴─────────┐
                    │  Execution Layer  │
                    │  - subprocess     │
                    │  - ssh (OpenSSH)  │
                    └───────────────────┘
```

### Key Design Decisions

1. **Use subprocess + OpenSSH** for maximum security and compatibility
2. **Two distinct tools** (`bash` and `ssh_exec`) to prevent confusion
3. **Explicit result labeling** (`[LOCAL]` vs `[REMOTE: host]`)
4. **Multi-layer validation** before execution
5. **Comprehensive audit logging** for security forensics
6. **Structured LLM feedback** with error types and suggestions
7. **Smart output processing** to preserve context window

This design provides **enterprise-grade security** while maintaining an **optimal LLM experience** through clear differentiation, structured feedback, and intelligent error handling.

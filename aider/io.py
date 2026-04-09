import datetime
import json
import os
import sys
from pathlib import Path
from typing import Any, Optional

from rich.console import Console
from rich.text import Text
from rich.markdown import Markdown

from aider.exceptions import FileOperationError, FileReadError, raise_from_os_error
from aider.prompts import Prompts
from aider.ui.console import console, stderr_console  # Rich console with neutral theme


class DebugLogger:
    """Debug logger for interaction messages.
    
    Activated by setting AIDER_DEBUG_LOG environment variable to a file path.
    Writes NDJSON (newline-delimited JSON) for incremental logging.
    """
    
    def __init__(self, log_path: Optional[str] = None):
        self.log_path = log_path or os.environ.get("AIDER_DEBUG_LOG")
        self._file = None
        self._enabled = self.log_path is not None
    
    def log(self, direction: str, type_: str, data: Any):
        """Log an entry.
        
        Args:
            direction: "to_llm", "from_llm", "user", "tool"
            type_: "messages", "response", "tool_call", "tool_result", "user_input"
            data: The data to log (must be JSON serializable)
        """
        if not self._enabled:
            return
        
        entry = {
            "timestamp": datetime.datetime.now().isoformat(),
            "direction": direction,
            "type": type_,
            "data": data
        }
        
        try:
            if self._file is None:
                Path(self.log_path).parent.mkdir(parents=True, exist_ok=True)
                self._file = open(self.log_path, "a", encoding="utf-8")
            
            self._file.write(json.dumps(entry, ensure_ascii=False) + "\n")
            self._file.flush()
        except Exception:
            # Fail silently - debug logging should never break the app
            pass
    
    def close(self):
        """Close the log file."""
        if self._file:
            self._file.close()
            self._file = None

# ANSI color codes
class Colors:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    # Foreground colors
    BLACK = "\033[30m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"
    WHITE = "\033[37m"
    # Bright colors
    BRIGHT_BLACK = "\033[90m"   # Gray
    BRIGHT_RED = "\033[91m"
    BRIGHT_GREEN = "\033[92m"
    BRIGHT_YELLOW = "\033[93m"
    BRIGHT_BLUE = "\033[94m"
    BRIGHT_MAGENTA = "\033[95m"
    BRIGHT_CYAN = "\033[96m"
    BRIGHT_WHITE = "\033[97m"


class InputOutput:
    """Input/Output handler with colored output support."""
    
    def __init__(self, pretty=True, yes_always=False, input_history_file=None,
                 chat_history_file=None, input=None, output=None, **kwargs):
        self.pretty = pretty
        self.yes_always = yes_always
        self.input = input
        self.output = output
        self.encoding = kwargs.get("encoding", "utf-8")
        self.chat_history_file = chat_history_file
        self.multiline_mode = False
        self.placeholder = None
        self._use_color = pretty and os.environ.get("NO_COLOR") is None
        self.prompts = Prompts.get()
        self.debug_logger = DebugLogger()

    def _colorize(self, text, color):
        """Apply color if pretty mode is enabled."""
        if self._use_color:
            return f"{color}{text}{Colors.RESET}"
        return text

    def _prefix(self, label, color):
        """Create a colored prefix label."""
        return self._colorize(f"[{label}]", color)

    # === Standard Output Methods ===
    
    def tool_output(self, msg="", bold=False, log_only=False, strip=True):
        """General tool output (neutral)."""
        if not log_only:
            if bold:
                console.print(Text(msg, style="bold"))
            else:
                console.print(msg)

    def tool_error(self, msg, strip=True):
        """Error output (red)."""
        # Use plain print for pytest compatibility
        print(msg, file=sys.stderr)

    def tool_warning(self, msg):
        """Warning output (yellow)."""
        # Use plain print for pytest compatibility
        print(msg, file=sys.stderr)

    # === Normalized System Messages ===
    
    def action(self, msg):
        """Action in progress (bright cyan)."""
        console.print(Text(msg, style="cyan"))

    def success(self, msg):
        """Success confirmation (green)."""
        console.print(Text(msg, style="green"))

    def info(self, msg):
        """Informational message (cyan)."""
        console.print(Text(msg, style="cyan"))

    # === File Operation Messages ===
    
    def file_reading(self, filepath):
        """File being read."""
        rel_path = filepath if isinstance(filepath, str) else str(filepath)
        console.print(f"[cyan][read][/cyan] {rel_path}")

    def file_added(self, filepath):
        """File added to context."""
        rel_path = filepath if isinstance(filepath, str) else str(filepath)
        console.print(f"[green][added][/green] {rel_path}")

    def file_dropped(self, filepath):
        """File dropped from context."""
        rel_path = filepath if isinstance(filepath, str) else str(filepath)
        console.print(f"[yellow][dropped][/yellow] {rel_path}")

    def file_created(self, filepath):
        """File created."""
        rel_path = filepath if isinstance(filepath, str) else str(filepath)
        console.print(f"[green][created][/green] {rel_path}")

    def file_edited(self, filepath):
        """File edited."""
        rel_path = filepath if isinstance(filepath, str) else str(filepath)
        console.print(f"[green][edited][/green] {rel_path}")

    def file_deleted(self, filepath):
        """File deleted."""
        rel_path = filepath if isinstance(filepath, str) else str(filepath)
        console.print(f"[red][deleted][/red] {rel_path}")

    # === Context Messages ===
    
    def files_allowed(self, count):
        """Files added to allowed list (from CLI)."""
        msg = self.prompts.ui.files_available.format(count=count)
        console.print(f"[cyan][system][/cyan] {msg}")

    def files_in_context(self, count):
        """Show number of files in context."""
        msg = self.prompts.ui.files_in_context.format(count=count)
        console.print(f"[cyan][context][/cyan] {msg}")

    # === LLM Status Messages ===
    
    def llm_request(self, sent_tokens):
        """Print 'sent X tokens' status immediately when sending."""
        msg = self.prompts.ui.llm_sent_tokens.format(tokens=sent_tokens)
        console.print(f"[magenta][llm][/magenta] {msg}")

    def llm_waiting(self):
        """Print 'waiting for reply' status after sending."""
        msg = self.prompts.ui.llm_waiting
        console.print(f"[magenta][llm][/magenta] {msg}")

    def llm_response(self, received_tokens):
        """Print 'received X tokens' status."""
        msg = self.prompts.ui.llm_received_tokens.format(tokens=received_tokens)
        console.print(f"[magenta][llm][/magenta] {msg}")

    def llm_empty_response(self):
        """Print warning when LLM returns empty response."""
        msg = self.prompts.ui.llm_empty_response
        print(msg, file=sys.stderr)

    def llm_stream_incomplete(self):
        """Print warning when stream ends without finish_reason."""
        msg = self.prompts.ui.llm_stream_incomplete
        print(msg, file=sys.stderr)

    def llm_thinking(self):
        """Print status when model starts thinking/reasoning."""
        msg = self.prompts.ui.llm_thinking
        # Use Text to avoid markup interpretation
        text = Text()
        text.append("[thinking]", style="yellow")
        text.append(f" {msg}")
        console.print(text)

    def llm_thinking_complete(self):
        """Print status when model finishes thinking."""
        msg = self.prompts.ui.llm_thinking_complete
        # Use Text to avoid markup interpretation
        text = Text()
        text.append("[thinking]", style="yellow")
        text.append(f" {msg}")
        console.print(text)

    # === API/Retry Failure Messages ===
    
    def api_error(self, error, will_retry=False, delay=0):
        """Print API error with retry status."""
        if will_retry:
            msg = self.prompts.ui.api_error_retry.format(error=error, delay=delay)
            style = "yellow"
        else:
            msg = self.prompts.ui.api_error_final.format(error=error)
            style = "red"
        console.print(f"[{style}][api][/{style}] {msg}")

    def retry_exhausted(self, error):
        """Print when retries are exhausted."""
        msg = self.prompts.ui.retry_exhausted.format(error=error)
        console.print(f"[red][retry][/red] {msg}")

    def token_limit_hit(self, limit_type, tokens=0):
        """Print token limit hit (input/output)."""
        if limit_type == "context_window":
            msg = self.prompts.ui.token_limit_context.format(tokens=tokens)
        elif limit_type == "output_limit":
            msg = self.prompts.ui.token_limit_output
        else:
            msg = f"token limit hit: {limit_type}"
        console.print(f"[red][api][/red] {msg}")

    # === Tool Failure Messages ===
    
    def tool_execution_failed(self, tool_name, error):
        """Print tool execution failure."""
        msg = self.prompts.ui.tool_execution_failed.format(tool_name=tool_name, error=error)
        console.print(f"[red][tool][/red] {msg}")

    def stream_error(self, error):
        """Print stream processing error."""
        msg = self.prompts.ui.stream_error.format(error=error)
        console.print(f"[red][api][/red] {msg}")

    # === Bash Tool Messages ===
    
    def bash_confirm(self, command, is_dangerous=False):
        """Print bash command confirmation request."""
        if is_dangerous:
            # Warning already printed by bash_dangerous_warning
            pass
        console.print(f"[black][bash][/black] {command}")

    def bash_dangerous_warning(self, reason):
        """Print warning for dangerous commands."""
        msg = self.prompts.ui.bash_dangerous_warning.format(reason=reason)
        console.print(f"[yellow][bash][/yellow] {msg}")

    def bash_running(self, command):
        """Print bash command execution status."""
        msg = self.prompts.ui.bash_running.format(command=command)
        console.print(f"[black][bash][/black] {msg}")

    def bash_timeout(self, timeout):
        """Print timeout message."""
        msg = self.prompts.ui.bash_timeout.format(timeout=timeout)
        console.print(f"[yellow][bash][/yellow] {msg}")

    # === Debug Logging ===
    
    def log_debug(self, direction: str, type_: str, data: Any):
        """Log debug entry if debug logging is enabled.
        
        Args:
            direction: "to_llm", "from_llm", "user", "tool"
            type_: "messages", "response", "tool_call", "tool_result", "user_input"
            data: The data to log (must be JSON serializable)
        """
        self.debug_logger.log(direction, type_, data)

    # === Input Methods ===
    
    def user_input(self, msg, log_only=True):
        pass

    def get_input(self, root, rel_fnames, addable_rel_fnames, commands, abs_read_only_fnames=None):
        if self.placeholder:
            msg = self.placeholder
            self.placeholder = None
            return msg
        try:
            return input("> ")
        except EOFError:
            raise KeyboardInterrupt

    def confirm_ask(self, msg, subject=None, **kwargs):
        return True

    def read_text(self, path):
        """Read text from a file.
        
        Args:
            path: Path to the file to read
            
        Returns:
            File content as string
            
        Raises:
            FileNotFoundError: If file doesn't exist
            FileAccessError: If permission denied
            FileReadError: If file cannot be read (encoding issues, etc.)
        """
        try:
            with open(path, "r", encoding=self.encoding) as f:
                return f.read()
        except OSError as e:
            raise_from_os_error(path, e)
        except UnicodeDecodeError as e:
            raise FileReadError(
                f"Failed to decode file: {path}", 
                details=f"Encoding error: {e}",
                cause=e
            )

    def write_text(self, path, content):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding=self.encoding) as f:
            f.write(content)

    def add_to_input_history(self, msg):
        pass

    def rule(self):
        console.print("─" * 60)

    def log_llm_history(self, *args):
        pass

    def ai_output(self, msg):
        """Output from AI - render as markdown."""
        if self.pretty and msg:
            console.print(Markdown(msg))
        else:
            console.print(msg)

    def assistant_output(self, msg, pretty=None):
        """Assistant output - render as markdown."""
        if pretty is None:
            pretty = self.pretty
        
        if pretty and msg:
            console.print(Markdown(msg))
        else:
            console.print(msg)

    def llm_started(self):
        pass

    def get_assistant_mdstream(self):
        return None

    def read_image(self, path):
        return None


class ConfirmGroup:
    def __init__(self, items=None):
        pass

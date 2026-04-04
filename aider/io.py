import os
import sys
from pathlib import Path

from aider.exceptions import FileOperationError, FileReadError, raise_from_os_error
from aider.prompts import Prompts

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
            print(msg)

    def tool_error(self, msg, strip=True):
        """Error output (red)."""
        print(self._colorize(msg, Colors.RED), file=sys.stderr)

    def tool_warning(self, msg):
        """Warning output (yellow)."""
        print(self._colorize(msg, Colors.YELLOW), file=sys.stderr)

    # === Normalized System Messages ===
    
    def action(self, msg):
        """Action in progress (dim/gray)."""
        print(self._colorize(msg, Colors.BRIGHT_BLACK))

    def success(self, msg):
        """Success confirmation (green)."""
        print(self._colorize(msg, Colors.GREEN))

    def info(self, msg):
        """Informational message (cyan)."""
        print(self._colorize(msg, Colors.CYAN))

    # === File Operation Messages ===
    
    def file_reading(self, filepath):
        """File being read."""
        rel_path = filepath if isinstance(filepath, str) else str(filepath)
        print(f"{self._prefix(self.prompts.ui.prefix_read, Colors.BRIGHT_BLACK)} {rel_path}")

    def file_added(self, filepath):
        """File added to context."""
        rel_path = filepath if isinstance(filepath, str) else str(filepath)
        print(f"{self._prefix(self.prompts.ui.prefix_added, Colors.GREEN)} {rel_path}")

    def file_dropped(self, filepath):
        """File dropped from context."""
        rel_path = filepath if isinstance(filepath, str) else str(filepath)
        print(f"{self._prefix(self.prompts.ui.prefix_dropped, Colors.YELLOW)} {rel_path}")

    def file_created(self, filepath):
        """File created."""
        rel_path = filepath if isinstance(filepath, str) else str(filepath)
        print(f"{self._prefix(self.prompts.ui.prefix_created, Colors.GREEN)} {rel_path}")

    def file_edited(self, filepath):
        """File edited."""
        rel_path = filepath if isinstance(filepath, str) else str(filepath)
        print(f"{self._prefix(self.prompts.ui.prefix_edited, Colors.GREEN)} {rel_path}")

    def file_deleted(self, filepath):
        """File deleted."""
        rel_path = filepath if isinstance(filepath, str) else str(filepath)
        print(f"{self._prefix(self.prompts.ui.prefix_deleted, Colors.RED)} {rel_path}")

    # === Context Messages ===
    
    def files_allowed(self, count):
        """Files added to allowed list (from CLI)."""
        msg = self.prompts.ui.files_available.format(count=count)
        print(f"{self._prefix(self.prompts.ui.prefix_system, Colors.CYAN)} {msg}")

    def files_in_context(self, count):
        """Show number of files in context."""
        msg = self.prompts.ui.files_in_context.format(count=count)
        print(f"{self._prefix(self.prompts.ui.prefix_context, Colors.CYAN)} {msg}")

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
        pass

    def log_llm_history(self, *args):
        pass

    def ai_output(self, msg):
        pass

    def assistant_output(self, msg, pretty=None):
        print(msg)

    def llm_started(self):
        pass

    def get_assistant_mdstream(self):
        return None

    def read_image(self, path):
        return None


class ConfirmGroup:
    def __init__(self, items=None):
        pass

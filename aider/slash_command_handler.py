"""
Slash command handling for interactive mode.

Extracted from Coder to isolate UI command responsibilities.
"""

from pathlib import Path

from aider.exceptions import FileAccessError, FileOperationError
from aider.prompts import Prompts


class SlashCommandHandler:
    """Handles slash commands in interactive mode."""

    def __init__(self, file_manager, io):
        self.file_manager = file_manager
        self.io = io

    def get_input(self, coder):
        """Get input from user with slash command support."""
        while True:
            # Convert absolute paths to relative for display
            rel_fnames = [self.file_manager.get_rel_fname(f) for f in sorted(self.file_manager.abs_fnames)]
            rel_read_only = [self.file_manager.get_rel_fname(f) for f in sorted(self.file_manager.abs_read_only_fnames)]

            inp = self.io.get_input(
                self.file_manager.root,
                rel_fnames,
                [],  # No addable files without git
                None,  # No commands
                rel_read_only,
            )

            # Handle slash commands
            if inp.startswith('/'):
                result = self.handle_slash_command(coder, inp)
                if result is not None:
                    return result
                # If result is None, continue the loop to get more input
            else:
                return inp

    def handle_slash_command(self, coder, cmd):
        """Handle slash commands. Returns message to send, or None to continue."""
        parts = cmd.strip().split(maxsplit=1)
        if not parts:
            return None

        command = parts[0].lower()
        arg = parts[1] if len(parts) > 1 else ""

        if command in ('/quit', '/exit', '/bye'):
            raise EOFError(Prompts.get().messages.keyboard_interrupt)

        elif command == '/add':
            if not arg:
                self.io.tool_warning(Prompts.get().errors.cmd_usage_add)
                return None
            return self._cmd_add(coder, arg)

        elif command == '/drop':
            if not arg:
                self.io.tool_warning(Prompts.get().errors.cmd_usage_drop)
                return None
            return self._cmd_drop(coder, arg)

        elif command == '/files' or command == '/ls':
            return self._cmd_files()

        elif command == '/help':
            return self._cmd_help()

        else:
            p = Prompts.get()
            self.io.tool_warning(p.errors.unknown_command.format(command=command))
            self.io.tool_output(p.errors.type_help)
            return None

    def _cmd_add(self, coder, filepath):
        """Add a file to the active context."""
        try:
            abs_path = self.file_manager.abs_root_path(filepath)
        except FileAccessError as e:
            self.io.tool_warning(str(e))
            return None

        if abs_path in self.file_manager.abs_fnames:
            self.io.info(f"'{filepath}' is already in the conversation context.")
            return None

        if abs_path not in self.file_manager.allowed_fnames:
            # Check if file exists and is readable
            p = Prompts.get()
            if not Path(abs_path).exists():
                self.io.tool_warning(p.errors.file_not_exist.format(path=filepath))
                return None
            if not Path(abs_path).is_file():
                self.io.tool_warning(p.errors.not_a_file.format(path=filepath))
                return None
            # Add to allowed files
            self.file_manager.allowed_fnames.add(abs_path)

        # Add to active context
        self.file_manager.abs_fnames.add(abs_path)

        # Read file content
        try:
            content = self.io.read_text(abs_path)
        except FileOperationError as e:
            p = Prompts.get()
            self.io.tool_warning(p.errors.cannot_read.format(path=filepath, error=str(e)))
            return None

        rel_path = self.file_manager.get_rel_fname(abs_path)
        self.io.file_added(rel_path)

        # Return a message that will add the file content to the conversation
        p = Prompts.get()
        return p.messages.cmd_add_result.format(path=rel_path, content=content)

    def _cmd_drop(self, coder, filepath):
        """Remove a file from the active context."""
        try:
            abs_path = self.file_manager.abs_root_path(filepath)
        except FileAccessError as e:
            self.io.tool_warning(str(e))
            return None

        if abs_path not in self.file_manager.abs_fnames:
            self.io.tool_warning(f"'{filepath}' is not in the conversation context.")
            return None

        self.file_manager.abs_fnames.discard(abs_path)
        rel_path = self.file_manager.get_rel_fname(abs_path)
        self.io.file_dropped(rel_path)

        p = Prompts.get()
        return p.messages.cmd_drop_result.format(path=rel_path)

    def _cmd_files(self):
        """List all allowed and active files."""
        p = Prompts.get()
        lines = [p.ui.file_status_title]
        lines.append(p.ui.file_status_separator)

        if self.file_manager.allowed_fnames:
            lines.append(p.ui.allowed_files)
            for f in sorted(self.file_manager.allowed_fnames):
                rel = self.file_manager.get_rel_fname(f)
                status = "[active]" if f in self.file_manager.abs_fnames else ""
                lines.append(f"  - {rel} {status}")
        else:
            lines.append("\nNo allowed files.")

        if self.file_manager.abs_fnames:
            lines.append(p.ui.active_in_context)
            for f in sorted(self.file_manager.abs_fnames):
                lines.append(f"  - {self.file_manager.get_rel_fname(f)}")
        else:
            lines.append(p.ui.no_active_files)

        lines.append("")
        self.io.tool_output("\n".join(lines))
        return None

    def _cmd_help(self):
        """Show help message."""
        self.io.tool_output(Prompts.get().help.text)
        return None

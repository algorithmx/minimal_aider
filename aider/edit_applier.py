"""
Edit application and post-edit processing.

Handles linting after file edits and provides access to backup manager.
"""


class EditApplier:
    """Applies edits and handles post-edit processing like linting."""

    def __init__(self, backup_manager, io, linter):
        self.backup_manager = backup_manager
        self.io = io
        self.linter = linter

    def _lint_edited_files(self, edited_files):
        """
        Lint files that were edited.

        Args:
            edited_files: Set of absolute file paths that were edited
        """
        if not edited_files or not self.linter:
            return

        for fname in edited_files:
            is_valid, errors = self.linter.lint(fname)
            if not is_valid and errors:
                formatted = self.linter.format_lint_errors(errors)
                self.io.tool_warning(f"Lint errors in {fname}:\n{formatted}")

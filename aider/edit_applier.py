"""
SEARCH/REPLACE block parsing, applying, failure reporting, and linting.

Extracted from Coder to isolate edit application responsibilities.
"""

from pathlib import Path

from aider.backup import BackupManager
from aider.exceptions import FileOperationError
from aider.linter import Linter
from aider.prompts import Prompts


class EditApplier:
    """Applies SEARCH/REPLACE edits and manages backup/lint lifecycle."""

    def __init__(self, file_manager, io, dry_run=False, backup_manager=None, linter=None):
        self.file_manager = file_manager
        self.io = io
        self.dry_run = dry_run
        self.backup_manager = backup_manager or BackupManager()
        self.linter = linter or Linter(io)
        self.last_edited_files = set()
        self.prompts = Prompts.get()

    def apply_updates(self, content, fence):
        """
        Apply file updates from LLM response using SEARCH/REPLACE blocks.

        Args:
            content: The LLM response text containing SEARCH/REPLACE blocks.
            fence: Tuple of (opening_fence, closing_fence).

        Returns:
            Set of edited file paths (absolute).
        """
        from aider.editblock import (
            find_original_update_blocks,
            do_replace,
        )

        edited = set()

        if not content:
            return edited

        # Get list of valid filenames for fuzzy matching
        valid_fnames = self.file_manager.get_inchat_relative_files()

        # Parse edits from response
        try:
            edits = list(find_original_update_blocks(content, fence, valid_fnames))
        except ValueError as e:
            self.io.tool_error(self.prompts.errors.failed_to_parse_edits.format(error=e))
            return edited

        if not edits:
            return edited

        # Collect all files that will be modified
        files_to_backup = set()
        for edit in edits:
            path, _, _ = edit
            abs_path = self.file_manager.abs_root_path(path)
            # Only edit files in the chat
            if abs_path in self.file_manager.abs_fnames or abs_path in self.file_manager.abs_read_only_fnames:
                files_to_backup.add(abs_path)

        # Backup files before editing
        self.backup_manager.backup_files(files_to_backup)

        # Apply edits
        failed = []
        passed = []

        for edit in edits:
            path, original, updated = edit
            abs_path = self.file_manager.abs_root_path(path)

            # Check if this is a new file creation (empty SEARCH section)
            is_new_file = not Path(abs_path).exists() and not original.strip()

            # Check if file is in the chat (or is a new file creation)
            if not is_new_file and abs_path not in self.file_manager.abs_fnames and abs_path not in self.file_manager.abs_read_only_fnames:
                self.io.tool_warning(self.prompts.errors.skipping_edit_not_in_chat.format(path=path))
                failed.append(edit)
                continue

            # Backup file (for new files, backup records that it didn't exist)
            self.backup_manager.backup_file(abs_path)

            # Read current content
            try:
                file_content = self.io.read_text(abs_path)
            except FileOperationError:
                file_content = ""

            # Apply the edit
            new_content = do_replace(abs_path, file_content, original, updated, fence)

            if new_content is not None:
                if not self.dry_run:
                    self.io.write_text(abs_path, new_content)
                edited.add(abs_path)
                passed.append(edit)

                if is_new_file:
                    self.io.file_created(path)
                    # Add new file to chat
                    self.file_manager.abs_fnames.add(abs_path)
                else:
                    self.io.file_edited(path)
            else:
                failed.append(edit)

        # Report failures
        if failed:
            self._report_failed_edits(failed, passed, fence)

        # Lint edited files
        if edited and not self.dry_run:
            self._lint_edited_files(edited)

        # Track files edited in this operation for potential undo
        self.last_edited_files = edited

        return edited

    def _report_failed_edits(self, failed, passed, fence):
        """Report failed edits with helpful suggestions."""
        from aider.editblock import find_similar_lines

        blocks = "block" if len(failed) == 1 else "blocks"
        res = self.prompts.ui.search_replace_failed_title.format(count=len(failed), blocks=blocks)
        res += "\n"

        for edit in failed:
            path, original, updated = edit
            abs_path = self.file_manager.abs_root_path(path)

            res += self.prompts.ui.search_replace_no_exact_match.format(path=path)
            res += "\n"
            res += f"{fence[0]}\n<<<<<<< SEARCH\n{original}=======\n{updated}>>>>>>> REPLACE\n{fence[1]}\n"

            # Try to find similar lines
            try:
                content = self.io.read_text(abs_path)
                similar = find_similar_lines(original, content)
                if similar:
                    res += "\n"
                    res += self.prompts.ui.did_you_mean_lines.format(path=path)
                    res += "\n\n"
                    res += f"{fence[0]}\n{similar}\n{fence[1]}\n\n"
                
                if updated.strip() and updated.strip() in content:
                    res += self.prompts.ui.replace_already_present
                    res += "\n"
                    res += self.prompts.ui.replace_lines_already_in.format(path=path)
                    res += "\n\n"
            except FileOperationError:
                # Skip similarity checking if we can't read the file
                pass

        res += self.prompts.ui.search_must_match
        res += "\n"

        if passed:
            pblocks = "block" if len(passed) == 1 else "blocks"
            res += "\n"
            res += self.prompts.ui.other_blocks_applied.format(count=len(passed), blocks=pblocks)
            res += "\n"
            res += self.prompts.ui.dont_resend
            res += "\n"

        self.io.tool_error(res)

    def _lint_edited_files(self, edited):
        """Lint edited files and report errors."""
        for filepath in edited:
            is_valid, errors = self.linter.lint(filepath)
            if not is_valid:
                rel_path = self.file_manager.get_rel_fname(filepath)
                self.io.tool_warning(self.prompts.ui.lint_errors_title.format(path=rel_path))
                for error in errors:
                    self.io.tool_warning(
                        self.prompts.ui.lint_error_line.format(line=error.line, message=error.message)
                    )

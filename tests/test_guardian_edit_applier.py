"""
Refactor guardian tests for Coder edit-applying methods.

Tests Coder.apply_updates(), Coder._report_failed_edits(), and
Coder._lint_edited_files() directly.  These methods will later be
extracted to a dedicated EditApplier class; the tests guard against
regressions during that refactor.
"""

import os
from pathlib import Path
from unittest.mock import patch

import pytest


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _make_coder(tmp_path, fnames=None, read_only_fnames=None, dry_run=False):
    from aider.coder import Coder
    from aider.io import InputOutput

    mock_model = type("MockModel", (), {
        "name": "test-model",
        "streaming": False,
        "info": {"max_input_tokens": 100000},
        "use_system_prompt": True,
        "system_prompt_prefix": None,
        "token_count": lambda self, x: 100,
        "cache_control": False,
        "edit_format": "whole",
    })()
    io = InputOutput()
    coder = Coder(main_model=mock_model, io=io, fnames=fnames or [])
    coder.root = str(tmp_path)
    if read_only_fnames:
        for f in read_only_fnames:
            abs_f = str(tmp_path / f)
            coder.abs_read_only_fnames.add(abs_f)
    coder.dry_run = dry_run
    return coder


# ---------------------------------------------------------------------------
# 1. New file via empty SEARCH block
# ---------------------------------------------------------------------------

class TestApplyUpdatesNewFile:
    """test_apply_updates_new_file"""

    def test_apply_updates_new_file(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.partial_response_content = (
            "new_file.py\n"
            "```\n"
            "<<<<<<< SEARCH\n"
            "=======\n"
            "def hello():\n"
            "    pass\n"
            ">>>>>>> REPLACE\n"
            "```\n"
        )
        coder.fence = ("```", "```")

        edited = coder.apply_updates()

        abs_path = coder.abs_root_path("new_file.py")
        assert abs_path in edited
        assert Path(abs_path).exists()
        assert "def hello():" in Path(abs_path).read_text()
        # New file should be added to chat
        assert abs_path in coder.abs_fnames


# ---------------------------------------------------------------------------
# 2. Edit to file in abs_fnames
# ---------------------------------------------------------------------------

class TestApplyUpdatesExistingFileInChat:
    """test_apply_updates_existing_file_in_chat"""

    def test_apply_updates_existing_file_in_chat(self, tmp_path):
        f = tmp_path / "hello.py"
        f.write_text("def hello():\n    pass\n")

        coder = _make_coder(tmp_path)
        abs_path = str(f)
        coder.abs_fnames.add(abs_path)
        coder.partial_response_content = (
            "hello.py\n"
            "```\n"
            "<<<<<<< SEARCH\n"
            "def hello():\n"
            "    pass\n"
            "=======\n"
            "def hello():\n"
            "    return 42\n"
            ">>>>>>> REPLACE\n"
            "```\n"
        )
        coder.fence = ("```", "```")

        edited = coder.apply_updates()

        assert abs_path in edited
        assert "return 42" in Path(abs_path).read_text()


# ---------------------------------------------------------------------------
# 3. Edit to file NOT in abs_fnames -> skipped
# ---------------------------------------------------------------------------

class TestApplyUpdatesExistingFileNotInChat:
    """test_apply_updates_existing_file_not_in_chat"""

    def test_apply_updates_existing_file_not_in_chat(self, tmp_path):
        f = tmp_path / "hello.py"
        f.write_text("def hello():\n    pass\n")

        coder = _make_coder(tmp_path)
        # Deliberately do NOT add abs_path to abs_fnames
        coder.partial_response_content = (
            "hello.py\n"
            "```\n"
            "<<<<<<< SEARCH\n"
            "def hello():\n"
            "    pass\n"
            "=======\n"
            "def hello():\n"
            "    return 99\n"
            ">>>>>>> REPLACE\n"
            "```\n"
        )
        coder.fence = ("```", "```")

        edited = coder.apply_updates()

        assert len(edited) == 0
        assert "pass" in f.read_text()


# ---------------------------------------------------------------------------
# 4. New file in a subdirectory
# ---------------------------------------------------------------------------

class TestApplyUpdatesNewFileSubdirectory:
    """test_apply_updates_new_file_subdirectory"""

    def test_apply_updates_new_file_subdirectory(self, tmp_path):
        # Pre-create the subdirectory so write_text succeeds
        subdir = tmp_path / "src" / "utils"
        subdir.mkdir(parents=True, exist_ok=True)

        coder = _make_coder(tmp_path)
        coder.partial_response_content = (
            "src/utils/helper.py\n"
            "```\n"
            "<<<<<<< SEARCH\n"
            "=======\n"
            "def helper():\n"
            "    pass\n"
            ">>>>>>> REPLACE\n"
            "```\n"
        )
        coder.fence = ("```", "```")

        edited = coder.apply_updates()

        abs_path = coder.abs_root_path("src/utils/helper.py")
        assert abs_path in edited
        assert Path(abs_path).exists()
        assert "def helper():" in Path(abs_path).read_text()


# ---------------------------------------------------------------------------
# 5. Two SEARCH/REPLACE blocks in one response
# ---------------------------------------------------------------------------

class TestApplyUpdatesMultipleEdits:
    """test_apply_updates_multiple_edits"""

    def test_apply_updates_multiple_edits(self, tmp_path):
        f = tmp_path / "multi.py"
        f.write_text("def foo():\n    return 1\n\ndef bar():\n    return 2\n")

        coder = _make_coder(tmp_path)
        abs_path = str(f)
        coder.abs_fnames.add(abs_path)
        coder.partial_response_content = (
            "multi.py\n"
            "```\n"
            "<<<<<<< SEARCH\n"
            "def foo():\n"
            "    return 1\n"
            "=======\n"
            "def foo():\n"
            "    return 10\n"
            ">>>>>>> REPLACE\n"
            "```\n"
            "\n"
            "multi.py\n"
            "```\n"
            "<<<<<<< SEARCH\n"
            "def bar():\n"
            "    return 2\n"
            "=======\n"
            "def bar():\n"
            "    return 20\n"
            ">>>>>>> REPLACE\n"
            "```\n"
        )
        coder.fence = ("```", "```")

        edited = coder.apply_updates()

        assert abs_path in edited
        content = Path(abs_path).read_text()
        assert "return 10" in content
        assert "return 20" in content


# ---------------------------------------------------------------------------
# 6. First edit succeeds, second fails -> partial failure
# ---------------------------------------------------------------------------

class TestApplyUpdatesPartialFailure:
    """test_apply_updates_partial_failure"""

    def test_apply_updates_partial_failure(self, tmp_path):
        f = tmp_path / "partial.py"
        f.write_text("def foo():\n    return 1\n")

        coder = _make_coder(tmp_path)
        abs_path = str(f)
        coder.abs_fnames.add(abs_path)
        coder.partial_response_content = (
            "partial.py\n"
            "```\n"
            "<<<<<<< SEARCH\n"
            "def foo():\n"
            "    return 1\n"
            "=======\n"
            "def foo():\n"
            "    return 10\n"
            ">>>>>>> REPLACE\n"
            "```\n"
            "\n"
            "partial.py\n"
            "```\n"
            "<<<<<<< SEARCH\n"
            "this line does not exist\n"
            "=======\n"
            "replaced\n"
            ">>>>>>> REPLACE\n"
            "```\n"
        )
        coder.fence = ("```", "```")

        # _report_failed_edits calls io.tool_error which prints to stderr;
        # we just ensure no exception and that the successful edit was applied.
        edited = coder.apply_updates()

        assert abs_path in edited
        content = Path(abs_path).read_text()
        assert "return 10" in content


# ---------------------------------------------------------------------------
# 7. dry_run=True -> file not written, but edit counted
# ---------------------------------------------------------------------------

class TestApplyUpdatesDryRun:
    """test_apply_updates_dry_run"""

    def test_apply_updates_dry_run(self, tmp_path):
        coder = _make_coder(tmp_path, dry_run=True)
        coder.partial_response_content = (
            "dry_file.py\n"
            "```\n"
            "<<<<<<< SEARCH\n"
            "=======\n"
            "x = 1\n"
            ">>>>>>> REPLACE\n"
            "```\n"
        )
        coder.fence = ("```", "```")

        edited = coder.apply_updates()

        abs_path = coder.abs_root_path("dry_file.py")
        # The edit should be counted
        assert abs_path in edited
        # But the file should NOT exist on disk (dry run)
        assert not Path(abs_path).exists()


# ---------------------------------------------------------------------------
# 8. Empty content -> no edits
# ---------------------------------------------------------------------------

class TestApplyUpdatesEmptyContent:
    """test_apply_updates_empty_content"""

    def test_apply_updates_empty_content(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.partial_response_content = ""

        edited = coder.apply_updates()

        assert len(edited) == 0


# ---------------------------------------------------------------------------
# 9. Response with no SEARCH/REPLACE blocks -> no edits
# ---------------------------------------------------------------------------

class TestApplyUpdatesNoBlocks:
    """test_apply_updates_no_blocks"""

    def test_apply_updates_no_blocks(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.partial_response_content = (
            "Here is some explanation without any edit blocks.\n"
        )

        edited = coder.apply_updates()

        assert len(edited) == 0


# ---------------------------------------------------------------------------
# 10. Backup is created (backup_manager attribute exists after apply_updates)
# ---------------------------------------------------------------------------

class TestApplyUpdatesBackupCalled:
    """test_apply_updates_backup_called"""

    def test_apply_updates_backup_called(self, tmp_path):
        f = tmp_path / "backed.py"
        f.write_text("original = True\n")

        coder = _make_coder(tmp_path)
        abs_path = str(f)
        coder.abs_fnames.add(abs_path)
        coder.partial_response_content = (
            "backed.py\n"
            "```\n"
            "<<<<<<< SEARCH\n"
            "original = True\n"
            "=======\n"
            "original = False\n"
            ">>>>>>> REPLACE\n"
            "```\n"
        )
        coder.fence = ("```", "```")

        coder.apply_updates()

        # backup_manager must have been initialised
        assert hasattr(coder, "backup_manager")
        # There should be a session backup for the edited file
        abs_resolved = str(Path(abs_path).resolve())
        assert abs_resolved in coder.backup_manager.session_backups
        assert len(coder.backup_manager.session_backups[abs_resolved]) > 0


# ---------------------------------------------------------------------------
# 11. Valid Python file -> no warnings from _lint_edited_files
# ---------------------------------------------------------------------------

class TestLintEditedFilesValid:
    """test_lint_edited_files_valid"""

    def test_lint_edited_files_valid(self, tmp_path):
        f = tmp_path / "valid.py"
        f.write_text("x = 1\n")

        coder = _make_coder(tmp_path)
        abs_path = str(f)

        # Should not raise
        coder._lint_edited_files({abs_path})


# ---------------------------------------------------------------------------
# 12. Invalid Python file -> lint errors reported (no exception)
# ---------------------------------------------------------------------------

class TestLintEditedFilesInvalid:
    """test_lint_edited_files_invalid"""

    def test_lint_edited_files_invalid(self, tmp_path):
        f = tmp_path / "invalid.py"
        f.write_text("def broken(\n")

        coder = _make_coder(tmp_path)
        abs_path = str(f)

        # _lint_edited_files calls io.tool_warning for errors.
        # Just verify no exception is raised.
        coder._lint_edited_files({abs_path})


# ---------------------------------------------------------------------------
# 13. _report_failed_edits produces error message (no exception)
# ---------------------------------------------------------------------------

class TestReportFailedEditsFormat:
    """test_report_failed_edits_format"""

    def test_report_failed_edits_format(self, tmp_path):
        coder = _make_coder(tmp_path)
        path = "some_file.py"

        # Should not raise
        coder._report_failed_edits([(path, "old text", "new text")], [])

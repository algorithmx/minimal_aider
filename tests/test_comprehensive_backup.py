"""
Comprehensive tests for backup module.
"""

import pytest
import json
from pathlib import Path
from datetime import datetime
from aider.backup import BackupManager


class TestBackupManagerComprehensive:
    """Comprehensive tests for BackupManager."""

    def test_backup_single_file(self, tmp_path):
        """Test backing up a single file."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("original content")
        
        bm = BackupManager()
        bm.backup_file(str(test_file))
        
        history = bm.get_backup_history(str(test_file))
        assert len(history) == 1
        assert history[0]["content"] == "original content"
        assert history[0]["exists"] is True
        assert "timestamp" in history[0]

    def test_backup_nonexistent_file(self, tmp_path):
        """Test backing up a file that doesn't exist."""
        nonexistent = tmp_path / "does_not_exist.txt"
        
        bm = BackupManager()
        bm.backup_file(str(nonexistent))
        
        history = bm.get_backup_history(str(nonexistent))
        assert len(history) == 1
        assert history[0]["exists"] is False
        assert history[0]["content"] is None

    def test_multiple_backups_same_file(self, tmp_path):
        """Test multiple backups of the same file."""
        test_file = tmp_path / "test.txt"
        
        bm = BackupManager()
        
        # Backup version 1
        test_file.write_text("version 1")
        bm.backup_file(str(test_file))
        
        # Backup version 2
        test_file.write_text("version 2")
        bm.backup_file(str(test_file))
        
        # Backup version 3
        test_file.write_text("version 3")
        bm.backup_file(str(test_file))
        
        history = bm.get_backup_history(str(test_file))
        assert len(history) == 3
        assert history[0]["content"] == "version 1"
        assert history[1]["content"] == "version 2"
        assert history[2]["content"] == "version 3"

    def test_backup_multiple_files(self, tmp_path):
        """Test backing up multiple different files."""
        file1 = tmp_path / "file1.txt"
        file2 = tmp_path / "file2.txt"
        file1.write_text("content1")
        file2.write_text("content2")
        
        bm = BackupManager()
        bm.backup_file(str(file1))
        bm.backup_file(str(file2))
        
        assert len(bm.get_backup_history(str(file1))) == 1
        assert len(bm.get_backup_history(str(file2))) == 1

    def test_backup_binary_file(self, tmp_path):
        """Test backing up a binary file."""
        binary_file = tmp_path / "binary.bin"
        binary_content = bytes([0x00, 0x01, 0x02, 0xFF])
        binary_file.write_bytes(binary_content)
        
        bm = BackupManager()
        result = bm.backup_file(str(binary_file))
        
        # Binary files should be backed up but content might be None
        history = bm.get_backup_history(str(binary_file))
        assert len(history) == 1

    def test_backup_large_file(self, tmp_path):
        """Test backing up a large file."""
        large_file = tmp_path / "large.txt"
        large_content = "x" * (1024 * 1024)  # 1MB
        large_file.write_text(large_content)
        
        bm = BackupManager()
        bm.backup_file(str(large_file))
        
        history = bm.get_backup_history(str(large_file))
        assert len(history) == 1
        assert history[0]["content"] == large_content

    def test_max_backups_limit(self, tmp_path):
        """Test that max_backups limit is enforced."""
        test_file = tmp_path / "test.txt"
        
        bm = BackupManager(max_backups=3)
        
        for i in range(5):
            test_file.write_text(f"version {i}")
            bm.backup_file(str(test_file))
        
        history = bm.get_backup_history(str(test_file))
        assert len(history) == 3
        # Should keep most recent
        assert history[0]["content"] == "version 2"
        assert history[2]["content"] == "version 4"


class TestUndoComprehensive:
    """Comprehensive tests for undo functionality."""

    def test_undo_file_modification(self, tmp_path):
        """Test undoing a file modification."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("original")
        
        bm = BackupManager()
        bm.backup_file(str(test_file))
        
        # Modify
        test_file.write_text("modified")
        assert test_file.read_text() == "modified"
        
        # Undo
        results = bm.undo_last(str(test_file))
        
        assert results[0][1] is True  # Success
        assert test_file.read_text() == "original"

    def test_undo_multiple_times(self, tmp_path):
        """Test undoing multiple times."""
        test_file = tmp_path / "test.txt"
        
        bm = BackupManager()
        
        # Version 1
        test_file.write_text("v1")
        bm.backup_file(str(test_file))
        
        # Version 2 - backup BEFORE writing
        bm.backup_file(str(test_file))
        test_file.write_text("v2")
        
        # Version 3 - backup BEFORE writing
        bm.backup_file(str(test_file))
        test_file.write_text("v3")
        
        # Undo to v2
        bm.undo_last(str(test_file))
        assert test_file.read_text() == "v2"
        
        # Undo to v1
        bm.undo_last(str(test_file))
        assert test_file.read_text() == "v1"

    def test_undo_new_file_creation(self, tmp_path):
        """Test undoing creation of a new file."""
        new_file = tmp_path / "new.txt"
        
        bm = BackupManager()
        
        # Backup non-existent state
        bm.backup_file(str(new_file))
        
        # Create file
        new_file.write_text("new content")
        assert new_file.exists()
        
        # Undo should remove file
        results = bm.undo_last(str(new_file))
        
        assert results[0][1] is True
        assert not new_file.exists()

    def test_undo_file_deletion(self, tmp_path):
        """Test undoing a file deletion."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        
        bm = BackupManager()
        bm.backup_file(str(test_file))
        
        # Delete file
        test_file.unlink()
        assert not test_file.exists()
        
        # Undo should restore file
        results = bm.undo_last(str(test_file))
        
        assert results[0][1] is True
        assert test_file.exists()
        assert test_file.read_text() == "content"

    def test_undo_no_backup(self, tmp_path):
        """Test undo when no backup exists."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        
        bm = BackupManager()
        # Don't backup
        
        results = bm.undo_last(str(test_file))
        
        assert results[0][1] is False  # Failed
        assert "No backup" in results[0][2]

    def test_undo_empty_stack(self, tmp_path):
        """Test undo when backup stack is empty."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        
        bm = BackupManager()
        bm.backup_file(str(test_file))
        
        # Undo once (empties stack)
        bm.undo_last(str(test_file))
        
        # Try to undo again
        results = bm.undo_last(str(test_file))
        
        assert results[0][1] is False

    def test_undo_multiple_files(self, tmp_path):
        """Test undoing multiple files at once."""
        file1 = tmp_path / "file1.txt"
        file2 = tmp_path / "file2.txt"
        file1.write_text("original1")
        file2.write_text("original2")
        
        bm = BackupManager()
        bm.backup_files([str(file1), str(file2)])
        
        # Modify both
        file1.write_text("modified1")
        file2.write_text("modified2")
        
        # Undo both
        results = bm.undo_last()
        
        assert len(results) == 2
        assert file1.read_text() == "original1"
        assert file2.read_text() == "original2"


class TestCanUndo:
    """Tests for can_undo functionality."""

    def test_can_undo_with_backup(self, tmp_path):
        """Test can_undo returns True with backup."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        
        bm = BackupManager()
        bm.backup_file(str(test_file))
        
        assert bm.can_undo(str(test_file)) is True
        assert bm.can_undo() is True

    def test_can_undo_without_backup(self, tmp_path):
        """Test can_undo returns False without backup."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        
        bm = BackupManager()
        
        assert bm.can_undo(str(test_file)) is False
        assert bm.can_undo() is False

    def test_can_undo_after_undo(self, tmp_path):
        """Test can_undo after undoing."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        
        bm = BackupManager()
        bm.backup_file(str(test_file))
        
        assert bm.can_undo(str(test_file)) is True
        
        bm.undo_last(str(test_file))
        
        assert bm.can_undo(str(test_file)) is False


class TestClearSession:
    """Tests for clearing session."""

    def test_clear_session_removes_all(self, tmp_path):
        """Test clear_session removes all backups."""
        file1 = tmp_path / "file1.txt"
        file2 = tmp_path / "file2.txt"
        file1.write_text("content1")
        file2.write_text("content2")
        
        bm = BackupManager()
        bm.backup_file(str(file1))
        bm.backup_file(str(file2))
        
        assert bm.can_undo() is True
        
        bm.clear_session()
        
        assert bm.can_undo() is False
        assert not bm.session_backups


class TestPersistentBackup:
    """Tests for persistent backup functionality."""

    def test_save_persistent_backup(self, tmp_path):
        """Test saving a persistent backup."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        
        backup_dir = tmp_path / "backups"
        bm = BackupManager(backup_dir=str(backup_dir))
        
        result = bm.save_persistent_backup(str(test_file), "v1")
        
        assert result is True
        assert (backup_dir / "test.txt" / "v1.txt").exists()
        assert (backup_dir / "test.txt" / "v1.json").exists()

    def test_list_persistent_backups(self, tmp_path):
        """Test listing persistent backups."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        
        backup_dir = tmp_path / "backups"
        bm = BackupManager(backup_dir=str(backup_dir))
        
        bm.save_persistent_backup(str(test_file), "v1")
        bm.save_persistent_backup(str(test_file), "v2")
        
        backups = bm.list_persistent_backups(str(test_file))
        
        assert len(backups) == 2
        assert backups[0][0] in ["v1", "v2"]
        assert backups[1][0] in ["v1", "v2"]

    def test_restore_persistent_backup(self, tmp_path):
        """Test restoring from persistent backup."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("original")
        
        backup_dir = tmp_path / "backups"
        bm = BackupManager(backup_dir=str(backup_dir))
        
        bm.save_persistent_backup(str(test_file), "v1")
        
        # Modify
        test_file.write_text("modified")
        
        # Restore
        result = bm.restore_persistent_backup(str(test_file), "v1")
        
        assert result is True
        assert test_file.read_text() == "original"

    def test_restore_nonexistent_backup(self, tmp_path):
        """Test restoring a backup that doesn't exist."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        
        backup_dir = tmp_path / "backups"
        bm = BackupManager(backup_dir=str(backup_dir))
        
        result = bm.restore_persistent_backup(str(test_file), "nonexistent")
        
        assert result is False

    def test_persistent_backup_metadata(self, tmp_path):
        """Test that backup metadata is saved correctly."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        
        backup_dir = tmp_path / "backups"
        bm = BackupManager(backup_dir=str(backup_dir))
        
        bm.save_persistent_backup(str(test_file), "v1")
        
        meta_path = backup_dir / "test.txt" / "v1.json"
        with open(meta_path) as f:
            metadata = json.load(f)
        
        assert "timestamp" in metadata
        assert "original_path" in metadata
        assert "backup_path" in metadata


class TestEdgeCases:
    """Edge case tests."""

    def test_backup_directory_not_file(self, tmp_path):
        """Test backing up a directory instead of file."""
        test_dir = tmp_path / "testdir"
        test_dir.mkdir()
        
        bm = BackupManager()
        result = bm.backup_file(str(test_dir))
        
        # Should handle gracefully
        assert result is not None

    def test_backup_special_chars_in_filename(self, tmp_path):
        """Test backing up files with special characters."""
        test_file = tmp_path / "file with spaces.txt"
        test_file.write_text("content")
        
        bm = BackupManager()
        bm.backup_file(str(test_file))
        
        history = bm.get_backup_history(str(test_file))
        assert len(history) == 1

    def test_backup_unicode_content(self, tmp_path):
        """Test backing up files with unicode content."""
        test_file = tmp_path / "unicode.txt"
        test_file.write_text("你好世界 🎉 émojis", encoding="utf-8")
        
        bm = BackupManager()
        bm.backup_file(str(test_file))
        
        history = bm.get_backup_history(str(test_file))
        assert history[0]["content"] == "你好世界 🎉 émojis"

    def test_backup_symlink(self, tmp_path):
        """Test backing up a symbolic link."""
        target = tmp_path / "target.txt"
        target.write_text("content")
        symlink = tmp_path / "link.txt"
        symlink.symlink_to(target)
        
        bm = BackupManager()
        result = bm.backup_file(str(symlink))
        
        # Should resolve symlink
        assert result is True

    def test_concurrent_backups(self, tmp_path):
        """Test backup behavior with concurrent modifications."""
        import threading
        
        test_file = tmp_path / "concurrent.txt"
        test_file.write_text("initial")
        
        bm = BackupManager()
        
        def backup_and_modify(i):
            test_file.write_text(f"content {i}")
            bm.backup_file(str(test_file))
        
        threads = [threading.Thread(target=backup_and_modify, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        history = bm.get_backup_history(str(test_file))
        # Should have some backups (exact count may vary due to threading)
        assert len(history) >= 1

    def test_backup_permission_error(self, tmp_path):
        """Test backup with permission errors."""
        test_file = tmp_path / "readonly.txt"
        test_file.write_text("content")
        test_file.chmod(0o000)  # No permissions
        
        bm = BackupManager()
        
        try:
            result = bm.backup_file(str(test_file))
            # May fail or succeed depending on OS
        finally:
            test_file.chmod(0o644)  # Restore permissions

    def test_get_backup_history_nonexistent(self, tmp_path):
        """Test get_backup_history for file never backed up."""
        bm = BackupManager()
        
        history = bm.get_backup_history("/nonexistent/path/file.txt")
        
        assert history == []

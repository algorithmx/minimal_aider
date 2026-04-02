"""
Tests for the backup module.
"""

import pytest
from pathlib import Path
from aider.backup import BackupManager


class TestBackupManager:
    """Tests for BackupManager."""

    def test_backup_file(self, tmp_path):
        """Test backing up a file."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("original content")
        
        bm = BackupManager()
        bm.backup_file(str(test_file))
        
        # Should have one backup
        history = bm.get_backup_history(str(test_file))
        assert len(history) == 1
        assert history[0]["content"] == "original content"
        assert history[0]["exists"] is True

    def test_backup_nonexistent_file(self, tmp_path):
        """Test backing up a non-existent file (for tracking new file creation)."""
        test_file = tmp_path / "new_file.txt"
        
        bm = BackupManager()
        bm.backup_file(str(test_file))
        
        history = bm.get_backup_history(str(test_file))
        assert len(history) == 1
        assert history[0]["exists"] is False
        assert history[0]["content"] is None

    def test_undo_last(self, tmp_path):
        """Test undoing the last edit."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("original content")
        
        bm = BackupManager()
        bm.backup_file(str(test_file))
        
        # Modify file
        test_file.write_text("modified content")
        
        # Undo
        results = bm.undo_last(str(test_file))
        assert len(results) == 1
        assert results[0][1] is True  # Success
        
        # Check file restored
        assert test_file.read_text() == "original content"

    def test_undo_new_file(self, tmp_path):
        """Test undoing a new file creation."""
        test_file = tmp_path / "new_file.txt"
        
        bm = BackupManager()
        bm.backup_file(str(test_file))  # Backup non-existent state
        
        # Create the file
        test_file.write_text("new content")
        assert test_file.exists()
        
        # Undo
        results = bm.undo_last(str(test_file))
        assert results[0][1] is True  # Success
        
        # File should be removed
        assert not test_file.exists()

    def test_undo_no_backup(self, tmp_path):
        """Test undoing when no backup exists."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        
        bm = BackupManager()
        # Don't backup
        
        results = bm.undo_last(str(test_file))
        assert results[0][1] is False  # Failed
        assert "No backup" in results[0][2]

    def test_backup_multiple_files(self, tmp_path):
        """Test backing up multiple files at once."""
        file1 = tmp_path / "file1.txt"
        file2 = tmp_path / "file2.txt"
        file1.write_text("content1")
        file2.write_text("content2")
        
        bm = BackupManager()
        bm.backup_files([str(file1), str(file2)])
        
        # Modify both
        file1.write_text("new1")
        file2.write_text("new2")
        
        # Undo all
        results = bm.undo_last()  # No specific file = undo all from last operation
        
        # Check both restored
        assert file1.read_text() == "content1"
        assert file2.read_text() == "content2"

    def test_can_undo(self, tmp_path):
        """Test can_undo check."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        
        bm = BackupManager()
        
        assert not bm.can_undo(str(test_file))
        assert not bm.can_undo()
        
        bm.backup_file(str(test_file))
        
        assert bm.can_undo(str(test_file))
        assert bm.can_undo()

    def test_clear_session(self, tmp_path):
        """Test clearing session backups."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        
        bm = BackupManager()
        bm.backup_file(str(test_file))
        
        assert bm.can_undo(str(test_file))
        
        bm.clear_session()
        
        assert not bm.can_undo(str(test_file))

    def test_max_backups(self, tmp_path):
        """Test that max_backups limit is respected."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")
        
        bm = BackupManager(max_backups=3)
        
        for i in range(5):
            test_file.write_text(f"content{i}")
            bm.backup_file(str(test_file))
        
        history = bm.get_backup_history(str(test_file))
        assert len(history) == 3  # Should be limited to max_backups

    def test_persistent_backup(self, tmp_path):
        """Test saving persistent backups."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("persistent content")
        
        backup_dir = tmp_path / "backups"
        bm = BackupManager(backup_dir=str(backup_dir))
        
        result = bm.save_persistent_backup(str(test_file), "v1")
        assert result is True
        
        # Check backup was created
        backups = bm.list_persistent_backups(str(test_file))
        assert len(backups) == 1
        assert backups[0][0] == "v1"

    def test_restore_persistent_backup(self, tmp_path):
        """Test restoring from persistent backup."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("original")
        
        backup_dir = tmp_path / "backups"
        bm = BackupManager(backup_dir=str(backup_dir))
        
        bm.save_persistent_backup(str(test_file), "v1")
        
        # Modify file
        test_file.write_text("modified")
        
        # Restore
        result = bm.restore_persistent_backup(str(test_file), "v1")
        assert result is True
        
        # Check restored
        assert test_file.read_text() == "original"

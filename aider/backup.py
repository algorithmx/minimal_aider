"""
Simple file backup system for undo capability.
Replaces git-based undo since we removed git dependency.
"""

import json
import shutil
from datetime import datetime
from pathlib import Path


class BackupManager:
    """
    Manages file backups for undo capability.
    
    Stores backups both in memory (for quick session undo) and optionally
    on disk (for persistence across sessions).
    """
    
    def __init__(self, backup_dir=".aider/backups", max_backups=100):
        """
        Initialize backup manager.
        
        Args:
            backup_dir: Directory to store persistent backups
            max_backups: Maximum number of backups to keep per file
        """
        self.backup_dir = Path(backup_dir)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self.max_backups = max_backups
        
        # In-memory storage for current session
        # Maps filepath -> list of (timestamp, content) tuples
        self.session_backups = {}
        
        # Track which files were modified in the last operation
        self.last_operation_files = []
    
    def backup_file(self, filepath):
        """
        Backup a file before editing.
        
        Args:
            filepath: Path to file to backup
            
        Returns:
            True if backup was created, False if file doesn't exist
        """
        path = Path(filepath)
        abs_path = str(path.absolute())
        
        if not path.exists():
            # New file - backup "empty" state
            self.session_backups.setdefault(abs_path, []).append({
                "timestamp": datetime.now().isoformat(),
                "content": None,  # None indicates file didn't exist
                "exists": False,
            })
            return True
        
        try:
            content = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, IOError):
            # Binary file or unreadable - skip content backup
            content = None
        
        backup_info = {
            "timestamp": datetime.now().isoformat(),
            "content": content,
            "exists": True,
        }
        
        # Add to session backups
        if abs_path not in self.session_backups:
            self.session_backups[abs_path] = []
        self.session_backups[abs_path].append(backup_info)
        
        # Trim old backups
        if len(self.session_backups[abs_path]) > self.max_backups:
            self.session_backups[abs_path] = self.session_backups[abs_path][-self.max_backups:]
        
        return True
    
    def backup_files(self, filepaths):
        """
        Backup multiple files.
        
        Args:
            filepaths: List of file paths to backup
        """
        self.last_operation_files = []
        for filepath in filepaths:
            if self.backup_file(filepath):
                self.last_operation_files.append(filepath)
    
    def undo_last(self, filepath=None):
        """
        Undo the last edit operation.
        
        Args:
            filepath: Specific file to undo, or None to undo all files
                     from the last operation
                     
        Returns:
            List of (filepath, success, message) tuples
        """
        results = []
        
        if filepath:
            files_to_undo = [filepath]
        else:
            files_to_undo = self.last_operation_files
        
        for fp in files_to_undo:
            abs_path = str(Path(fp).absolute())
            
            if abs_path not in self.session_backups or not self.session_backups[abs_path]:
                results.append((fp, False, "No backup available"))
                continue
            
            # Get the most recent backup
            backup = self.session_backups[abs_path].pop()
            
            try:
                if backup["exists"]:
                    if backup["content"] is not None:
                        Path(fp).write_text(backup["content"], encoding="utf-8")
                    results.append((fp, True, "Restored"))
                else:
                    # File didn't exist before - remove it
                    if Path(fp).exists():
                        Path(fp).unlink()
                    results.append((fp, True, "Removed (file was created)"))
            except IOError as e:
                results.append((fp, False, f"IO error: {e}"))
        
        return results
    
    def get_backup_history(self, filepath):
        """
        Get backup history for a file.
        
        Args:
            filepath: Path to file
            
        Returns:
            List of backup info dicts
        """
        abs_path = str(Path(filepath).absolute())
        return list(self.session_backups.get(abs_path, []))
    
    def can_undo(self, filepath=None):
        """
        Check if undo is available.
        
        Args:
            filepath: Specific file to check, or None for any file
            
        Returns:
            True if undo is available
        """
        if filepath:
            abs_path = str(Path(filepath).absolute())
            return abs_path in self.session_backups and len(self.session_backups[abs_path]) > 0
        
        for backups in self.session_backups.values():
            if backups:
                return True
        return False
    
    def clear_session(self):
        """Clear all session backups."""
        self.session_backups = {}
        self.last_operation_files = []
    
    def save_persistent_backup(self, filepath, backup_name=None):
        """
        Save a backup to persistent storage.
        
        Args:
            filepath: File to backup
            backup_name: Name for this backup (default: timestamp)
        """
        path = Path(filepath)
        if not path.exists():
            return False
        
        if backup_name is None:
            backup_name = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        backup_subdir = self.backup_dir / path.name
        backup_subdir.mkdir(parents=True, exist_ok=True)
        
        backup_path = backup_subdir / f"{backup_name}{path.suffix}"
        
        try:
            shutil.copy2(filepath, backup_path)
            
            # Save metadata
            meta_path = backup_subdir / f"{backup_name}.json"
            meta = {
                "timestamp": datetime.now().isoformat(),
                "original_path": str(path.absolute()),
                "backup_path": str(backup_path),
            }
            meta_path.write_text(json.dumps(meta, indent=2))
            return True
        except IOError:
            return False
    
    def list_persistent_backups(self, filepath):
        """
        List available persistent backups for a file.
        
        Args:
            filepath: Original file path
            
        Returns:
            List of (backup_name, timestamp, backup_path) tuples
        """
        path = Path(filepath)
        backup_subdir = self.backup_dir / path.name
        
        if not backup_subdir.exists():
            return []
        
        backups = []
        for meta_file in backup_subdir.glob("*.json"):
            try:
                meta = json.loads(meta_file.read_text())
                backups.append((
                    meta_file.stem,
                    meta.get("timestamp", "unknown"),
                    meta.get("backup_path", "unknown")
                ))
            except (json.JSONDecodeError, IOError):
                continue
        
        backups.sort(key=lambda x: x[1], reverse=True)
        return backups
    
    def restore_persistent_backup(self, filepath, backup_name):
        """
        Restore from a persistent backup.
        
        Args:
            filepath: File to restore
            backup_name: Name of backup to restore
            
        Returns:
            True if successful
        """
        path = Path(filepath)
        backup_subdir = self.backup_dir / path.name
        backup_path = backup_subdir / f"{backup_name}{path.suffix}"
        
        if not backup_path.exists():
            return False
        
        try:
            # Backup current state first
            self.backup_file(filepath)
            
            shutil.copy2(backup_path, filepath)
            return True
        except IOError:
            return False

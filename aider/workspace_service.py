"""Validated workspace path and file-operation authority."""

from pathlib import Path

from aider.exceptions import FileAccessError, FileNotFoundAiderError
from aider.runtime_types import FileOpResult


class WorkspaceService:
    """Owns path resolution and containment checks for the workspace root."""

    def __init__(self, root, io):
        self.root = Path(root).resolve()
        self.io = io

    def resolve_path(self, path: str) -> Path:
        """Resolve a user-supplied path and require containment under root."""
        candidate = Path(path)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        resolved = candidate.resolve()
        self._ensure_within_root(resolved, path)
        return resolved

    def resolve_existing_file(self, path: str) -> Path:
        """Resolve a path and require that it exists."""
        resolved = self.resolve_path(path)
        if not resolved.exists():
            raise FileNotFoundAiderError(f"Error: File '{path}' does not exist")
        return resolved

    def resolve_for_create(self, path: str) -> Path:
        """Resolve a path that may not exist yet but must remain in root."""
        return self.resolve_path(path)

    def read_text(self, path: str) -> str:
        """Read a text file after containment validation."""
        return self.io.read_text(str(self.resolve_existing_file(path)))

    def write_text(self, path: str, content: str) -> FileOpResult:
        """Write text to a validated in-root path."""
        resolved = self.resolve_for_create(path)
        self.io.write_text(str(resolved), content)
        return FileOpResult(operation="write", path=str(resolved), success=True, message="written")

    def delete_file(self, path: str) -> FileOpResult:
        """Delete a validated in-root file."""
        resolved = self.resolve_existing_file(path)
        resolved.unlink()
        return FileOpResult(operation="delete", path=str(resolved), success=True, message="deleted")

    def rename_file(self, old_path: str, new_path: str) -> FileOpResult:
        """Rename a validated in-root file to a validated in-root destination."""
        old_resolved = self.resolve_existing_file(old_path)
        new_resolved = self.resolve_for_create(new_path)
        old_resolved.rename(new_resolved)
        return FileOpResult(operation="rename", path=str(new_resolved), success=True, message="renamed")

    def _ensure_within_root(self, resolved: Path, raw_path: str):
        if not resolved.is_relative_to(self.root):
            raise FileAccessError(f"Error: Access denied for path '{raw_path}' outside workspace root")
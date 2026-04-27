from pathlib import Path

import pytest

from aider.exceptions import FileAccessError
from aider.io import InputOutput
from aider.workspace_service import WorkspaceService


class TestWorkspaceServiceResolution:
    def test_resolve_relative_in_root(self, tmp_path):
        service = WorkspaceService(tmp_path, InputOutput())
        assert service.resolve_path("foo.py") == (tmp_path / "foo.py").resolve()

    def test_resolve_absolute_in_root(self, tmp_path):
        service = WorkspaceService(tmp_path, InputOutput())
        path = (tmp_path / "bar.py").resolve()
        assert service.resolve_path(str(path)) == path

    def test_rejects_dotdot_escape(self, tmp_path):
        service = WorkspaceService(tmp_path, InputOutput())
        with pytest.raises(FileAccessError):
            service.resolve_path("../escape.py")

    def test_rejects_absolute_outside_root(self, tmp_path):
        service = WorkspaceService(tmp_path, InputOutput())
        outside = (tmp_path.parent / "outside.py").resolve()
        with pytest.raises(FileAccessError):
            service.resolve_path(str(outside))


class TestWorkspaceServiceMutations:
    def test_write_supports_nested_create_inside_root(self, tmp_path):
        service = WorkspaceService(tmp_path, InputOutput())
        result = service.write_text("nested/created.py", "x = 1\n")
        assert result.success is True
        assert (tmp_path / "nested" / "created.py").read_text() == "x = 1\n"

    def test_rename_in_root_succeeds(self, tmp_path):
        service = WorkspaceService(tmp_path, InputOutput())
        src = tmp_path / "old.py"
        src.write_text("x = 1\n")
        result = service.rename_file("old.py", "new.py")
        assert result.success is True
        assert not src.exists()
        assert (tmp_path / "new.py").exists()

    def test_rename_escape_destination_rejected(self, tmp_path):
        service = WorkspaceService(tmp_path, InputOutput())
        src = tmp_path / "old.py"
        src.write_text("x = 1\n")
        with pytest.raises(FileAccessError):
            service.rename_file("old.py", "../new.py")
        assert src.exists()

    def test_delete_escape_rejected_before_mutation(self, tmp_path):
        service = WorkspaceService(tmp_path, InputOutput())
        victim = tmp_path.parent / "victim.py"
        victim.write_text("keep me\n")
        with pytest.raises(FileAccessError):
            service.delete_file(str(victim))
        assert victim.exists()
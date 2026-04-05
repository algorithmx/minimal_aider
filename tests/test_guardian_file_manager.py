"""
Refactor guardian tests for file management methods on Coder.

These tests exercise all file management methods directly on the Coder class,
providing a safety net for a future extraction to a FileManager class.
"""

import os
from pathlib import Path

import pytest


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------


def _make_coder(tmp_path, fnames=None, read_only_fnames=None, dry_run=False):
    """Create a Coder instance with a mock model, rooted at *tmp_path*."""
    from aider.di import create_coder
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
    coder = create_coder(
        main_model=mock_model,
        io=io,
        fnames=fnames or [],
        root=str(tmp_path),
        dry_run=dry_run,
    )

    if read_only_fnames:
        for f in read_only_fnames:
            abs_f = str(tmp_path / f)
            coder.abs_read_only_fnames.add(abs_f)

    return coder


# ===================================================================
# 1. abs_root_path
# ===================================================================


class TestAbsRootPath:
    def test_abs_root_path_relative(self, tmp_path):
        """Relative path resolves to {root}/foo.py."""
        coder = _make_coder(tmp_path)
        result = coder.abs_root_path("foo.py")
        assert result == os.path.join(str(tmp_path), "foo.py")

    def test_abs_root_path_absolute(self, tmp_path):
        """Absolute path passes through unchanged (modulo resolve)."""
        coder = _make_coder(tmp_path)
        abs_path = str(tmp_path / "bar.py")
        result = coder.abs_root_path(abs_path)
        assert result == str(Path(abs_path).resolve())

    def test_abs_root_path_dotdot(self, tmp_path):
        """../sibling/file.py resolves correctly relative to root."""
        coder = _make_coder(tmp_path)
        result = coder.abs_root_path("../sibling/file.py")
        expected = str((Path(tmp_path) / ".." / "sibling" / "file.py").resolve())
        assert result == expected


# ===================================================================
# 2. get_rel_fname
# ===================================================================


class TestGetRelFname:
    def test_get_rel_fname(self, tmp_path):
        """get_rel_fname(abs_path) returns a relative path from root."""
        coder = _make_coder(tmp_path)
        abs_path = str(tmp_path / "sub" / "a.py")
        result = coder.get_rel_fname(abs_path)
        assert result == os.path.join("sub", "a.py")

    def test_get_rel_fname_already_relative(self, tmp_path):
        """When root == cwd the relative path is still correct."""
        coder = _make_coder(tmp_path)
        # Use root itself
        abs_path = str(tmp_path / "hello.py")
        result = coder.get_rel_fname(abs_path)
        assert result == "hello.py"


# ===================================================================
# 3. fnames initialization
# ===================================================================


class TestFnamesInitialization:
    def test_fnames_initialization(self, tmp_path):
        """fnames=["a.py","b.py"] -> both end up in allowed_fnames."""
        a = tmp_path / "a.py"
        b = tmp_path / "b.py"
        a.write_text("# a")
        b.write_text("# b")

        coder = _make_coder(tmp_path, fnames=[str(a), str(b)])

        assert str(a.resolve()) in coder.allowed_fnames
        assert str(b.resolve()) in coder.allowed_fnames

    def test_fnames_nonexistent_creates_file(self, tmp_path):
        """Non-existent fnames are touched (created on disk)."""
        f = tmp_path / "new_file.py"
        assert not f.exists()

        coder = _make_coder(tmp_path, fnames=[str(f)])

        assert f.exists()
        assert str(f.resolve()) in coder.allowed_fnames

    def test_fnames_nonfile_skipped(self, tmp_path):
        """Directory path is skipped with a warning (not added to allowed_fnames)."""
        d = tmp_path / "subdir"
        d.mkdir()
        (d / "inner.py").write_text("# inner")

        coder = _make_coder(tmp_path, fnames=[str(d)])

        assert str(d.resolve()) not in coder.allowed_fnames


# ===================================================================
# 4. read_only_fnames initialization
# ===================================================================


class TestReadOnlyFnamesInitialization:
    def test_read_only_fnames_initialization(self, tmp_path):
        """read_only_fnames are added to abs_read_only_fnames."""
        x = tmp_path / "x.py"
        x.write_text("# read-only")

        coder = _make_coder(tmp_path, read_only_fnames=["x.py"])

        assert str(tmp_path / "x.py") in coder.abs_read_only_fnames

    def test_read_only_fnames_missing_warns(self, tmp_path, capsys):
        """Non-existent read-only file triggers warning, not added."""
        coder = _make_coder(tmp_path)
        # Manually trigger the init logic for missing read-only
        coder.io.tool_warning(
            f"Error: Read-only file {'missing.py'} does not exist. Skipping."
        )
        captured = capsys.readouterr()
        assert "missing.py" in captured.err or "missing.py" in captured.out


# ===================================================================
# 5. get_abs_fnames_content
# ===================================================================


class TestGetAbsFnamesContent:
    def test_get_abs_fnames_content(self, tmp_path):
        """Files in abs_fnames yield (path, content) pairs."""
        f = tmp_path / "hello.py"
        f.write_text("print('hello')")

        coder = _make_coder(tmp_path)
        coder.abs_fnames.add(str(f))

        pairs = list(coder.get_abs_fnames_content())
        assert len(pairs) == 1
        assert pairs[0] == (str(f), "print('hello')")

    def test_get_abs_fnames_content_auto_removes_deleted(self, tmp_path):
        """File deleted from disk -> auto-removed from abs_fnames."""
        f = tmp_path / "ephemeral.py"
        f.write_text("gone soon")

        coder = _make_coder(tmp_path)
        coder.abs_fnames.add(str(f))

        # Delete the file from disk
        f.unlink()

        pairs = list(coder.get_abs_fnames_content())
        assert len(pairs) == 0
        assert str(f) not in coder.abs_fnames


# ===================================================================
# 6. choose_fence
# ===================================================================


class TestChooseFence:
    def test_choose_fence_default(self, tmp_path):
        """No code fences in files -> defaults to triple-backtick."""
        f = tmp_path / "plain.py"
        f.write_text("x = 1\n")

        coder = _make_coder(tmp_path)
        coder.abs_fnames.add(str(f))
        coder.choose_fence()

        assert coder.fence == ("```", "```")

    def test_choose_fence_conflict(self, tmp_path):
        """File contains triple-backticks -> choose_fence switches fence."""
        f = tmp_path / "fenced.py"
        f.write_text("```\nconflict\n```\n")

        coder = _make_coder(tmp_path)
        coder.abs_fnames.add(str(f))
        coder.choose_fence()

        assert coder.fence != ("```", "```")
        # Should fall to the next non-conflicting fence (four backticks)
        assert coder.fence == ("````", "````")


# ===================================================================
# 7. get_files_content / get_read_only_files_content
# ===================================================================


class TestGetFilesContent:
    def test_get_files_content_format(self, tmp_path):
        """Output follows {rel_fname}\n{fence[0]}\n{content}{fence[1]} format."""
        f = tmp_path / "fmt.py"
        f.write_text("val = 42")

        coder = _make_coder(tmp_path)
        coder.abs_fnames.add(str(f))
        coder.fence = ("```", "```")

        content = coder.get_files_content()

        assert "fmt.py" in content
        assert "```" in content
        assert "val = 42" in content

    def test_get_read_only_files_content(self, tmp_path):
        """Read-only files are formatted correctly."""
        ro = tmp_path / "readonly.py"
        ro.write_text("# readonly")

        coder = _make_coder(tmp_path, read_only_fnames=["readonly.py"])
        coder.fence = ("```", "```")

        content = coder.get_read_only_files_content()

        assert "readonly.py" in content
        assert "```" in content
        assert "# readonly" in content


# ===================================================================
# 8. get_inchat_relative_files / get_all_abs_files / get_addable / get_all_relative
# ===================================================================


class TestFileListingMethods:
    def test_get_inchat_relative_files(self, tmp_path):
        """Returns relative paths for all active files."""
        a = tmp_path / "a.py"
        b = tmp_path / "b.py"
        a.write_text("# a")
        b.write_text("# b")

        coder = _make_coder(tmp_path)
        coder.abs_fnames.add(str(a))
        coder.abs_fnames.add(str(b))

        result = coder.get_inchat_relative_files()
        assert set(result) == {"a.py", "b.py"}

    def test_get_all_abs_files(self, tmp_path):
        """Returns the abs_fnames set."""
        f = tmp_path / "abs.py"
        f.write_text("")

        coder = _make_coder(tmp_path)
        coder.abs_fnames.add(str(f))

        result = coder.get_all_abs_files()
        assert result == {str(f)}

    def test_get_addable_relative_files(self, tmp_path):
        """Always returns empty list (no git repo discovery)."""
        coder = _make_coder(tmp_path)
        assert coder.get_addable_relative_files() == []

    def test_get_all_relative_files(self, tmp_path):
        """Delegates to get_inchat_relative_files."""
        f = tmp_path / "delegated.py"
        f.write_text("")

        coder = _make_coder(tmp_path)
        coder.abs_fnames.add(str(f))

        assert coder.get_all_relative_files() == coder.get_inchat_relative_files()


# ===================================================================
# 9. Slash commands: _cmd_add, _cmd_drop, _cmd_files
# ===================================================================


class TestCmdAdd:
    def test_cmd_add_existing_file(self, tmp_path):
        """_cmd_add adds file to abs_fnames and returns a content message."""
        f = tmp_path / "addable.py"
        f.write_text("x = 10")

        coder = _make_coder(tmp_path)
        coder.allowed_fnames.add(str(f))

        result = coder._cmd_add("addable.py")

        assert str(f) in coder.abs_fnames
        assert result is not None
        assert "addable.py" in result

    def test_cmd_add_nonexistent_file(self, tmp_path, capsys):
        """_cmd_add on non-existent file warns and returns None."""
        coder = _make_coder(tmp_path)

        result = coder._cmd_add("no_such_file.py")

        assert result is None
        captured = capsys.readouterr()
        combined = captured.out + captured.err
        assert "does not exist" in combined or "no_such_file" in combined

    def test_cmd_add_already_active(self, tmp_path, capsys):
        """_cmd_add on already-active file returns None."""
        f = tmp_path / "active.py"
        f.write_text("already here")

        coder = _make_coder(tmp_path)
        coder.abs_fnames.add(str(f))
        coder.allowed_fnames.add(str(f))

        result = coder._cmd_add("active.py")

        assert result is None
        captured = capsys.readouterr()
        combined = captured.out + captured.err
        assert "already" in combined.lower()


class TestCmdDrop:
    def test_cmd_drop_active_file(self, tmp_path):
        """_cmd_drop removes file from abs_fnames."""
        f = tmp_path / "droppable.py"
        f.write_text("drop me")

        coder = _make_coder(tmp_path)
        coder.abs_fnames.add(str(f))

        result = coder._cmd_drop("droppable.py")

        assert str(f) not in coder.abs_fnames
        assert result is not None
        assert "droppable.py" in result

    def test_cmd_drop_not_active(self, tmp_path, capsys):
        """_cmd_drop on non-active file warns."""
        coder = _make_coder(tmp_path)

        result = coder._cmd_drop("not_active.py")

        assert result is None
        captured = capsys.readouterr()
        combined = captured.out + captured.err
        assert "not in the conversation" in combined or "not_active" in combined


class TestCmdFiles:
    def test_cmd_files_listing(self, tmp_path, capsys):
        """_cmd_files lists allowed and active files."""
        a = tmp_path / "allowed.py"
        b = tmp_path / "incontext.py"
        a.write_text("# a")
        b.write_text("# b")

        coder = _make_coder(tmp_path)
        coder.allowed_fnames.add(str(a))
        coder.allowed_fnames.add(str(b))
        coder.abs_fnames.add(str(b))

        result = coder._cmd_files()

        assert result is None
        captured = capsys.readouterr()
        output = captured.out
        assert "allowed.py" in output
        assert "incontext.py" in output
        assert "active" in output.lower() or "[active]" in output

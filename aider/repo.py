import os


ANY_GIT_ERROR = (Exception,)


class _DummyRepo:
    """Minimal stand-in for git.Repo to avoid gitpython dependency issues."""
    class git:
        @staticmethod
        def add(path):
            pass
    working_tree_dir = None


class GitRepo:
    def __init__(self, io, fnames=None, git_dname=None, models=None):
        self.io = io
        self.root = os.getcwd()
        self.git_repo_error = None
        self.repo = _DummyRepo()
        self._tracked_files = []

    def get_rel_repo_dir(self):
        return "."

    def get_tracked_files(self):
        return list(self._tracked_files)

    def git_ignored_file(self, path):
        return False

    def ignored_file(self, path):
        return False

    def is_dirty(self, path):
        return True

    def path_in_repo(self, path):
        return True

    def get_head_commit_sha(self):
        return ""

    def commit(self, fnames=None, context=None, aider_edits=False, coder=None):
        pass

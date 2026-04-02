class SwitchCoder(Exception):
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.placeholder = kwargs.get("placeholder", None)


class Commands:
    def __init__(self, io, coder):
        self.io = io
        self.coder = coder

    def clone(self):
        return Commands(self.io, self.coder)

    def is_command(self, inp):
        return inp.startswith("/") if inp else False

    def run(self, inp):
        return None

    def cmd_copy_context(self):
        pass

    def cmd_web(self, url, return_content=False):
        return ""

    def cmd_test(self, test_cmd):
        return ""

    def cmd_lint(self, fnames=None):
        pass

    def cmd_commit(self):
        pass

    def cmd_diff(self):
        pass

    def cmd_load(self, path):
        pass

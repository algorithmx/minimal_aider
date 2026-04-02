class Linter:
    def __init__(self, root=None, encoding="utf-8"):
        self.root = root
        self.encoding = encoding

    def set_linter(self, lang, cmd):
        pass

    def lint(self, fnames):
        return []

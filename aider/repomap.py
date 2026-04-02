class RepoMap:
    def __init__(self, map_tokens=1024, root=None, main_model=None, io=None,
                 repo_content_prefix="", verbose=False, max_inp_tokens=0,
                 map_mul_no_files=8, refresh="auto"):
        self.max_map_tokens = map_tokens
        self.root = root
        self.refresh = refresh

    def get_repo_map(self, force=False):
        return ""

    def get_map_files(self):
        return []

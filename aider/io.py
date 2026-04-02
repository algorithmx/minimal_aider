import os
import sys


class InputOutput:
    def __init__(self, pretty=True, yes_always=False, input_history_file=None,
                 chat_history_file=None, input=None, output=None, **kwargs):
        self.pretty = pretty
        self.yes_always = yes_always
        self.input = input
        self.output = output
        self.encoding = kwargs.get("encoding", "utf-8")
        self.chat_history_file = chat_history_file
        self.multiline_mode = False
        self.placeholder = None

    def tool_output(self, msg="", bold=False, log_only=False, strip=True):
        if not log_only:
            print(msg)

    def tool_error(self, msg, strip=True):
        print(msg, file=sys.stderr)

    def tool_warning(self, msg):
        print(msg, file=sys.stderr)

    def user_input(self, msg, log_only=True):
        pass

    def get_input(self, root, rel_fnames, addable_rel_fnames, commands, abs_read_only_fnames=None):
        if self.placeholder:
            msg = self.placeholder
            self.placeholder = None
            return msg
        try:
            return input("> ")
        except EOFError:
            raise KeyboardInterrupt

    def confirm_ask(self, msg, subject=None, **kwargs):
        return True

    def read_text(self, path):
        try:
            with open(path, "r", encoding=self.encoding) as f:
                return f.read()
        except (OSError, FileNotFoundError):
            return None

    def write_text(self, path, content):
        with open(path, "w", encoding=self.encoding) as f:
            f.write(content)

    def add_to_input_history(self, msg):
        pass

    def rule(self):
        pass

    def log_llm_history(self, *args):
        pass

    def ai_output(self, msg):
        pass

    def assistant_output(self, msg, pretty=None):
        print(msg)

    def llm_started(self):
        pass

    def get_assistant_mdstream(self):
        return None

    def read_image(self, path):
        return None


class ConfirmGroup:
    def __init__(self, items=None):
        pass

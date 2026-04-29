"""Extract and execute shell commands from LLM responses."""

from aider.shell_cmd_parser import extract_shell_commands
from aider.bash_executor import BashExecutor


class ShellCommandRunner:
    """Extracts shell commands from LLM responses and executes them with confirmation."""

    def __init__(self, io, root):
        self.io = io
        self.root = root
        self.suggest_shell_commands = True
        self.shell_commands = []

    def run(self, response_content):
        if not self.suggest_shell_commands:
            return ""

        self.shell_commands = extract_shell_commands(response_content)
        if not self.shell_commands:
            return ""

        done = set()
        accumulated = ""
        for command_block in self.shell_commands:
            lines = command_block.strip().splitlines()
            commands = [l.strip() for l in lines if l.strip() and not l.strip().startswith("#")]
            if not commands:
                continue

            command_text = "\n".join(commands)
            if command_text in done:
                continue
            done.add(command_text)

            if not self.io.confirm_ask(
                "Run shell command?" if len(commands) == 1 else "Run shell commands?",
                subject=command_text,
            ):
                continue

            block_output = ""
            executor = BashExecutor(self.io, root=str(self.root), require_confirmation=False)
            for cmd in commands:
                output = executor.execute(cmd)
                if output:
                    block_output += f"{output}\n"

            if block_output.strip() and self.io.confirm_ask(
                "Add command output to chat?"
            ):
                accumulated += block_output

        return accumulated

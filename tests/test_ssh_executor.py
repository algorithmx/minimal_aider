from aider.ssh_executor import SSHConfig, SSHExecutor


class _StubIO:
    def confirm_ask(self, *args, **kwargs):
        return True

    def tool_output(self, *args, **kwargs):
        pass

    def tool_error(self, *args, **kwargs):
        pass

    def log_debug(self, *args, **kwargs):
        pass


def test_build_ssh_command_expands_key_path():
    executor = SSHExecutor(
        _StubIO(),
        SSHConfig(
            host="192.168.100.155",
            user="root",
            port=2222,
            key_file="~/.ssh/id_ed25519",
        ),
        require_confirmation=False,
    )

    command = executor._build_ssh_command("uname -r")

    key_index = command.index("-i") + 1
    assert command[key_index].startswith("/")
    assert command[key_index].endswith("/.ssh/id_ed25519")
"""Compatibility facade for the extracted tool runtime."""

from aider.tool_runtime import ToolRuntime


class ToolProcessor:
    """Compatibility wrapper delegating tool execution to ToolRuntime."""

    def __init__(self, file_manager=None, edit_applier=None, io=None, root=None,
                 runtime=None,
                 workspace_service=None,
                 dry_run=False,
                 bash_enabled=True, bash_auto_confirm=False, bash_timeout=60,
                 ssh_enabled=False, ssh_config=None, ssh_auto_confirm=False,
                 fake_tool_enabled=False, fake_tool_name="inspect_artifact",
                 fake_tool_response=None):
        if runtime is None:
            runtime = ToolRuntime(
                file_manager=file_manager,
                edit_applier=edit_applier,
                io=io,
                root=root,
                workspace_service=workspace_service,
                dry_run=dry_run,
                bash_enabled=bash_enabled,
                bash_auto_confirm=bash_auto_confirm,
                bash_timeout=bash_timeout,
                ssh_enabled=ssh_enabled,
                ssh_config=ssh_config,
                ssh_auto_confirm=ssh_auto_confirm,
                fake_tool_enabled=fake_tool_enabled,
                fake_tool_name=fake_tool_name,
                fake_tool_response=fake_tool_response,
            )
        self.runtime = runtime

    @property
    def num_tool_calls(self):
        return self.runtime.num_tool_calls

    @num_tool_calls.setter
    def num_tool_calls(self, value):
        self.runtime.num_tool_calls = value

    @property
    def max_tool_calls(self):
        return self.runtime.max_tool_calls

    @max_tool_calls.setter
    def max_tool_calls(self, value):
        self.runtime.max_tool_calls = value

    @property
    def mcp_tools(self):
        return self.runtime.mcp_tools

    @mcp_tools.setter
    def mcp_tools(self, value):
        self.runtime.mcp_tools = value

    @property
    def mcp_servers(self):
        return self.runtime.mcp_servers

    @mcp_servers.setter
    def mcp_servers(self, value):
        self.runtime.mcp_servers = value

    @property
    def dry_run(self):
        return self.runtime.dry_run

    @dry_run.setter
    def dry_run(self, value):
        self.runtime.dry_run = value

    @property
    def edit_applier(self):
        return self.runtime.edit_applier

    @property
    def file_manager(self):
        return self.runtime.file_manager

    def get_tool_list(self):
        return self.runtime.get_tool_list()

    def initialize_mcp_tools(self, mcp_servers):
        return self.runtime.initialize_mcp_tools(mcp_servers)

    def process_tool_calls(self, tool_call_response, cur_messages, aider_edited_files):
        return self.runtime.process_tool_calls(tool_call_response, cur_messages, aider_edited_files)

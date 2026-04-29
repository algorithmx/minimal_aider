"""Thin orchestrator for the agentic coding loop.

All domain logic is delegated to injected collaborators:
- FileManager — file tracking, path resolution, content retrieval
- MessageBuilder — system prompts, chat chunk assembly
- AgentRuntime — turn loop, token checking, response state
- ToolRuntime — tool execution (read, edit, bash, ssh, MCP)
- StreamHandler — LLM streaming and response processing
- SlashCommandHandler — /add, /drop, /files, /help commands
- ShellCommandRunner — shell command extraction and execution
"""

import sys
import time

from aider.interfaces import (
    IFileManager,
    IMessageBuilder,
    IStreamHandler,
    ISlashCommandHandler,
)
from aider.prompts import Prompts
from aider.runtime_types import AgentSessionState
from aider.agent_runtime import AgentRuntime


class Coder:
    """Thin orchestrator — all work delegated to collaborators."""

    def __init__(
        self,
        main_model,
        io,
        file_manager: IFileManager,
        message_builder: IMessageBuilder,
        stream_handler: IStreamHandler,
        slash_command_handler: ISlashCommandHandler,
        shell_command_runner=None,
        tool_runtime=None,
        fnames=None,
        allowed_fnames=None,
        read_only_fnames=None,
        stream=True,
        verbose=False,
        cur_messages=None,
        done_messages=None,
        cache_prompts=False,
        ignore_mentions=None,
        mcp_servers=None,
        **kwargs,
    ):
        self.io = io
        self.verbose = verbose
        self.main_model = main_model

        # All collaborators are injected — no hidden instantiation
        self.file_manager = file_manager
        self.message_builder = message_builder
        self.tool_runtime = tool_runtime
        self.stream_handler = stream_handler
        self.slash_command_handler = slash_command_handler
        self.shell_command_runner = shell_command_runner

        if self.tool_runtime is None:
            raise ValueError("tool_runtime is required")

        self.stream = stream and main_model.streaming
        self.add_cache_headers = bool(cache_prompts and self.main_model.cache_control)
        self.mcp_servers = mcp_servers
        self.ignore_mentions = ignore_mentions or set()

        self._state = AgentSessionState(
            cur_messages=list(cur_messages) if cur_messages else [],
            done_messages=list(done_messages) if done_messages else [],
        )
        self.runtime = AgentRuntime(
            state=self._state,
            main_model=self.main_model,
            message_builder=self.message_builder,
            tool_runtime=self.tool_runtime,
            io=self.io,
            stream_handler=self.stream_handler,
            stream=self.stream,
            add_cache_headers=self.add_cache_headers,
            verbose=self.verbose,
        )

        self.last_keyboard_interrupt = None

        # Delegate initial file registration to FileManager
        self.file_manager.initialize_files(fnames, allowed_fnames, read_only_fnames)

        if self.mcp_servers:
            self.initialize_mcp_tools()


    def initialize_mcp_tools(self):
        """Initialize MCP tools."""
        self.tool_runtime.initialize_mcp_tools(self.mcp_servers)


    def run_stream(self, user_message):
        """Run with streaming."""
        self.io.user_input(user_message)
        yield from self.runtime.run_turn(user_message)

    def run(self, with_message=None):
        """Main run loop."""
        try:
            if with_message:
                self.io.user_input(with_message)
                list(self.runtime.run_turn(with_message))
                self._state.move_back()
                return self._state.partial_response_content
            while True:
                try:
                    user_message = self.slash_command_handler.get_input()
                    list(self.runtime.run_turn(user_message))
                    self._state.move_back()
                except KeyboardInterrupt:
                    self.keyboard_interrupt()
        except EOFError:
            return

    def keyboard_interrupt(self):
        """Handle keyboard interrupt."""
        now = time.time()
        thresh = 2

        if self.last_keyboard_interrupt and now - self.last_keyboard_interrupt < thresh:
            self.io.tool_warning(Prompts.get().ui.interrupted)
            sys.exit()

        self.io.tool_warning(Prompts.get().ui.exit_prompt)
        self.last_keyboard_interrupt = now

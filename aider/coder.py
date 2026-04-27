#!/usr/bin/env python
"""
Consolidated Coder class with agentic loop.

Merges functionality from:
- coders/base_coder.py (main Coder class)
- coders/chat_chunks.py (message chunk management)

Removes git dependencies entirely.
"""

import json
import os
import sys
import time
from pathlib import Path
from typing import Optional


from aider.interfaces import (
    IFileManager,
    IMessageBuilder,
    IStreamHandler,
    ISlashCommandHandler,
    ILLMClient,
)
from aider.prompts import Prompts
from aider.runtime_types import AgentSessionState
from aider.agent_runtime import AgentRuntime
from aider.file_manager import FileManager
from aider.message_builder import MessageBuilder, ChatChunks
from aider.tool_processor import ToolProcessor
from aider.exceptions import FileAccessError
from aider.stream_handler import StreamHandler
from aider.slash_command_handler import SlashCommandHandler
from aider.agent_runtime import FinishReasonLength

from aider.shell_cmd_parser import extract_shell_commands
from aider.bash_executor import BashExecutor


class UnknownEditFormat(ValueError):
    def __init__(self, edit_format, valid_formats):
        self.edit_format = edit_format
        self.valid_formats = valid_formats
        p = Prompts.get()
        super().__init__(
            p.errors.unknown_edit_format.format(
                edit_format=edit_format,
                valid_formats=', '.join(valid_formats)
            )
        )


class MissingAPIKeyError(ValueError):
    pass


class Coder:
    """Main Coder class implementing the agentic loop."""

    @classmethod
    def create(
        cls,
        main_model=None,
        edit_format=None,
        io=None,
        from_coder=None,
        summarize_from_coder=True,
        **kwargs,
    ):
        """
        Factory method to create a Coder instance via the DI factory.
        
        Args:
            main_model: The Model instance (required)
            edit_format: Edit format (only "whole" supported)
            io: InputOutput instance (required)
            from_coder: Optional Coder to copy state from
            summarize_from_coder: Whether to summarize when switching formats
            **kwargs: Additional arguments (fnames, root, dry_run, etc.)
            
        Returns:
            New Coder instance with all dependencies injected
        """
        if not main_model:
            from aider.llm_client import Model, DEFAULT_MODEL_NAME

            main_model = Model(DEFAULT_MODEL_NAME)

        if edit_format is None:
            edit_format = main_model.edit_format

        if from_coder:
            use_kwargs = dict(from_coder.original_kwargs)
            done_messages = from_coder.done_messages

            # Note: Summarization disabled in minimal version
            if edit_format != from_coder.edit_format and done_messages and summarize_from_coder:
                p = Prompts.get()
                io.tool_warning(p.errors.summarization_unavailable)

            update = dict(
                fnames=list(from_coder.abs_fnames),
                read_only_fnames=list(from_coder.abs_read_only_fnames),
                done_messages=done_messages,
                cur_messages=from_coder.cur_messages,
                ignore_mentions=from_coder.ignore_mentions,
            )
            use_kwargs.update(update)
            use_kwargs.update(kwargs)
            kwargs = use_kwargs

        # Only support "whole" edit format for simplicity
        if edit_format == "whole":
            from aider.di import create_coder
            res = create_coder(
                main_model=main_model,
                io=io,
                **kwargs
            )
            res.original_kwargs = dict(kwargs)
            return res

        valid_formats = ["whole"]
        raise UnknownEditFormat(edit_format, valid_formats)

    def __init__(
        self,
        main_model,
        io,
        file_manager: IFileManager,
        message_builder: IMessageBuilder,
        stream_handler: IStreamHandler,
        slash_command_handler: ISlashCommandHandler,
        tool_runtime=None,
        tool_processor=None,
        fnames=None,
        allowed_fnames=None,
        read_only_fnames=None,
        stream=True,
        verbose=False,
        cur_messages=None,
        done_messages=None,
        auto_commits=True,
        dirty_commits=True,
        dry_run=False,
        map_tokens=1024,
        use_git=True,  # Ignored, kept for API consistency
        restore_chat_history=False,
        cache_prompts=False,
        num_cache_warming_pings=0,
        ignore_mentions=None,
        total_cost=0.0,
        total_tokens_sent=0,
        total_tokens_received=0,
        mcp_servers=None,
        llm_client: Optional[ILLMClient] = None,
            fake_tool_enabled=False,
            fake_tool_name="inspect_artifact",
            fake_tool_response=None,
    ):
        """
        Initialize Coder with all dependencies injected.
        
        All collaborator dependencies must be provided. Use Coder.create()
        or the di factory function to properly wire dependencies.
        
        Args:
            main_model: The Model instance for LLM interactions
            io: InputOutput instance for user interaction
            file_manager: IFileManager implementation for file operations
            message_builder: IMessageBuilder implementation for message formatting
            tool_runtime: Tool runtime implementation for tool execution
            stream_handler: IStreamHandler implementation for streaming
            slash_command_handler: ISlashCommandHandler implementation for commands
            llm_client: Optional ILLMClient for dependency injection
            ... (other parameters)
        """
        self.io = io
        self.verbose = verbose
        self.main_model = main_model
        self._llm_client = llm_client

        # All collaborators are injected - no hidden instantiation
        self.file_manager = file_manager
        self.message_builder = message_builder
        if tool_runtime is None and tool_processor is not None:
            tool_runtime = getattr(tool_processor, "runtime", tool_processor)
        self.tool_runtime = tool_runtime
        self.stream_handler = stream_handler
        self.slash_command_handler = slash_command_handler
        self.tool_processor = tool_processor

        if self.tool_runtime is None:
            raise ValueError("tool_runtime or tool_processor is required")

        self.stream = stream and main_model.streaming

        self.add_cache_headers = False
        if cache_prompts and self.main_model.cache_control:
            self.add_cache_headers = True

        self._dry_run = dry_run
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
            stream=self.stream,
            add_cache_headers=self.add_cache_headers,
        )

        # Initialize per-instance mutable state
        self.functions = None
        self.last_keyboard_interrupt = None

        self.suggest_shell_commands = True
        self.shell_commands = []

        # Process allowed_fnames (files specified on CLI - allowed but not auto-added to context)
        all_allowed = (fnames or []) + (allowed_fnames or [])
        for fname in all_allowed:
            try:
                abs_fname = self.file_manager.abs_root_path(fname)
            except FileAccessError as e:
                self.io.tool_warning(str(e))
                continue

            fname = Path(abs_fname)
            if not fname.exists():
                from aider.utils import touch_file

                if touch_file(fname):
                    self.io.file_created(fname)
                else:
                    p = Prompts.get()
                    self.io.tool_warning(p.errors.cannot_create.format(fname=fname))
                    continue

            if not fname.is_file():
                p = Prompts.get()
                self.io.tool_warning(p.errors.skipping_not_file.format(fname=fname))
                continue

            self.file_manager.allowed_fnames.add(str(fname.resolve()))

        # Show files available from CLI
        if self.file_manager.allowed_fnames:
            self.io.files_allowed(len(self.file_manager.allowed_fnames))

        # Add read-only files
        if read_only_fnames:
            for fname in read_only_fnames:
                try:
                    abs_fname = self.file_manager.abs_root_path(fname)
                except FileAccessError as e:
                    self.io.tool_warning(str(e))
                    continue
                if os.path.exists(abs_fname):
                    self.file_manager.abs_read_only_fnames.add(abs_fname)
                else:
                    p = Prompts.get()
                    self.io.tool_warning(p.errors.read_only_not_exist.format(fname=fname))

        # Initialize MCP tools
        if self.mcp_servers:
            self.initialize_mcp_tools()

        # Validate functions jsonschema
        if self.functions:
            from jsonschema import Draft7Validator

            for function in self.functions:
                Draft7Validator.check_schema(function)

            if self.verbose:
                p = Prompts.get()
                self.io.tool_output(p.ui.json_schema_title)
                self.io.tool_output(json.dumps(self.functions, indent=4))

    @property
    def dry_run(self):
        return self._dry_run

    @dry_run.setter
    def dry_run(self, value):
        self._dry_run = value

    @property
    def num_tool_calls(self):
        return self.tool_runtime.num_tool_calls

    @num_tool_calls.setter
    def num_tool_calls(self, value):
        self.tool_runtime.num_tool_calls = value

    @property
    def max_tool_calls(self):
        return self.tool_runtime.max_tool_calls

    @max_tool_calls.setter
    def max_tool_calls(self, value):
        self.tool_runtime.max_tool_calls = value

    @property
    def mcp_tools(self):
        return self.tool_runtime.mcp_tools

    @mcp_tools.setter
    def mcp_tools(self, value):
        self.tool_runtime.mcp_tools = value

    @property
    def state(self):
        return self._state

    @property
    def cur_messages(self):
        return self._state.cur_messages

    @cur_messages.setter
    def cur_messages(self, value):
        self._state.cur_messages = value

    @property
    def done_messages(self):
        return self._state.done_messages

    @done_messages.setter
    def done_messages(self, value):
        self._state.done_messages = value

    @property
    def partial_response_content(self):
        return self._state.partial_response_content

    @partial_response_content.setter
    def partial_response_content(self, value):
        self._state.partial_response_content = value

    @property
    def partial_response_tool_call(self):
        return self._state.partial_response_tool_call

    @partial_response_tool_call.setter
    def partial_response_tool_call(self, value):
        self._state.partial_response_tool_call = value

    @property
    def multi_response_content(self):
        return self._state.multi_response_content

    @multi_response_content.setter
    def multi_response_content(self, value):
        self._state.multi_response_content = value

    @property
    def aider_edited_files(self):
        return self._state.aider_edited_files

    @aider_edited_files.setter
    def aider_edited_files(self, value):
        self._state.aider_edited_files = value

    # --- Property delegations for backward compatibility during refactoring ---
    # These delegate to FileManager so existing tests and code keep working.

    @property
    def root(self):
        return self.file_manager.root

    @root.setter
    def root(self, value):
        self.file_manager.root = value

    @property
    def abs_fnames(self):
        return self.file_manager.abs_fnames

    @abs_fnames.setter
    def abs_fnames(self, value):
        self.file_manager.abs_fnames = value

    @property
    def abs_read_only_fnames(self):
        return self.file_manager.abs_read_only_fnames

    @abs_read_only_fnames.setter
    def abs_read_only_fnames(self, value):
        self.file_manager.abs_read_only_fnames = value

    @property
    def allowed_fnames(self):
        return self.file_manager.allowed_fnames

    @allowed_fnames.setter
    def allowed_fnames(self, value):
        self.file_manager.allowed_fnames = value

    @property
    def fence(self):
        return self.file_manager.fence

    @fence.setter
    def fence(self, value):
        self.file_manager.fence = value

    @property
    def fences(self):
        return self.file_manager.fences

    @fences.setter
    def fences(self, value):
        self.file_manager.fences = value

    @property
    def backup_manager(self):
        """Backward compatibility: delegate to edit_applier's backup_manager."""
        return self.tool_runtime.edit_applier.backup_manager

    # --- Delegating methods to FileManager ---

    def abs_root_path(self, path):
        return self.file_manager.abs_root_path(path)

    def get_rel_fname(self, fname):
        return self.file_manager.get_rel_fname(fname)

    def get_abs_fnames_content(self):
        return self.file_manager.get_abs_fnames_content()

    def choose_fence(self):
        return self.file_manager.choose_fence()

    def get_files_content(self, fnames=None):
        return self.file_manager.get_files_content(fnames)

    def get_read_only_files_content(self):
        return self.file_manager.get_read_only_files_content()

    def get_images_message(self, fnames):
        return self.file_manager.get_images_message(fnames, self.main_model)

    def get_inchat_relative_files(self):
        return self.file_manager.get_inchat_relative_files()

    def get_all_relative_files(self):
        return self.file_manager.get_all_relative_files()

    def get_all_abs_files(self):
        return self.file_manager.get_all_abs_files()

    def get_readonly_files_messages(self):
        """Get messages for read-only files."""
        return self.message_builder.get_readonly_files_messages(self.main_model)

    def get_chat_files_messages(self):
        """Get messages for chat files - shows available files and active context."""
        return self.message_builder.get_chat_files_messages(self.main_model)

    def format_chat_chunks(self):
        """Format messages into chunks."""
        return self.message_builder.format_chat_chunks(
            self.main_model, self.done_messages, self.cur_messages
        )

    def format_messages(self):
        """Format all messages for the LLM."""
        return self.runtime.format_messages()

    def check_tokens(self, messages):
        """Check if messages fit within token limits."""
        input_tokens = self.main_model.token_count(messages)
        max_input_tokens = self.main_model.info.get("max_input_tokens") or 0

        if max_input_tokens and input_tokens >= max_input_tokens:
            p = Prompts.get()
            self.io.tool_error(
                p.ui.token_limit_exceeded.format(
                    input_tokens=input_tokens,
                    max_input_tokens=max_input_tokens,
                    model_name=self.main_model.name
                )
            )
            self.io.tool_output(p.ui.to_reduce_chat)
            self.io.tool_output(p.ui.reduce_drop)
            self.io.tool_output(p.ui.reduce_clear)
            self.io.tool_output(p.ui.reduce_smaller)

            if not self.io.confirm_ask(Prompts.get().messages.try_proceed):
                return False
        return True

    def send_message(self, inp):
        """Main message sending logic (the agentic loop)."""
        yield from self.runtime.run_turn(self, inp)

    def process_tool_calls(self, tool_call_response):
        """Process tool calls via ToolProcessor."""
        return self.runtime.process_tool_calls(tool_call_response)

    def initialize_mcp_tools(self):
        """Initialize MCP tools via ToolProcessor."""
        self.tool_runtime.initialize_mcp_tools(self.mcp_servers)
        # Sync mcp_tools back for backward compatibility
        self.mcp_tools = self.tool_runtime.mcp_tools

    def get_tool_list(self):
        """Get tool list via ToolProcessor."""
        return self.runtime.get_tool_list()

    def show_exhausted_error(self):
        """Show error when token limit is exhausted."""
        output_tokens = 0
        if self.partial_response_content:
            output_tokens = self.main_model.token_count(self.partial_response_content)
        max_output_tokens = self.main_model.info.get("max_output_tokens") or 0

        input_tokens = self.main_model.token_count(self.format_messages().all_messages())
        max_input_tokens = self.main_model.info.get("max_input_tokens") or 0

        total_tokens = input_tokens + output_tokens

        p = Prompts.get()
        res = ["", p.errors.token_limit_title.format(model_name=self.main_model.name), ""]
        res.append(p.errors.input_tokens.format(input_tokens=input_tokens, max_input_tokens=max_input_tokens))
        res.append(p.errors.output_tokens.format(output_tokens=output_tokens, max_output_tokens=max_output_tokens))
        res.append(p.errors.total_tokens.format(total_tokens=total_tokens, max_input_tokens=max_input_tokens))
        res.append("")
        res.append(p.errors.reduce_tokens_title)
        res.append(p.errors.reduce_tokens_drop)
        res.append(p.errors.reduce_tokens_clear)
        res.append(p.errors.reduce_tokens_split)

        self.io.tool_error("\n".join(res))

    def add_assistant_reply_to_cur_messages(self):
        """Add assistant reply to current messages."""
        self.runtime.append_assistant_reply()

    def move_back_cur_messages(self, message):
        """Move current messages to done messages."""
        self.done_messages += self.cur_messages

        if message:
            p = Prompts.get()
            self.done_messages += [
                dict(role="user", content=message),
                dict(role="assistant", content=p.files.ok_reply),
            ]
        self.cur_messages = []

    def get_multi_response_content_in_progress(self, final=False):
        """Get accumulated response content."""
        return self.runtime.get_multi_response_content_in_progress(final)

    def send(self, messages, model=None, functions=None):
        """Send messages to LLM and stream response."""
        yield from self.stream_handler.send(self, messages, model, functions)

    def show_send_output_stream(self, completion):
        """Stream output from LLM with support for thinking content."""
        yield from self.stream_handler.show_send_output_stream(self, completion)

    def show_send_output(self, completion):
        """Handle non-streaming output."""
        self.stream_handler.show_send_output(self, completion)

    def run_stream(self, user_message):
        """Run with streaming."""
        self.io.user_input(user_message)
        yield from self.send_message(user_message)

    def run(self, with_message=None, preproc=True):
        """Main run loop."""
        try:
            if with_message:
                self.io.user_input(with_message)
                list(self.send_message(with_message))
                return self.partial_response_content
            while True:
                try:
                    user_message = self.get_input()
                    list(self.send_message(user_message))
                except KeyboardInterrupt:
                    self.keyboard_interrupt()
        except EOFError:
            return

    def get_input(self):
        """Get input from user with slash command support."""
        return self.slash_command_handler.get_input(self)

    def _handle_slash_command(self, cmd):
        """Handle slash commands. Returns message to send, or None to continue."""
        return self.slash_command_handler.handle_slash_command(self, cmd)

    # Backward-compatible delegating methods for slash commands
    def _cmd_add(self, filepath):
        return self.slash_command_handler._cmd_add(self, filepath)

    def _cmd_drop(self, filepath):
        return self.slash_command_handler._cmd_drop(self, filepath)

    def _cmd_files(self):
        return self.slash_command_handler._cmd_files()

    def _cmd_help(self):
        return self.slash_command_handler._cmd_help()

    def run_shell_commands(self):
        """Extract and execute shell commands suggested in the LLM response."""
        if not self.suggest_shell_commands:
            return ""

        self.shell_commands = extract_shell_commands(self.partial_response_content)
        if not self.shell_commands:
            return ""

        done = set()
        accumulated = ""
        for command_block in self.shell_commands:
            # Filter comment lines, keep non-empty commands
            lines = command_block.strip().splitlines()
            commands = [l.strip() for l in lines if l.strip() and not l.strip().startswith("#")]
            if not commands:
                continue

            command_text = "\n".join(commands)
            if command_text in done:
                continue
            done.add(command_text)

            # Confirm execution
            if not self.io.confirm_ask(
                "Run shell command?" if len(commands) == 1 else "Run shell commands?",
                subject=command_text,
            ):
                continue

            # Execute each command in the block
            block_output = ""
            executor = BashExecutor(self.io, root=str(self.root), require_confirmation=False)
            for cmd in commands:
                output = executor.execute(cmd)
                if output:
                    block_output += f"{output}\n"

            # Ask to add output to chat
            if block_output.strip() and self.io.confirm_ask(
                "Add command output to chat?"
            ):
                accumulated += block_output

        return accumulated

    def keyboard_interrupt(self):
        """Handle keyboard interrupt."""
        now = time.time()
        thresh = 2

        if self.last_keyboard_interrupt and now - self.last_keyboard_interrupt < thresh:
            self.io.tool_warning(Prompts.get().ui.interrupted)
            sys.exit()

        self.io.tool_warning(Prompts.get().ui.exit_prompt)
        self.last_keyboard_interrupt = now

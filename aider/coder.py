#!/usr/bin/env python
"""
Consolidated Coder class with agentic loop.

Merges functionality from:
- coders/base_coder.py (main Coder class)
- coders/chat_chunks.py (message chunk management)

Removes git dependencies entirely.
"""

import asyncio
import base64
import hashlib
import json
import mimetypes
import os
import re
import sys
import threading
import time
import traceback
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List

try:
    from mcp import ClientSession
    from mcp._version import __version__ as mcp_version

    HAS_MCP = True
except ImportError:
    HAS_MCP = False

from aider import __version__
from aider.prompts import Prompts
from aider.llm_client import (
    RETRY_TIMEOUT,
    AnthropicExceptions,
    build_tool_call_from_chunks,
    convert_messages,
    convert_tools,
    remove_reasoning_content,
)
from aider.io import ConfirmGroup
from aider.utils import debug_print, format_content, format_tokens, is_debug_mode, is_image_file
from aider.backup import BackupManager
from aider.edit_applier import EditApplier
from aider.file_manager import FileManager, all_fences
from aider.linter import Linter
from aider.message_builder import MessageBuilder, ChatChunks
from aider.tools import FILE_EDITING_TOOLS, ToolExecutor
from aider.tool_processor import ToolProcessor

from aider.dump import dump  # noqa: F401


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


class FinishReasonLength(Exception):
    pass


class Coder:
    """Main Coder class implementing the agentic loop."""

    # Class-level defaults (these will be shadowed by instance attributes in __init__)
    last_aider_commit_hash = None
    functions = None
    num_exhausted_context_windows = 0
    num_malformed_responses = 0
    last_keyboard_interrupt = None
    num_reflections = 0
    max_reflections = 3
    num_tool_calls_default = 0
    max_tool_calls_default = 25
    edit_format = None
    yield_stream = False
    temperature = None
    message_cost = 0.0
    add_cache_headers = False
    cache_warming_thread = None
    num_cache_warming_pings = 0
    ignore_mentions = None
    chat_language = None
    mcp_servers = None

    @classmethod
    def create(
        self,
        main_model=None,
        edit_format=None,
        io=None,
        from_coder=None,
        summarize_from_coder=True,
        **kwargs,
    ):
        """Factory method to create a Coder instance."""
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
                total_cost=from_coder.total_cost,
                ignore_mentions=from_coder.ignore_mentions,
                total_tokens_sent=from_coder.total_tokens_sent,
                total_tokens_received=from_coder.total_tokens_received,
            )
            use_kwargs.update(update)
            use_kwargs.update(kwargs)
            kwargs = use_kwargs

        # Only support "whole" edit format for simplicity
        if edit_format == "whole":
            res = Coder(main_model, io, **kwargs)
            res.original_kwargs = dict(kwargs)
            return res

        valid_formats = ["whole"]
        raise UnknownEditFormat(edit_format, valid_formats)

    def __init__(
        self,
        main_model,
        io,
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
        use_git=True,  # Kept for API compatibility, ignored
        restore_chat_history=False,
        cache_prompts=False,
        num_cache_warming_pings=0,
        ignore_mentions=None,
        total_cost=0.0,
        total_tokens_sent=0,
        total_tokens_received=0,
        mcp_servers=None,
    ):
        self.io = io
        self.verbose = verbose
        self.main_model = main_model

        # Initialize FileManager collaborator
        # Set file_manager BEFORE root so so `root` property setter delegates to file_manager.
        self.file_manager = FileManager(os.getcwd(), self.io)
        self.root = os.getcwd()  # delegates to file_manager.root via property

        # Initialize EditApplier collaborator
        self.edit_applier = EditApplier(self.file_manager, self.io, dry_run)

        # Initialize MessageBuilder collaborator
        self.message_builder = MessageBuilder(self.file_manager)

        # Initialize ToolProcessor collaborator
        self.tool_processor = ToolProcessor(
            self.file_manager, self.edit_applier, self.io, self.root, dry_run
        )

        self.stream = stream and main_model.streaming

        if cache_prompts and self.main_model.cache_control:
            self.add_cache_headers = True

        self.total_cost = total_cost
        self.total_tokens_sent = total_tokens_sent
        self.total_tokens_received = total_tokens_received
        self.message_tokens_sent = 0
        self.message_tokens_received = 0

        self._dry_run = dry_run
        # Keep edit_applier in sync
        self.edit_applier.dry_run = dry_run

        self.num_cache_warming_pings = num_cache_warming_pings
        self.mcp_servers = mcp_servers

        self.ignore_mentions = ignore_mentions or set()

        if cur_messages:
            self.cur_messages = cur_messages
        else:
            self.cur_messages = []

        if done_messages:
            self.done_messages = done_messages
        else:
            self.done_messages = []

        # Initialize per-instance mutable state
        self.aider_edited_files = set()
        self.partial_response_content = ""
        self.partial_response_tool_call = []
        self.multi_response_content = ""

        # Process allowed_fnames (files specified on CLI - allowed but not auto-added to context)
        all_allowed = (fnames or []) + (allowed_fnames or [])
        for fname in all_allowed:
            fname = Path(fname)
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

            fname = str(fname.resolve())
            self.file_manager.allowed_fnames.add(fname)

        # Show files available from CLI
        if self.file_manager.allowed_fnames:
            self.io.files_allowed(len(self.file_manager.allowed_fnames))

        # Add read-only files
        if read_only_fnames:
            for fname in read_only_fnames:
                abs_fname = self.file_manager.abs_root_path(fname)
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
        self.edit_applier.dry_run = value

    @property
    def num_tool_calls(self):
        return self.tool_processor.num_tool_calls

    @num_tool_calls.setter
    def num_tool_calls(self, value):
        self.tool_processor.num_tool_calls = value

    @property
    def max_tool_calls(self):
        return self.tool_processor.max_tool_calls

    @max_tool_calls.setter
    def max_tool_calls(self, value):
        self.tool_processor.max_tool_calls = value

    @property
    def mcp_tools(self):
        return self.tool_processor.mcp_tools

    @mcp_tools.setter
    def mcp_tools(self, value):
        self.tool_processor.mcp_tools = value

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

    def get_addable_relative_files(self):
        return self.file_manager.get_addable_relative_files()

    def get_all_relative_files(self):
        return self.file_manager.get_all_relative_files()

    def get_all_abs_files(self):
        return self.file_manager.get_all_abs_files()

    @property
    def backup_manager(self):
        return self.edit_applier.backup_manager

    @backup_manager.setter
    def backup_manager(self, value):
        self.edit_applier.backup_manager = value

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
        return self.message_builder.format_messages(
            self.main_model, self.done_messages, self.cur_messages,
            add_cache_headers=self.add_cache_headers,
        )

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
        self.cur_messages += [dict(role="user", content=inp)]

        # Main agentic loop - continues until no more tool calls
        loop_iteration = 0
        while True:
            loop_iteration += 1
            chunks = self.format_messages()
            messages = chunks.all_messages()
            


            if not self.check_tokens(messages):
                return

            if self.verbose:
                from aider.utils import show_messages

                show_messages(messages)

            self.multi_response_content = ""

            retry_delay = 0.125
            api_ex = AnthropicExceptions()
            exhausted = False
            interrupted = False

            try:
                while True:
                    try:
                        yield from self.send(messages)
                        break
                    except api_ex.exceptions_tuple() as err:
                        ex_info = api_ex.get_ex_info(err)

                        if ex_info.name == "ContextWindowExceededError":
                            exhausted = True
                            break

                        should_retry = ex_info.retry
                        if should_retry:
                            retry_delay *= 2
                            if retry_delay > RETRY_TIMEOUT:
                                should_retry = False

                        if not should_retry:
                            self.io.tool_error(str(err))
                            if ex_info.description:
                                self.io.tool_error(ex_info.description)
                            break

                        self.io.tool_error(str(err))
                        if ex_info.description:
                            self.io.tool_warning(ex_info.description)
                        p = Prompts.get()
                        self.io.tool_output(p.ui.retrying_in.format(delay=retry_delay))
                        time.sleep(retry_delay)
                        continue

                    except KeyboardInterrupt:
                        interrupted = True
                        break

                    except FinishReasonLength:
                        # Output limit hit
                        if not self.main_model.info.get("supports_assistant_prefill"):
                            exhausted = True
                            break

                        self.multi_response_content = self.get_multi_response_content_in_progress()

                        if messages[-1]["role"] == "assistant":
                            messages[-1]["content"] = self.multi_response_content
                        else:
                            p = Prompts.get()
                            messages.append(
                                dict(role="assistant", content=self.multi_response_content, prefix=True)
                            )

                    except Exception as err:
                        lines = traceback.format_exception(type(err), err, err.__traceback__)
                        self.io.tool_warning("".join(lines))
                        self.io.tool_error(str(err))
                        return
            finally:
                self.partial_response_content = self.get_multi_response_content_in_progress(True)
                self.multi_response_content = ""

            self.io.tool_output()
            self.add_assistant_reply_to_cur_messages()

            if exhausted:
                self.show_exhausted_error()
                self.num_exhausted_context_windows += 1
                return

            if interrupted:
                p = Prompts.get()
                if self.cur_messages and self.cur_messages[-1]["role"] == "user":
                    self.cur_messages[-1]["content"] += "\n" + p.messages.keyboard_interrupt
                else:
                    self.cur_messages += [dict(role="user", content=p.messages.keyboard_interrupt)]
                self.cur_messages += [
                    dict(role="assistant", content=p.messages.interrupted_reply)
                ]
                return

            # Process tool calls
            tool_call_response = build_tool_call_from_chunks(self.partial_response_tool_call)
            

            
            # Check tool call limit before processing
            # Note: process_tool_calls increments num_tool_calls internally
            if self.num_tool_calls >= self.max_tool_calls:
                p = Prompts.get()
                self.io.tool_warning(p.errors.max_tool_calls.format(max=self.max_tool_calls))
                self.num_tool_calls = 0

                break  # Exit the tool call loop
            elif self.process_tool_calls(tool_call_response):
                # process_tool_calls already incremented num_tool_calls
                # Continue the conversation after tool calls - loop back

                continue
            else:
                # Check if we had tool calls before resetting
                had_tool_calls = self.num_tool_calls > 0
                self.num_tool_calls = 0
                
                # Check if LLM wants to continue but didn't send tool calls
                content_lower = (self.partial_response_content or "").lower()
                wants_to_continue = any(phrase in content_lower for phrase in [
                    "let me read", "let me check", "i'll read", "i will read",
                    "need to read", "should read", "continue reading",
                    "few more", "more files", "next file", "also read"
                ])
                
                if wants_to_continue and had_tool_calls:
    
                    self.cur_messages.append({
                        "role": "user",
                        "content": Prompts.get().messages.go_ahead_read
                    })
                    continue
                


            # No tool calls to process, exit the loop
            break

        # Apply updates (fallback for text-based SEARCH/REPLACE)
        edited = self.apply_updates()

        if edited:
            self.aider_edited_files.update(edited)
            self.move_back_cur_messages(Prompts.get().messages.updated_files)
        else:
            # No edits applied - check if response contained attempted edits
            if "<<<<<<< SEARCH" in self.partial_response_content:
                p = Prompts.get()
                self.io.tool_warning(p.errors.search_replace_not_applied)
                self.io.tool_warning(p.errors.search_replace_no_match)

    def process_tool_calls(self, tool_call_response):
        """Process tool calls via ToolProcessor."""
        return self.tool_processor.process_tool_calls(
            tool_call_response, self.cur_messages, self.aider_edited_files
        )

    def initialize_mcp_tools(self):
        """Initialize MCP tools via ToolProcessor."""
        self.tool_processor.initialize_mcp_tools(self.mcp_servers)
        # Sync mcp_tools back for backward compatibility
        self.mcp_tools = self.tool_processor.mcp_tools

    def get_tool_list(self):
        """Get tool list via ToolProcessor."""
        return self.tool_processor.get_tool_list()

    def apply_tool_calls(self, tool_calls):
        """Apply file editing tool calls via ToolProcessor."""
        return self.tool_processor.apply_tool_calls(tool_calls)

    def apply_updates(self):
        """
        Apply file updates from LLM response using SEARCH/REPLACE blocks.
        Delegates to EditApplier collaborator.

        Returns:
            Set of edited file paths
        """
        edited = self.edit_applier.apply_updates(
            self.partial_response_content, self.fence
        )
        # Sync last_edited_files for Coder-level tracking
        self.last_edited_files = edited
        return edited
    
    def _report_failed_edits(self, failed, passed):
        """Report failed edits - delegates to EditApplier."""
        self.edit_applier._report_failed_edits(failed, passed, self.fence)

    def _lint_edited_files(self, edited):
        """Lint edited files - delegates to EditApplier."""
        self.edit_applier._lint_edited_files(edited)
    
    def _lint_edited_files(self, edited):
        """Lint edited files and report errors."""
        if not hasattr(self, 'linter'):
            self.linter = Linter(self.io)
        
        for filepath in edited:
            is_valid, errors = self.linter.lint(filepath)
            if not is_valid:
                rel_path = self.get_rel_fname(filepath)
                self.io.tool_warning(f"\nLint errors in {rel_path}:")
                for error in errors:
                    self.io.tool_warning(f"  Line {error.line}: {error.message}")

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
        # Add message even if content is empty (None or "") to maintain conversation flow
        content = self.partial_response_content
        if content is None:
            content = ""

        self.cur_messages += [
            dict(role="assistant", content=content)
        ]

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
        return self.multi_response_content

    def send(self, messages, model=None, functions=None):
        """Send messages to LLM and stream response."""
        if not model:
            model = self.main_model

        self.partial_response_content = ""
        self.partial_response_tool_call = []

        self.io.log_llm_history("TO LLM", str(messages))

        completion = None

        try:
            tool_list = self.get_tool_list()

            hash_object, completion = model.send_completion(
                messages,
                functions,
                self.stream,
                self.temperature,
                tools=tool_list,
            )

            if self.stream:
                yield from self.show_send_output_stream(completion)
            else:
                self.show_send_output(completion)

        except AnthropicExceptions().exceptions_tuple():
            raise
        except KeyboardInterrupt as kbi:
            raise kbi
        finally:
            self.io.log_llm_history(
                "LLM RESPONSE",
                format_content("ASSISTANT", self.partial_response_content),
            )

            if self.partial_response_content:
                self.io.ai_output(self.partial_response_content)

    def show_send_output_stream(self, completion):
        """Stream output from LLM with support for thinking content."""
        in_thinking = False
        
        for chunk in completion:
            if chunk.choices:
                delta = chunk.choices[0].delta
                finish_reason = chunk.choices[0].finish_reason

                # Handle thinking/reasoning content (hidden from output)
                if hasattr(delta, 'reasoning_content') and delta.reasoning_content:
                    if not in_thinking:
                        in_thinking = True
                    # Skip printing reasoning_content

                if delta.content:
                    if in_thinking:
                        in_thinking = False
                    self.multi_response_content += delta.content
                    self.partial_response_content = self.multi_response_content
                    print(delta.content, end="", flush=True)

                if delta.tool_calls:
                    self.partial_response_tool_call.append(chunk)

                if finish_reason:
                    print()  # New line after streaming
                    return

            yield chunk

    def show_send_output(self, completion):
        """Handle non-streaming output."""
        if completion.choices:
            message = completion.choices[0].message
            if message.content:
                self.partial_response_content = message.content
                print(message.content)
            if message.tool_calls:
                # Convert AdapterToolCall objects to dicts for build_tool_call_from_chunks
                tool_call_dicts = []
                for i, tc in enumerate(message.tool_calls):
                    tool_call_dicts.append({
                        "index": i,
                        "id": tc.id,
                        "type": tc.type,
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        }
                    })
                self.partial_response_tool_call = [
                    AdapterStreamChunk(
                        choices=[
                            AdapterStreamChoice(
                                delta=AdapterDelta(tool_calls=tool_call_dicts)
                            )
                        ]
                    )
                ]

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
        while True:
            # Convert absolute paths to relative for display
            rel_fnames = [self.get_rel_fname(f) for f in sorted(self.abs_fnames)]
            rel_read_only = [self.get_rel_fname(f) for f in sorted(self.abs_read_only_fnames)]

            inp = self.io.get_input(
                self.root,
                rel_fnames,
                [],  # No addable files without git
                None,  # No commands
                rel_read_only,
            )
            
            # Handle slash commands
            if inp.startswith('/'):
                result = self._handle_slash_command(inp)
                if result is not None:
                    return result
                # If result is None, continue the loop to get more input
            else:
                return inp
    
    def _handle_slash_command(self, cmd):
        """Handle slash commands. Returns message to send, or None to continue."""
        parts = cmd.strip().split(maxsplit=1)
        if not parts:
            return None
        
        command = parts[0].lower()
        arg = parts[1] if len(parts) > 1 else ""
        
        if command in ('/quit', '/exit', '/bye'):
            raise EOFError(Prompts.get().messages.keyboard_interrupt)
        
        elif command == '/add':
            if not arg:
                self.io.tool_warning(Prompts.get().errors.cmd_usage_add)
                return None
            return self._cmd_add(arg)
        
        elif command == '/drop':
            if not arg:
                self.io.tool_warning(Prompts.get().errors.cmd_usage_drop)
                return None
            return self._cmd_drop(arg)
        
        elif command == '/files' or command == '/ls':
            return self._cmd_files()
        
        elif command == '/help':
            return self._cmd_help()
        
        else:
            p = Prompts.get()
            self.io.tool_warning(p.errors.unknown_command.format(command=command))
            self.io.tool_output(p.errors.type_help)
            return None
    
    def _cmd_add(self, filepath):
        """Add a file to the active context."""
        abs_path = self.abs_root_path(filepath)
        
        if abs_path in self.abs_fnames:
            self.io.info(f"'{filepath}' is already in the conversation context.")
            return None
        
        if abs_path not in self.allowed_fnames:
            # Check if file exists and is readable
            p = Prompts.get()
            if not Path(abs_path).exists():
                self.io.tool_warning(p.errors.file_not_exist.format(path=filepath))
                return None
            if not Path(abs_path).is_file():
                self.io.tool_warning(p.errors.not_a_file.format(path=filepath))
                return None
            # Add to allowed files
            self.allowed_fnames.add(abs_path)
        
        # Add to active context
        self.abs_fnames.add(abs_path)
        
        # Read file content
        content = self.io.read_text(abs_path)
        if content is None:
            p = Prompts.get()
            self.io.tool_warning(p.errors.cannot_read.format(path=filepath))
            return None
        
        rel_path = self.get_rel_fname(abs_path)
        self.io.file_added(rel_path)
        
        # Return a message that will add the file content to the conversation
        p = Prompts.get()
        return p.messages.cmd_add_result.format(path=rel_path, content=content)
    
    def _cmd_drop(self, filepath):
        """Remove a file from the active context."""
        abs_path = self.abs_root_path(filepath)
        
        if abs_path not in self.abs_fnames:
            self.io.tool_warning(f"'{filepath}' is not in the conversation context.")
            return None
        
        self.abs_fnames.discard(abs_path)
        rel_path = self.get_rel_fname(abs_path)
        self.io.file_dropped(rel_path)
        
        p = Prompts.get()
        return p.messages.cmd_drop_result.format(path=rel_path)
    
    def _cmd_files(self):
        """List all allowed and active files."""
        p = Prompts.get()
        lines = [p.ui.file_status_title]
        lines.append(p.ui.file_status_separator)
        
        if self.allowed_fnames:
            lines.append(p.ui.allowed_files)
            for f in sorted(self.allowed_fnames):
                rel = self.get_rel_fname(f)
                status = "[active]" if f in self.abs_fnames else ""
                lines.append(f"  - {rel} {status}")
        else:
            lines.append("\nNo allowed files.")
        
        if self.abs_fnames:
            lines.append(p.ui.active_in_context)
            for f in sorted(self.abs_fnames):
                lines.append(f"  - {self.get_rel_fname(f)}")
        else:
            lines.append(p.ui.no_active_files)
        
        lines.append("")
        self.io.tool_output("\n".join(lines))
        return None
    
    def _cmd_help(self):
        """Show help message."""
        self.io.tool_output(Prompts.get().help.text)
        return None

    def keyboard_interrupt(self):
        """Handle keyboard interrupt."""
        now = time.time()
        thresh = 2

        if self.last_keyboard_interrupt and now - self.last_keyboard_interrupt < thresh:
            self.io.tool_warning(Prompts.get().ui.interrupted)
            sys.exit()

        self.io.tool_warning(Prompts.get().ui.exit_prompt)
        self.last_keyboard_interrupt = now

    def get_inchat_relative_files(self):
        """Get relative paths of files in chat."""
        return [self.get_rel_fname(fname) for fname in self.abs_fnames]

    def get_addable_relative_files(self):
        """Get files that can be added (none without git)."""
        return []

    def get_all_relative_files(self):
        """Get all known files."""
        return self.get_inchat_relative_files()

    def get_all_abs_files(self):
        """Get all absolute file paths."""
        return set(self.abs_fnames)


# Need these for type hints in show_send_output
from aider.llm_client import (  # noqa: E402
    AdapterDelta,
    AdapterStreamChunk,
    AdapterStreamChoice,
)

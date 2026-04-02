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

from aider import __version__, prompts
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
from aider.linter import Linter
from aider.tools import FILE_EDITING_TOOLS, ToolExecutor

from aider.dump import dump  # noqa: F401


@dataclass
class ChatChunks:
    """Message chunk management."""

    system: List = field(default_factory=list)
    examples: List = field(default_factory=list)
    done: List = field(default_factory=list)
    repo: List = field(default_factory=list)
    readonly_files: List = field(default_factory=list)
    chat_files: List = field(default_factory=list)
    cur: List = field(default_factory=list)
    reminder: List = field(default_factory=list)

    def all_messages(self):
        return (
            self.system
            + self.examples
            + self.readonly_files
            + self.repo
            + self.done
            + self.chat_files
            + self.cur
            + self.reminder
        )

    def add_cache_control_headers(self):
        pass

    def cacheable_messages(self):
        return self.all_messages()


class UnknownEditFormat(ValueError):
    def __init__(self, edit_format, valid_formats):
        self.edit_format = edit_format
        self.valid_formats = valid_formats
        super().__init__(
            f"Unknown edit format {edit_format}. Valid formats are: {', '.join(valid_formats)}"
        )


class MissingAPIKeyError(ValueError):
    pass


class FinishReasonLength(Exception):
    pass


def wrap_fence(name):
    return f"<{name}>", f"</{name}>"


all_fences = [
    ("`" * 3, "`" * 3),
    ("`" * 4, "`" * 4),
    wrap_fence("source"),
    wrap_fence("code"),
    wrap_fence("pre"),
    wrap_fence("codeblock"),
    wrap_fence("sourcecode"),
]


class Coder:
    """Main Coder class implementing the agentic loop."""

    # Class-level defaults (these will be shadowed by instance attributes in __init__)
    abs_fnames = None
    abs_read_only_fnames = None
    allowed_fnames = None  # Files allowed but not necessarily in context
    last_aider_commit_hash = None
    functions = None
    num_exhausted_context_windows = 0
    num_malformed_responses = 0
    last_keyboard_interrupt = None
    num_reflections = 0
    max_reflections = 3
    num_tool_calls = 0
    max_tool_calls = 25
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
    mcp_tools = None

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
                io.tool_warning("Chat summarization not available in minimal version")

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
        self.abs_fnames = set()  # Files currently IN context (sent to LLM)
        self.abs_read_only_fnames = set()
        self.allowed_fnames = set()  # Files allowed but not yet in context
        self.main_model = main_model
        self.stream = stream and main_model.streaming

        if cache_prompts and self.main_model.cache_control:
            self.add_cache_headers = True

        self.total_cost = total_cost
        self.total_tokens_sent = total_tokens_sent
        self.total_tokens_received = total_tokens_received
        self.message_tokens_sent = 0
        self.message_tokens_received = 0

        self.dry_run = dry_run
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

        # Root is just current directory (no git)
        self.root = os.getcwd()

        # Process allowed_fnames (files specified on CLI - allowed but not auto-added to context)
        all_allowed = (fnames or []) + (allowed_fnames or [])
        for fname in all_allowed:
            fname = Path(fname)
            if not fname.exists():
                from aider.utils import touch_file

                if touch_file(fname):
                    self.io.file_created(fname)
                else:
                    self.io.tool_warning(f"Can not create {fname}, skipping.")
                    continue

            if not fname.is_file():
                self.io.tool_warning(f"Skipping {fname} that is not a normal file.")
                continue

            fname = str(fname.resolve())
            self.allowed_fnames.add(fname)
        
        # Show files available from CLI
        if self.allowed_fnames:
            self.io.files_allowed(len(self.allowed_fnames))

        # Add read-only files
        if read_only_fnames:
            for fname in read_only_fnames:
                abs_fname = self.abs_root_path(fname)
                if os.path.exists(abs_fname):
                    self.abs_read_only_fnames.add(abs_fname)
                else:
                    self.io.tool_warning(f"Error: Read-only file {fname} does not exist. Skipping.")

        # Initialize MCP tools
        if self.mcp_servers:
            self.initialize_mcp_tools()

        # Validate functions jsonschema
        if self.functions:
            from jsonschema import Draft7Validator

            for function in self.functions:
                Draft7Validator.check_schema(function)

            if self.verbose:
                self.io.tool_output("JSON Schema:")
                self.io.tool_output(json.dumps(self.functions, indent=4))

    def abs_root_path(self, path):
        """Get absolute path. If path is already absolute, return it."""
        p = Path(path)
        if p.is_absolute():
            return str(p.resolve())
        res = Path(self.root) / path
        return str(res.resolve())

    fences = all_fences
    fence = fences[0]

    def get_abs_fnames_content(self):
        """Get content of tracked files."""
        for fname in list(self.abs_fnames):
            content = self.io.read_text(fname)

            if content is None:
                relative_fname = self.get_rel_fname(fname)
                self.io.file_dropped(relative_fname)
                self.abs_fnames.remove(fname)
            else:
                yield fname, content

    def choose_fence(self):
        """Choose appropriate fence for code blocks."""
        all_content = ""
        for _fname, content in self.get_abs_fnames_content():
            all_content += content + "\n"
        for _fname in self.abs_read_only_fnames:
            content = self.io.read_text(_fname)
            if content is not None:
                all_content += content + "\n"

        lines = all_content.splitlines()
        chosen_fence = None
        for fence_open, fence_close in self.fences:
            if any(line.startswith(fence_open) or line.startswith(fence_close) for line in lines):
                continue
            chosen_fence = (fence_open, fence_close)
            break

        if chosen_fence:
            self.fence = chosen_fence
        else:
            self.fence = self.fences[0]
            self.io.tool_warning(
                f"Unable to find a fencing strategy! Falling back to: {self.fence[0]}...{self.fence[1]}"
            )

    def get_rel_fname(self, fname):
        """Get relative filename from absolute path."""
        return os.path.relpath(fname, self.root)

    def get_files_content(self, fnames=None):
        """Get formatted content of files."""
        if not fnames:
            fnames = self.abs_fnames

        prompt = ""
        for fname, content in self.get_abs_fnames_content():
            if not is_image_file(fname):
                relative_fname = self.get_rel_fname(fname)
                prompt += f"\n{relative_fname}\n{self.fence[0]}\n{content}{self.fence[1]}\n"

        return prompt

    def get_read_only_files_content(self):
        """Get content of read-only files."""
        prompt = ""
        for fname in self.abs_read_only_fnames:
            content = self.io.read_text(fname)
            if content is not None and not is_image_file(fname):
                relative_fname = self.get_rel_fname(fname)
                prompt += f"\n{relative_fname}\n{self.fence[0]}\n{content}{self.fence[1]}\n"
        return prompt

    def get_images_message(self, fnames):
        """Create message with image files."""
        supports_images = self.main_model.info.get("supports_vision")
        supports_pdfs = self.main_model.info.get("supports_pdf_input")
        supports_pdfs = supports_pdfs or "claude-3-5-sonnet-20241022" in self.main_model.name

        if not (supports_images or supports_pdfs):
            return None

        image_messages = []
        for fname in fnames:
            if not is_image_file(fname):
                continue

            mime_type, _ = mimetypes.guess_type(fname)
            if not mime_type:
                continue

            with open(fname, "rb") as image_file:
                encoded_string = base64.b64encode(image_file.read()).decode("utf-8")
            image_url = f"data:{mime_type};base64,{encoded_string}"
            rel_fname = self.get_rel_fname(fname)

            if mime_type.startswith("image/") and supports_images:
                image_messages += [
                    {"type": "text", "text": f"Image file: {rel_fname}"},
                    {"type": "image_url", "image_url": {"url": image_url, "detail": "high"}},
                ]
            elif mime_type == "application/pdf" and supports_pdfs:
                image_messages += [
                    {"type": "text", "text": f"PDF file: {rel_fname}"},
                    {"type": "image_url", "image_url": image_url},
                ]

        if not image_messages:
            return None

        return {"role": "user", "content": image_messages}

    def get_readonly_files_messages(self):
        """Get messages for read-only files."""
        readonly_messages = []

        read_only_content = self.get_read_only_files_content()
        if read_only_content:
            readonly_messages += [
                dict(role="user", content=f"Read-only files:\n{read_only_content}"),
                dict(role="assistant", content="Ok, I will use these files as references."),
            ]

        images_message = self.get_images_message(self.abs_read_only_fnames)
        if images_message is not None:
            readonly_messages += [
                images_message,
                dict(role="assistant", content="Ok, I will use these images as references."),
            ]

        return readonly_messages

    def get_chat_files_messages(self):
        """Get messages for chat files - shows available files and active context."""
        chat_files_messages = []
        
        # Build message showing available vs active files
        parts = []
        
        # List allowed files (available but not necessarily in context)
        if self.allowed_fnames:
            allowed_list = sorted([self.get_rel_fname(f) for f in self.allowed_fnames])
            parts.append("You have access to these files (use the read_file tool to read their content):")
            for fname in allowed_list:
                parts.append(f"  - {fname}")
        
        # Show files currently in context (already read)
        if self.abs_fnames:
            active_list = sorted([self.get_rel_fname(f) for f in self.abs_fnames])
            parts.append("\nThese files are already in our conversation context:")
            for fname in active_list:
                parts.append(f"  - {fname}")
            parts.append("\nI've shared the content of these files above.")
        else:
            parts.append("\nNo files are currently in our conversation context.")
            parts.append("Use the read_file tool to read files you need, or ask me to add them.")
        
        if parts:
            files_content = "\n".join(parts)
            chat_files_messages += [
                dict(role="user", content=files_content),
                dict(role="assistant", content="Ok, I understand which files are available. I'll use the read_file tool to access file contents when needed."),
            ]

        # Only send image content for files in active context
        images_message = self.get_images_message(self.abs_fnames)
        if images_message is not None:
            chat_files_messages += [
                images_message,
                dict(role="assistant", content="Ok."),
            ]

        return chat_files_messages

    def format_chat_chunks(self):
        """Format messages into chunks."""
        self.choose_fence()

        # Use tool-based editing system prompt when tools are available
        main_sys = f"""You are an expert software engineer.
You are pair programming with a user.

You have access to tools for file operations. Use them to access and edit files.

AVAILABLE TOOLS:

1. read_file - Read the content of a file
   - Use this to access files that haven't been loaded yet
   - You can make multiple read_file calls in one response
   - Continue using read_file until you have all the context you need

2. edit_file - Apply SEARCH/REPLACE edits to existing files
   - SEARCH must EXACTLY match (whitespace, comments, indentation)
   - Include 3-5 lines of context in SEARCH to uniquely identify the location
   - Break large changes into multiple small edits
   - Use empty search string "" to append to a file

3. create_file - Create a new file with content
4. delete_file - Delete a file
5. rename_file - Rename or move a file

WORKFLOW:
- Use read_file to load files you need to work with
- You can read multiple files in parallel (make all read_file calls together)
- After receiving file contents, you may read more files if needed
- Then use edit_file/create_file/delete_file/rename_file to make changes

Be concise and helpful."""

        if self.main_model.system_prompt_prefix:
            main_sys = self.main_model.system_prompt_prefix + "\n" + main_sys

        example_messages = []

        chunks = ChatChunks()

        if self.main_model.use_system_prompt:
            chunks.system = [dict(role="system", content=main_sys)]
        else:
            chunks.system = [dict(role="user", content=main_sys), dict(role="assistant", content="Ok.")]

        chunks.examples = example_messages
        chunks.done = self.done_messages
        chunks.readonly_files = self.get_readonly_files_messages()
        chunks.chat_files = self.get_chat_files_messages()
        chunks.cur = list(self.cur_messages)
        chunks.reminder = []

        return chunks

    def format_messages(self):
        """Format all messages for the LLM."""
        chunks = self.format_chat_chunks()
        if self.add_cache_headers:
            chunks.add_cache_control_headers()
        return chunks

    def check_tokens(self, messages):
        """Check if messages fit within token limits."""
        input_tokens = self.main_model.token_count(messages)
        max_input_tokens = self.main_model.info.get("max_input_tokens") or 0

        if max_input_tokens and input_tokens >= max_input_tokens:
            self.io.tool_error(
                f"Your estimated chat context of {input_tokens:,} tokens exceeds the "
                f"{max_input_tokens:,} token limit for {self.main_model.name}!"
            )
            self.io.tool_output("To reduce the chat context:")
            self.io.tool_output("- Use /drop to remove unneeded files from the chat")
            self.io.tool_output("- Use /clear to clear the chat history")
            self.io.tool_output("- Break your code into smaller files")

            if not self.io.confirm_ask("Try to proceed anyway?"):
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
                        self.io.tool_output(f"Retrying in {retry_delay:.1f} seconds...")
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
                if self.cur_messages and self.cur_messages[-1]["role"] == "user":
                    self.cur_messages[-1]["content"] += "\n^C KeyboardInterrupt"
                else:
                    self.cur_messages += [dict(role="user", content="^C KeyboardInterrupt")]
                self.cur_messages += [
                    dict(role="assistant", content="I see that you interrupted my previous reply.")
                ]
                return

            # Process tool calls
            tool_call_response = build_tool_call_from_chunks(self.partial_response_tool_call)
            

            
            # Check tool call limit before processing
            # Note: process_tool_calls increments num_tool_calls internally
            if self.num_tool_calls >= self.max_tool_calls:
                self.io.tool_warning(f"Reached maximum of {self.max_tool_calls} tool calls")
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
                        "content": "Go ahead and use the read_file tool to read the files you need. You can make multiple read_file calls at once."
                    })
                    continue
                


            # No tool calls to process, exit the loop
            break

        # Apply updates (fallback for text-based SEARCH/REPLACE)
        edited = self.apply_updates()

        if edited:
            self.aider_edited_files.update(edited)
            self.move_back_cur_messages("I updated the files.")
        else:
            # No edits applied - check if response contained attempted edits
            if "<<<<<<< SEARCH" in self.partial_response_content:
                self.io.tool_warning("SEARCH/REPLACE blocks found but none could be applied.")
                self.io.tool_warning("Please check that the SEARCH text exactly matches the file.")

    def process_tool_calls(self, tool_call_response):
        """Process tool calls from both file editing tools and MCP servers."""
        if tool_call_response is None:

            return False

        tool_calls = tool_call_response.choices[0].message.tool_calls
        
        # Separate file editing tools, read_file tools, and MCP tools
        file_editing_calls = []
        read_file_calls = []
        mcp_calls = []
        
        file_tool_names = {'edit_file', 'create_file', 'delete_file', 'rename_file'}
        
        for tc in tool_calls:
            if tc.function and tc.function.name == 'read_file':
                read_file_calls.append(tc)
            elif tc.function and tc.function.name in file_tool_names:
                file_editing_calls.append(tc)
            else:
                mcp_calls.append(tc)
        
        # Process read_file tools (add files to context)
        if read_file_calls and self.num_tool_calls < self.max_tool_calls:
            tool_results = self._process_read_file_calls(read_file_calls)
            
            # Add assistant message with tool calls
            assistant_msg = tool_call_response.choices[0].message.to_dict()
            self.cur_messages.append(assistant_msg)

            
            # Add tool results
            for result in tool_results:
                self.cur_messages.append(result)
            
            self.num_tool_calls += 1
            
            # If there are also file editing or MCP calls, continue processing
            if file_editing_calls or mcp_calls:
                remaining_calls = file_editing_calls + mcp_calls
                remaining_response = type('obj', (object,), {
                    'choices': [type('obj', (object,), {
                        'message': type('obj', (object,), {
                            'tool_calls': remaining_calls,
                            'to_dict': lambda: assistant_msg
                        })()
                    })()]
                })()
                return self.process_tool_calls(remaining_response)
            
            return True
        
        # Process file editing tools
        if file_editing_calls and self.num_tool_calls < self.max_tool_calls:
            edited, tool_results = self.apply_tool_calls(file_editing_calls)
            
            # Add assistant message with tool calls
            assistant_msg = tool_call_response.choices[0].message.to_dict()
            self.cur_messages.append(assistant_msg)
            
            # Add tool results
            for result in tool_results:
                self.cur_messages.append(result)
            
            if edited:
                self.aider_edited_files.update(edited)
            
            self.num_tool_calls += 1
            
            # If there are also MCP calls, continue processing
            if mcp_calls:
                return self._process_mcp_tool_calls(mcp_calls, tool_call_response)
            
            return True
        
        # Process MCP tools
        if mcp_calls:
            return self._process_mcp_tool_calls(mcp_calls, tool_call_response)
        
        return False
    
    def _process_read_file_calls(self, read_file_calls):
        """Process read_file tool calls - add files to context."""
        import json
        tool_results = []
        
        for tool_call in read_file_calls:
            args = json.loads(tool_call.function.arguments) if tool_call.function.arguments else {}
            path = args.get("path", "")
            abs_path = self.abs_root_path(path)
            rel_path = self.get_rel_fname(abs_path)
            
            # Security check: file must be in allowed_fnames
            if abs_path not in self.allowed_fnames and abs_path not in self.abs_fnames:
                result = f"Error: Access denied - '{path}' is not in the allowed file list. " \
                        f"Ask the user to make this file available if you need to read it."
            elif not Path(abs_path).exists():
                result = f"Error: File '{path}' does not exist"
            elif not Path(abs_path).is_file():
                result = f"Error: '{path}' is not a file"
            else:
                # Read file content
                content = self.io.read_text(abs_path)
                if content is None:
                    result = f"Error: Could not read '{path}'"
                else:
                    # Add file to active context
                    is_new = abs_path not in self.abs_fnames
                    self.abs_fnames.add(abs_path)
                    result = f"File content of '{path}':\n\n{content}"
                    # Show output
                    if is_new:
                        self.io.file_reading(rel_path)
            
            tool_results.append({
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": tool_call.id,
                        "content": result
                    }
                ]
            })
        
        return tool_results
    
    def _process_mcp_tool_calls(self, mcp_calls, tool_call_response):
        """Process MCP server tool calls."""
        server_tool_calls = self._gather_server_tool_calls(mcp_calls)
        
        if server_tool_calls and self.num_tool_calls < self.max_tool_calls:
            self._print_tool_call_info(server_tool_calls)
            
            if self.io.confirm_ask("Run MCP tools?"):
                tool_responses = self._execute_tool_calls(server_tool_calls)
                
                # Only add the message if not already added
                if not any(m.get('role') == 'assistant' and m.get('tool_calls') for m in self.cur_messages[-2:]):
                    self.cur_messages.append(tool_call_response.choices[0].message.to_dict())
                
                for tool_response in tool_responses:
                    self.cur_messages.append(tool_response)
                
                self.num_tool_calls += 1
                return True
        elif self.num_tool_calls >= self.max_tool_calls:
            self.io.tool_warning(f"Only {self.max_tool_calls} tool calls allowed, stopping.")
            return False
        
        return False

    def _print_tool_call_info(self, server_tool_calls):
        """Print information about MCP tool calls."""
        self.io.tool_output("Preparing to run MCP tools", bold=True)

        for server, tool_calls in server_tool_calls.items():
            for tool_call in tool_calls:
                self.io.tool_output(f"Tool Call: {tool_call.function.name}")
                self.io.tool_output(f"Arguments: {tool_call.function.arguments}")
                self.io.tool_output(f"MCP Server: {server.name}")
                self.io.tool_output("")

    def _gather_server_tool_calls(self, tool_calls):
        """Collect tool calls grouped by server."""
        if not self.mcp_tools or len(self.mcp_tools) == 0:
            return None

        server_tool_calls = {}
        for tool_call in tool_calls:
            for server_name, server_tools in self.mcp_tools:
                for tool in server_tools:
                    if tool.get("function", {}).get("name") == tool_call.function.name:
                        for server in self.mcp_servers:
                            if server.name == server_name:
                                if server not in server_tool_calls:
                                    server_tool_calls[server] = []
                                server_tool_calls[server].append(tool_call)
                                break

        return server_tool_calls

    def _execute_tool_calls(self, tool_calls):
        """Execute tool calls via MCP servers."""
        tool_responses = []

        if not HAS_MCP:
            self.io.tool_warning("MCP not available")
            return tool_responses

        from mcp import ClientSession

        async def _exec_server_tools(server, tool_calls_list):
            tool_responses = []
            try:
                session = await server.connect()
                for tool_call in tool_calls_list:
                    try:
                        # Use MCP's experimental tool calling
                        from mcp.client.experimental import call_openai_tool

                        call_result = await call_openai_tool(
                            session=session,
                            openai_tool=tool_call,
                        )
                        result_text = str(call_result.content[0].text)
                        tool_responses.append(
                            {"role": "tool", "tool_call_id": tool_call.id, "content": result_text}
                        )
                    except Exception as e:
                        tool_error = f"Error executing tool call {tool_call.function.name}: \n{e}"
                        self.io.tool_warning(f"Executing {tool_call.function.name} failed: {e}")
                        tool_responses.append(
                            {"role": "tool", "tool_call_id": tool_call.id, "content": tool_error}
                        )
            except Exception as e:
                connection_error = f"Could not connect to server {server.name}\n{e}"
                self.io.tool_warning(connection_error)
                for tool_call in tool_calls_list:
                    tool_responses.append(
                        {"role": "tool", "tool_call_id": tool_call.id, "content": connection_error}
                    )
            finally:
                await server.disconnect()

            return tool_responses

        async def _execute_all_tool_calls():
            tasks = []
            for server, tool_calls_list in tool_calls.items():
                tasks.append(_exec_server_tools(server, tool_calls_list))
            results = await asyncio.gather(*tasks)
            return results

        if tool_calls:
            all_results = asyncio.run(_execute_all_tool_calls())
            for server_results in all_results:
                tool_responses.extend(server_results)

        return tool_responses

    def initialize_mcp_tools(self):
        """Initialize tools from MCP servers."""
        if not HAS_MCP:
            self.io.tool_warning("MCP not available")
            return

        tools = []

        async def get_server_tools(server):
            try:
                session = await server.connect()
                from mcp.client.experimental import load_mcp_tools

                server_tools = await load_mcp_tools(session=session, format="openai")
                return (server.name, server_tools)
            except Exception as e:
                self.io.tool_warning(f"Error initializing MCP server {server.name}:\n{e}")
                return None
            finally:
                await server.disconnect()

        async def get_all_server_tools():
            tasks = [get_server_tools(server) for server in self.mcp_servers]
            results = await asyncio.gather(*tasks)
            return [result for result in results if result is not None]

        if self.mcp_servers:
            tools = asyncio.run(get_all_server_tools())

        if len(tools) > 0:
            self.io.tool_output("MCP servers configured:")
            for server_name, server_tools in tools:
                self.io.tool_output(f"  - {server_name}")

                if self.verbose:
                    for tool in server_tools:
                        tool_name = tool.get("function", {}).get("name", "unknown")
                        tool_desc = tool.get("function", {}).get("description", "").split("\n")[0]
                        self.io.tool_output(f"    - {tool_name}: {tool_desc}")

        self.mcp_tools = tools

    def get_tool_list(self):
        """Get flattened list of all tools including MCP and file editing tools."""
        tool_list = []
        
        # Add file editing tools
        tool_list.extend(FILE_EDITING_TOOLS)
        
        # Add MCP tools
        if self.mcp_tools:
            for _, server_tools in self.mcp_tools:
                tool_list.extend(server_tools)
        
        return tool_list
    
    def apply_tool_calls(self, tool_calls):
        """
        Apply file editing tool calls from LLM response.
        
        Args:
            tool_calls: List of tool call objects from Claude
            
        Returns:
            Tuple of (edited_files, tool_results)
        """
        if not tool_calls:
            return set(), []
        
        # Initialize backup manager if needed
        if not hasattr(self, 'backup_manager'):
            self.backup_manager = BackupManager()
        
        # Create tool executor
        executor = ToolExecutor(self.io, self.backup_manager, self.root)
        
        # Execute tools
        tool_results = executor.execute_tool_calls(tool_calls)
        
        # Collect edited files and show output
        edited = set()
        for tool_call in tool_calls:
            tool_name = tool_call.function.name
            if tool_name in ('edit_file', 'create_file', 'delete_file', 'rename_file'):
                import json
                tool_input = json.loads(tool_call.function.arguments) if tool_call.function.arguments else {}
                path = tool_input.get('path') or tool_input.get('old_path')
                if path:
                    abs_path = self.abs_root_path(path)
                    rel_path = self.get_rel_fname(abs_path)
                    edited.add(abs_path)
                    
                    # Show output for file operations
                    if tool_name == 'create_file':
                        self.io.file_created(rel_path)
                        self.abs_fnames.add(abs_path)
                    elif tool_name == 'edit_file':
                        self.io.file_edited(rel_path)
                    elif tool_name == 'delete_file':
                        self.io.file_deleted(rel_path)
                    elif tool_name == 'rename_file':
                        new_path = tool_input.get('new_path')
                        if new_path:
                            self.io.tool_output(f"[renamed] {rel_path} -> {new_path}")
        
        # Lint edited files
        if edited and not self.dry_run:
            self._lint_edited_files(edited)
        
        return edited, tool_results

    def apply_updates(self):
        """
        Apply file updates from LLM response using SEARCH/REPLACE blocks.
        
        Returns:
            Set of edited file paths
        """
        from aider.editblock import (
            find_original_update_blocks,
            do_replace,
            find_similar_lines,
        )
        
        edited = set()
        content = self.partial_response_content
        
        if not content:
            return edited
        
        # Get list of valid filenames for fuzzy matching
        valid_fnames = self.get_inchat_relative_files()
        
        # Parse edits from response
        try:
            edits = list(find_original_update_blocks(content, self.fence, valid_fnames))
        except ValueError as e:
            self.io.tool_error(f"Failed to parse edits: {e}")
            return edited
        
        if not edits:
            return edited
        
        # Initialize backup manager and linter if not already done
        if not hasattr(self, 'backup_manager'):
            self.backup_manager = BackupManager()
        if not hasattr(self, 'linter'):
            self.linter = Linter(self.io)
        
        # Collect all files that will be modified
        files_to_backup = set()
        for edit in edits:
            path, _, _ = edit
            abs_path = self.abs_root_path(path)
            # Only edit files in the chat
            if abs_path in self.abs_fnames or abs_path in self.abs_read_only_fnames:
                files_to_backup.add(abs_path)
        
        # Backup files before editing
        self.backup_manager.backup_files(files_to_backup)
        
        # Apply edits
        failed = []
        passed = []
        
        for edit in edits:
            path, original, updated = edit
            abs_path = self.abs_root_path(path)
            
            # Check if this is a new file creation (empty SEARCH section)
            is_new_file = not Path(abs_path).exists() and not original.strip()
            
            # Check if file is in the chat (or is a new file creation)
            if not is_new_file and abs_path not in self.abs_fnames and abs_path not in self.abs_read_only_fnames:
                self.io.tool_warning(f"Skipping edit to {path} - file not in chat")
                failed.append(edit)
                continue
            
            # Backup file (for new files, backup records that it didn't exist)
            self.backup_manager.backup_file(abs_path)
            
            # Read current content
            if Path(abs_path).exists():
                file_content = self.io.read_text(abs_path)
            else:
                file_content = ""
            
            # Apply the edit
            new_content = do_replace(abs_path, file_content, original, updated, self.fence)
            
            if new_content is not None:
                if not self.dry_run:
                    self.io.write_text(abs_path, new_content)
                edited.add(abs_path)
                passed.append(edit)
                
                if is_new_file:
                    self.io.file_created(path)
                    # Add new file to chat
                    self.abs_fnames.add(abs_path)
                else:
                    self.io.file_edited(path)
            else:
                failed.append(edit)
        
        # Report failures
        if failed:
            self._report_failed_edits(failed, passed)
        
        # Lint edited files
        if edited and not self.dry_run:
            self._lint_edited_files(edited)
        
        # Track files edited in this operation for potential undo
        self.last_edited_files = edited
        
        return edited
    
    def _report_failed_edits(self, failed, passed):
        """Report failed edits with helpful suggestions."""
        from aider.editblock import find_similar_lines
        
        blocks = "block" if len(failed) == 1 else "blocks"
        res = f"\n# {len(failed)} SEARCH/REPLACE {blocks} failed to match!\n"
        
        for edit in failed:
            path, original, updated = edit
            abs_path = self.abs_root_path(path)
            
            res += f"\n## SearchReplaceNoExactMatch: This SEARCH block failed to exactly match lines in {path}\n"
            res += f"{self.fence[0]}\n<<<<<<< SEARCH\n{original}=======\n{updated}>>>>>>> REPLACE\n{self.fence[1]}\n"
            
            # Try to find similar lines
            if Path(abs_path).exists():
                content = self.io.read_text(abs_path)
                if content:
                    similar = find_similar_lines(original, content)
                    if similar:
                        res += f"\nDid you mean to match some of these actual lines from {path}?\n\n"
                        res += f"{self.fence[0]}\n{similar}\n{self.fence[1]}\n\n"
            
            if updated.strip() and Path(abs_path).exists():
                content = self.io.read_text(abs_path)
                if content and updated.strip() in content:
                    res += f"Are you sure you need this SEARCH/REPLACE block?\n"
                    res += f"The REPLACE lines are already in {path}!\n\n"
        
        res += (
            "The SEARCH section must exactly match an existing block of lines including all white"
            " space, comments, indentation, docstrings, etc\n"
        )
        
        if passed:
            pblocks = "block" if len(passed) == 1 else "blocks"
            res += f"\n# The other {len(passed)} SEARCH/REPLACE {pblocks} were applied successfully.\n"
            res += "Don't re-send them. Just reply with fixed versions of the blocks above.\n"
        
        self.io.tool_error(res)
    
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

        res = ["", f"Model {self.main_model.name} has hit a token limit!", ""]
        res.append(f"Input tokens: ~{input_tokens:,} of {max_input_tokens:,}")
        res.append(f"Output tokens: ~{output_tokens:,} of {max_output_tokens:,}")
        res.append(f"Total tokens: ~{total_tokens:,} of {max_input_tokens:,}")
        res.append("")
        res.append("To reduce tokens:")
        res.append("- Use /drop to remove unneeded files from the chat session")
        res.append("- Use /clear to clear the chat history")
        res.append("- Break your code into smaller source files")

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
            self.done_messages += [
                dict(role="user", content=message),
                dict(role="assistant", content="Ok."),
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
            raise EOFError("User quit")
        
        elif command == '/add':
            if not arg:
                self.io.tool_warning("Usage: /add <filepath>")
                return None
            return self._cmd_add(arg)
        
        elif command == '/drop':
            if not arg:
                self.io.tool_warning("Usage: /drop <filepath>")
                return None
            return self._cmd_drop(arg)
        
        elif command == '/files' or command == '/ls':
            return self._cmd_files()
        
        elif command == '/help':
            return self._cmd_help()
        
        else:
            self.io.tool_warning(f"Unknown command: {command}")
            self.io.tool_output("Type /help for available commands")
            return None
    
    def _cmd_add(self, filepath):
        """Add a file to the active context."""
        abs_path = self.abs_root_path(filepath)
        
        if abs_path in self.abs_fnames:
            self.io.info(f"'{filepath}' is already in the conversation context.")
            return None
        
        if abs_path not in self.allowed_fnames:
            # Check if file exists and is readable
            if not Path(abs_path).exists():
                self.io.tool_warning(f"File '{filepath}' does not exist.")
                return None
            if not Path(abs_path).is_file():
                self.io.tool_warning(f"'{filepath}' is not a file.")
                return None
            # Add to allowed files
            self.allowed_fnames.add(abs_path)
        
        # Add to active context
        self.abs_fnames.add(abs_path)
        
        # Read file content
        content = self.io.read_text(abs_path)
        if content is None:
            self.io.tool_warning(f"Could not read '{filepath}'")
            return None
        
        rel_path = self.get_rel_fname(abs_path)
        self.io.file_added(rel_path)
        
        # Return a message that will add the file content to the conversation
        return f"I've added '{rel_path}' to our conversation. Here's the file content:\n\n```{rel_path}\n{content}\n```"
    
    def _cmd_drop(self, filepath):
        """Remove a file from the active context."""
        abs_path = self.abs_root_path(filepath)
        
        if abs_path not in self.abs_fnames:
            self.io.tool_warning(f"'{filepath}' is not in the conversation context.")
            return None
        
        self.abs_fnames.discard(abs_path)
        rel_path = self.get_rel_fname(abs_path)
        self.io.file_dropped(rel_path)
        
        return f"I've removed '{rel_path}' from our conversation context. The file is still allowed but no longer active."
    
    def _cmd_files(self):
        """List all allowed and active files."""
        lines = ["\nFile Status:"]
        lines.append("=" * 50)
        
        if self.allowed_fnames:
            lines.append("\nAllowed files (can be accessed via read_file or /add):")
            for f in sorted(self.allowed_fnames):
                rel = self.get_rel_fname(f)
                status = "[active]" if f in self.abs_fnames else ""
                lines.append(f"  - {rel} {status}")
        else:
            lines.append("\nNo allowed files.")
        
        if self.abs_fnames:
            lines.append("\nActive in context (content visible to LLM):")
            for f in sorted(self.abs_fnames):
                lines.append(f"  - {self.get_rel_fname(f)}")
        else:
            lines.append("\nNo files currently active in context.")
        
        lines.append("")
        self.io.tool_output("\n".join(lines))
        return None
    
    def _cmd_help(self):
        """Show help message."""
        help_text = """
Available commands:
  /add <file>     - Add a file to the conversation context
  /drop <file>    - Remove a file from the conversation context  
  /files, /ls     - List allowed and active files
  /help           - Show this help message
  /quit, /exit    - Exit the program
  /bye            - Gracefully exit the dialog

The LLM can also use the read_file tool to access files dynamically.
"""
        self.io.tool_output(help_text)
        return None

    def keyboard_interrupt(self):
        """Handle keyboard interrupt."""
        now = time.time()
        thresh = 2

        if self.last_keyboard_interrupt and now - self.last_keyboard_interrupt < thresh:
            self.io.tool_warning("\n\n^C KeyboardInterrupt")
            sys.exit()

        self.io.tool_warning("\n\n^C again to exit")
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

"""
Message assembly from file state and conversation history.

Extracted from Coder to isolate message-building responsibilities.
"""

from dataclasses import dataclass, field
from typing import List

from aider.prompts import Prompts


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

    CACHE_MARKER = {"type": "ephemeral"}

    @staticmethod
    def _inject_cache_control(content):
        """Add cache_control to the last text block of a message's content.

        Converts string content to content-block-array format so the
        Anthropic API can recognise the cache breakpoint.  The marker is
        placed on the *last* text block so that everything preceding it
        (tools, system, earlier messages) is eligible for prefix caching.
        """
        if isinstance(content, str):
            return [{"type": "text", "text": content,
                     "cache_control": ChatChunks.CACHE_MARKER}]
        if isinstance(content, list):
            for block in reversed(content):
                if isinstance(block, dict) and block.get("type") == "text":
                    block["cache_control"] = ChatChunks.CACHE_MARKER
                    break
        return content

    def add_cache_control_headers(self):
        """Mark the last block of each stable section for prompt caching.

        Breakpoints are placed at the end of *every* stable section rather
        than just at the end of ``done`` so that the cache hit-rate remains
        high when only one section changes between turns (e.g. a file is
        added/removed from chat_files).  The Anthropic API automatically
        finds the longest matching prefix.
        """
        for section in (self.system, self.readonly_files, self.done,
                        self.chat_files):
            if section:
                last = section[-1]
                last["content"] = self._inject_cache_control(
                    last.get("content"))

    def cacheable_messages(self):
        return self.all_messages()


class MessageBuilder:
    """Assembles ChatChunks from file state and conversation history."""

    def __init__(self, file_manager):
        self.file_manager = file_manager
        self.prompts = Prompts.get()

    def get_readonly_files_messages(self, main_model=None):
        """Get messages for read-only files."""
        readonly_messages = []

        read_only_content = self.file_manager.get_read_only_files_content()
        if read_only_content:
            readonly_messages += [
                dict(role="user", content=self.prompts.files.readonly_prefix + read_only_content),
                dict(role="assistant", content=self.prompts.files.readonly_assistant_reply),
            ]

        images_message = self.file_manager.get_images_message(
            self.file_manager.abs_read_only_fnames, main_model
        )
        if images_message is not None:
            readonly_messages += [
                images_message,
                dict(role="assistant", content=self.prompts.files.images_assistant_reply),
            ]

        return readonly_messages

    def get_chat_files_messages(self, main_model=None):
        """Get messages for chat files - shows available files and active context."""
        chat_files_messages = []

        # Build message showing available vs active files
        parts = []

        # List allowed files (available but not necessarily in context)
        if self.file_manager.allowed_fnames:
            allowed_list = sorted(
                [self.file_manager.get_rel_fname(f) for f in self.file_manager.allowed_fnames]
            )
            parts.append(self.prompts.files.available_files_intro)
            for fname in allowed_list:
                parts.append(f"  - {fname}")

        # Show files currently in context (already read)
        if self.file_manager.abs_fnames:
            active_list = sorted(
                [self.file_manager.get_rel_fname(f) for f in self.file_manager.abs_fnames]
            )
            parts.append(self.prompts.files.active_files_intro)
            for fname in active_list:
                parts.append(f"  - {fname}")
            parts.append(self.prompts.files.active_files_note)
        else:
            parts.append(self.prompts.files.no_active_files)
            parts.append(self.prompts.files.use_read_file)

        if parts:
            files_content = "\n".join(parts)
            chat_files_messages += [
                dict(role="user", content=files_content),
                dict(role="assistant", content=self.prompts.files.chat_files_assistant_reply),
            ]

        # Only send image content for files in active context
        images_message = self.file_manager.get_images_message(
            self.file_manager.abs_fnames, main_model
        )
        if images_message is not None:
            chat_files_messages += [
                images_message,
                dict(role="assistant", content=self.prompts.files.ok_reply),
            ]

        return chat_files_messages

    def format_chat_chunks(self, main_model, done_messages, cur_messages):
        """Format messages into chunks."""
        self.file_manager.choose_fence()

        main_sys = self.prompts.system.message_builder_system

        if main_model.system_prompt_prefix:
            main_sys = main_model.system_prompt_prefix + "\n" + main_sys

        example_messages = []

        chunks = ChatChunks()

        if main_model.use_system_prompt:
            chunks.system = [dict(role="system", content=main_sys)]
        else:
            chunks.system = [
                dict(role="user", content=main_sys),
                dict(role="assistant", content=self.prompts.files.ok_reply)
            ]

        chunks.examples = example_messages
        chunks.done = done_messages
        chunks.readonly_files = self.get_readonly_files_messages(main_model)
        chunks.chat_files = self.get_chat_files_messages(main_model)
        chunks.cur = list(cur_messages)
        chunks.reminder = []

        return chunks

    def format_messages(self, main_model, done_messages, cur_messages, add_cache_headers=False):
        """Format all messages for the LLM."""
        chunks = self.format_chat_chunks(main_model, done_messages, cur_messages)
        if add_cache_headers:
            chunks.add_cache_control_headers()
        return chunks

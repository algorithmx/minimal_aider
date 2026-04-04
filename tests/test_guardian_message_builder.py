"""
Refactor guardian tests for Coder message-building methods.

These tests exercise Coder methods that will later be extracted into a
MessageBuilder class.  All tests target Coder directly.
"""

import pytest
from pathlib import Path


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _make_coder(tmp_path, fnames=None, read_only_fnames=None, dry_run=False):
    from aider.coder import Coder
    from aider.io import InputOutput

    mock_model = type('MockModel', (), {
        'name': 'test-model', 'streaming': False,
        'info': {'max_input_tokens': 100000},
        'use_system_prompt': True, 'system_prompt_prefix': None,
        'token_count': lambda self, x: 100,
        'cache_control': False, 'edit_format': 'whole',
    })()
    io = InputOutput()
    coder = Coder(main_model=mock_model, io=io, fnames=fnames or [])
    coder.root = str(tmp_path)
    if read_only_fnames:
        for f in read_only_fnames:
            abs_f = str(tmp_path / f)
            coder.abs_read_only_fnames.add(abs_f)
    coder.dry_run = dry_run
    return coder


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestFormatChatChunksSystemPrompt:
    """Test 1: format_chat_chunks() produces a system message with correct content."""

    def test_format_chat_chunks_system_prompt(self, tmp_path):
        coder = _make_coder(tmp_path)
        chunks = coder.format_chat_chunks()

        assert len(chunks.system) == 1
        msg = chunks.system[0]
        assert msg["role"] == "system"
        assert "You are an expert software engineer." in msg["content"]


class TestFormatChatChunksCustomPrefix:
    """Test 2: system_prompt_prefix is prepended when set."""

    def test_format_chat_chunks_system_prompt_custom_prefix(self, tmp_path):
        from aider.coder import Coder
        from aider.io import InputOutput

        mock_model = type('MockModel', (), {
            'name': 'test-model', 'streaming': False,
            'info': {'max_input_tokens': 100000},
            'use_system_prompt': True, 'system_prompt_prefix': 'Custom prefix',
            'token_count': lambda self, x: 100,
            'cache_control': False, 'edit_format': 'whole',
        })()
        io = InputOutput()
        coder = Coder(main_model=mock_model, io=io, fnames=[])
        coder.root = str(tmp_path)

        chunks = coder.format_chat_chunks()

        assert len(chunks.system) == 1
        msg = chunks.system[0]
        assert msg["role"] == "system"
        assert msg["content"].startswith("Custom prefix")
        assert "You are an expert software engineer." in msg["content"]


class TestFormatChatChunksNoSystemPrompt:
    """Test 3: use_system_prompt=False yields user/assistant pair instead of system."""

    def test_format_chat_chunks_no_system_prompt(self, tmp_path):
        from aider.coder import Coder
        from aider.io import InputOutput

        mock_model = type('MockModel', (), {
            'name': 'test-model', 'streaming': False,
            'info': {'max_input_tokens': 100000},
            'use_system_prompt': False, 'system_prompt_prefix': None,
            'token_count': lambda self, x: 100,
            'cache_control': False, 'edit_format': 'whole',
        })()
        io = InputOutput()
        coder = Coder(main_model=mock_model, io=io, fnames=[])
        coder.root = str(tmp_path)

        chunks = coder.format_chat_chunks()

        assert len(chunks.system) == 2
        assert chunks.system[0]["role"] == "user"
        assert chunks.system[1]["role"] == "assistant"
        assert "You are an expert software engineer." in chunks.system[0]["content"]


class TestFormatChatChunksOrdering:
    """Test 4: all_messages() returns chunks in the correct order."""

    def test_format_chat_chunks_ordering(self, tmp_path):
        coder = _make_coder(tmp_path)
        chunks = coder.format_chat_chunks()

        all_msgs = chunks.all_messages()

        # Build the expected concatenation order and verify all_msgs matches
        expected = (
            chunks.system
            + chunks.examples
            + chunks.readonly_files
            + chunks.repo
            + chunks.done
            + chunks.chat_files
            + chunks.cur
            + chunks.reminder
        )
        assert all_msgs == expected


class TestFormatMessagesDelegates:
    """Test 5: format_messages() delegates to format_chat_chunks and add_cache_control_headers."""

    def test_format_messages_delegates(self, tmp_path):
        coder = _make_coder(tmp_path)
        coder.add_cache_headers = True

        chunks = coder.format_messages()

        # Should return a ChatChunks instance
        from aider.coder import ChatChunks
        assert isinstance(chunks, ChatChunks)

        # The system message should be populated (proves format_chat_chunks ran)
        assert len(chunks.system) >= 1


class TestGetChatFilesMessagesAllowedFiles:
    """Test 6: Lists allowed files with read_file instruction."""

    def test_get_chat_files_messages_allowed_files(self, tmp_path):
        coder = _make_coder(tmp_path)

        # Add allowed files (files that are allowed but not in context)
        f1 = tmp_path / "main.py"
        f1.write_text("print('hello')")
        f2 = tmp_path / "utils.py"
        f2.write_text("x = 1")
        coder.allowed_fnames.add(str(f1))
        coder.allowed_fnames.add(str(f2))

        messages = coder.get_chat_files_messages()

        # Should produce a user/assistant pair
        assert len(messages) >= 2
        user_msg = messages[0]
        assert user_msg["role"] == "user"
        assert "read_file" in user_msg["content"]
        assert "main.py" in user_msg["content"]
        assert "utils.py" in user_msg["content"]


class TestGetChatFilesMessagesActiveFiles:
    """Test 7: Lists active files with 'already in context' note."""

    def test_get_chat_files_messages_active_files(self, tmp_path):
        coder = _make_coder(tmp_path)

        # Add active files (files currently in context)
        f1 = tmp_path / "active.py"
        f1.write_text("pass")
        coder.abs_fnames.add(str(f1))

        messages = coder.get_chat_files_messages()

        assert len(messages) >= 2
        user_msg = messages[0]
        assert user_msg["role"] == "user"
        assert "already in" in user_msg["content"]
        assert "active.py" in user_msg["content"]


class TestGetChatFilesMessagesNoFiles:
    """Test 8: No files yields 'No files currently in context' message."""

    def test_get_chat_files_messages_no_files(self, tmp_path):
        coder = _make_coder(tmp_path)

        # No allowed_fnames and no abs_fnames
        messages = coder.get_chat_files_messages()

        assert len(messages) >= 2
        user_msg = messages[0]
        assert user_msg["role"] == "user"
        assert "No files" in user_msg["content"]


class TestGetReadonlyFilesMessagesContent:
    """Test 9: Read-only content formatted as user/assistant pair."""

    def test_get_readonly_files_messages_content(self, tmp_path):
        # Create an actual file in tmp_path
        ro_file = tmp_path / "config.txt"
        ro_file.write_text("key=value\n")

        coder = _make_coder(tmp_path, read_only_fnames=["config.txt"])

        messages = coder.get_readonly_files_messages()

        assert len(messages) >= 2
        assert messages[0]["role"] == "user"
        assert "config.txt" in messages[0]["content"]
        assert "key=value" in messages[0]["content"]
        assert messages[1]["role"] == "assistant"


class TestGetReadonlyFilesMessagesEmpty:
    """Test 10: No read-only files -> empty list."""

    def test_get_readonly_files_messages_empty(self, tmp_path):
        coder = _make_coder(tmp_path)

        messages = coder.get_readonly_files_messages()

        assert messages == []


class TestChatChunksAllMessagesConcatenation:
    """Test 11: all_messages() correctly flattens all chunk lists."""

    def test_chat_chunks_all_messages_concatenation(self, tmp_path):
        from aider.coder import ChatChunks

        chunks = ChatChunks()
        chunks.system = [{"role": "system", "content": "sys"}]
        chunks.examples = [{"role": "user", "content": "ex"}]
        chunks.readonly_files = [{"role": "user", "content": "ro"}]
        chunks.repo = [{"role": "user", "content": "repo"}]
        chunks.done = [{"role": "user", "content": "done"}]
        chunks.chat_files = [{"role": "user", "content": "cf"}]
        chunks.cur = [{"role": "user", "content": "cur"}]
        chunks.reminder = [{"role": "user", "content": "rem"}]

        all_msgs = chunks.all_messages()

        assert len(all_msgs) == 8
        # Verify ordering
        assert all_msgs[0]["content"] == "sys"
        assert all_msgs[1]["content"] == "ex"
        assert all_msgs[2]["content"] == "ro"
        assert all_msgs[3]["content"] == "repo"
        assert all_msgs[4]["content"] == "done"
        assert all_msgs[5]["content"] == "cf"
        assert all_msgs[6]["content"] == "cur"
        assert all_msgs[7]["content"] == "rem"


class TestChatChunksCacheMethods:
    """Test 12: add_cache_control_headers() and cacheable_messages() work."""

    def test_chat_chunks_cache_methods(self, tmp_path):
        from aider.coder import ChatChunks

        chunks = ChatChunks()
        chunks.system = [{"role": "system", "content": "sys"}]
        chunks.examples = [{"role": "user", "content": "ex"}]

        # add_cache_control_headers should not raise (it's a no-op)
        chunks.add_cache_control_headers()

        # cacheable_messages should return all messages
        cacheable = chunks.cacheable_messages()
        assert cacheable == chunks.all_messages()
        assert len(cacheable) == 2

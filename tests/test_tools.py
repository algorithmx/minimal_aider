"""
Tests for the Anthropic SDK tools-based file editing.
"""

import pytest
from pathlib import Path
from unittest.mock import MagicMock, Mock


class TestToolExecutor:
    """Tests for ToolExecutor."""
    
    def test_edit_file_success(self, tmp_path):
        """Test successful file edit via tool."""
        from aider.tools import ToolExecutor
        from aider.backup import BackupManager
        from aider.io import InputOutput
        
        # Create test file
        test_file = tmp_path / "test.py"
        test_file.write_text("def old():\n    pass\n")
        
        # Use real IO
        io = InputOutput()
        
        # Create executor
        backup_manager = BackupManager()
        executor = ToolExecutor(io, backup_manager, str(tmp_path))
        
        # Mock tool call
        tool_call = Mock()
        tool_call.name = "str_replace"
        tool_call.input = {
            "path": "test.py",
            "old_str": "def old():\n    pass",
            "new_str": "def new():\n    return 42"
        }
        
        # Execute
        result = executor._execute_single_tool(tool_call)
        
        # Verify
        assert "Successfully edited" in result
        assert "def new():" in test_file.read_text()
    
    def test_edit_file_no_match(self, tmp_path):
        """Test file edit when search doesn't match."""
        from aider.tools import ToolExecutor
        from aider.backup import BackupManager
        from aider.io import InputOutput
        
        # Create test file
        test_file = tmp_path / "test.py"
        test_file.write_text("def foo():\n    pass\n")
        
        # Use real IO
        io = InputOutput()
        
        # Create executor
        backup_manager = BackupManager()
        executor = ToolExecutor(io, backup_manager, str(tmp_path))
        
        # Mock tool call with non-matching search
        tool_call = Mock()
        tool_call.name = "str_replace"
        tool_call.input = {
            "path": "test.py",
            "old_str": "def nonexistent():",
            "new_str": "def new():"
        }
        
        # Execute
        result = executor._execute_single_tool(tool_call)
        
        # Verify error
        assert "Error:" in result
        assert "did not match" in result.lower()
    
    def test_create_file(self, tmp_path):
        """Test creating new file via tool."""
        from aider.tools import ToolExecutor
        from aider.backup import BackupManager
        from aider.io import InputOutput
        
        # Use real IO
        io = InputOutput()
        
        # Create executor
        backup_manager = BackupManager()
        executor = ToolExecutor(io, backup_manager, str(tmp_path))
        
        # Mock tool call
        tool_call = Mock()
        tool_call.name = "create_file"
        tool_call.input = {
            "path": "new_file.py",
            "content": "def hello():\n    print('hello')\n"
        }
        
        # Execute
        result = executor._execute_single_tool(tool_call)
        
        # Verify
        assert "Successfully created" in result
        new_file = tmp_path / "new_file.py"
        assert new_file.exists()
        assert "def hello():" in new_file.read_text()
    
    def test_create_file_already_exists(self, tmp_path):
        """Test creating file when it already exists."""
        from aider.tools import ToolExecutor
        from aider.backup import BackupManager
        from aider.io import InputOutput
        
        # Create existing file
        test_file = tmp_path / "existing.py"
        test_file.write_text("existing content")
        
        # Use real IO
        io = InputOutput()
        
        # Create executor
        backup_manager = BackupManager()
        executor = ToolExecutor(io, backup_manager, str(tmp_path))
        
        # Mock tool call
        tool_call = Mock()
        tool_call.name = "create_file"
        tool_call.input = {
            "path": "existing.py",
            "content": "new content"
        }
        
        # Execute
        result = executor._execute_single_tool(tool_call)
        
        # Verify error
        assert "Error:" in result
        assert "already exists" in result.lower()
    
    def test_delete_file(self, tmp_path):
        """Test deleting file via tool."""
        from aider.tools import ToolExecutor
        from aider.backup import BackupManager
        from aider.io import InputOutput
        
        # Create test file
        test_file = tmp_path / "to_delete.py"
        test_file.write_text("content")
        
        # Use real IO
        io = InputOutput()
        
        # Create executor
        backup_manager = BackupManager()
        executor = ToolExecutor(io, backup_manager, str(tmp_path))
        
        # Mock tool call
        tool_call = Mock()
        tool_call.name = "delete_file"
        tool_call.input = {"path": "to_delete.py"}
        
        # Execute
        result = executor._execute_single_tool(tool_call)
        
        # Verify
        assert "Successfully deleted" in result
        assert not test_file.exists()
    
    def test_rename_file(self, tmp_path):
        """Test renaming file via tool."""
        from aider.tools import ToolExecutor
        from aider.backup import BackupManager
        from aider.io import InputOutput
        
        # Create test file
        test_file = tmp_path / "old_name.py"
        test_file.write_text("content")
        
        # Use real IO
        io = InputOutput()
        
        # Create executor
        backup_manager = BackupManager()
        executor = ToolExecutor(io, backup_manager, str(tmp_path))
        
        # Mock tool call
        tool_call = Mock()
        tool_call.name = "rename_file"
        tool_call.input = {
            "old_path": "old_name.py",
            "new_path": "new_name.py"
        }
        
        # Execute
        result = executor._execute_single_tool(tool_call)
        
        # Verify
        assert "Successfully renamed" in result
        assert not test_file.exists()
        assert (tmp_path / "new_name.py").exists()
    
    def test_unknown_tool(self, tmp_path):
        """Test handling unknown tool."""
        from aider.tools import ToolExecutor
        from aider.backup import BackupManager
        
        # Create mock IO
        mock_io = MagicMock()
        
        # Create executor
        backup_manager = BackupManager()
        executor = ToolExecutor(mock_io, backup_manager, str(tmp_path))
        
        # Mock tool call with unknown tool
        tool_call = Mock()
        tool_call.name = "unknown_tool"
        tool_call.input = {}
        
        # Execute
        result = executor._execute_single_tool(tool_call)
        
        # Verify error
        assert "Error:" in result
        assert "Unknown tool" in result
    
    def test_read_file_success(self, tmp_path):
        """Test reading file via tool."""
        from aider.tools import ToolExecutor
        from aider.backup import BackupManager
        from aider.io import InputOutput
        
        # Create test file
        test_file = tmp_path / "test.py"
        test_content = "def hello():\n    print('world')\n"
        test_file.write_text(test_content)
        
        # Use real IO
        io = InputOutput()
        
        # Create executor
        backup_manager = BackupManager()
        executor = ToolExecutor(io, backup_manager, str(tmp_path))
        
        # Mock tool call
        tool_call = Mock()
        tool_call.name = "read_file"
        tool_call.input = {"path": "test.py"}
        
        # Execute
        result = executor._execute_single_tool(tool_call)
        
        # Verify - tool returns raw content (wrapping happens in coder.py)
        assert result == test_content
    
    def test_read_file_not_found(self, tmp_path):
        """Test reading non-existent file."""
        from aider.tools import ToolExecutor
        from aider.backup import BackupManager
        from aider.io import InputOutput
        
        # Use real IO
        io = InputOutput()
        
        # Create executor
        backup_manager = BackupManager()
        executor = ToolExecutor(io, backup_manager, str(tmp_path))
        
        # Mock tool call
        tool_call = Mock()
        tool_call.name = "read_file"
        tool_call.input = {"path": "nonexistent.py"}
        
        # Execute
        result = executor._execute_single_tool(tool_call)
        
        # Verify error
        assert "Error:" in result
        assert "does not exist" in result
    
    def test_read_file_outside_root(self, tmp_path):
        """Test reading file outside root directory."""
        from aider.tools import ToolExecutor
        from aider.backup import BackupManager
        from aider.io import InputOutput
        
        # Use real IO
        io = InputOutput()
        
        # Create executor
        backup_manager = BackupManager()
        executor = ToolExecutor(io, backup_manager, str(tmp_path))
        
        # Mock tool call with path traversal attempt
        tool_call = Mock()
        tool_call.name = "read_file"
        tool_call.input = {"path": "../../../etc/passwd"}
        
        # Execute
        result = executor._execute_single_tool(tool_call)
        
        # Verify security error
        assert "Error:" in result
        assert "Access denied" in result


class TestFileEditingTools:
    """Tests for get_file_editing_tools() definitions."""
    
    def test_tool_schemas_valid(self):
        """Test that all tool schemas are valid JSON schema."""
        from aider.tools import get_file_editing_tools
        import jsonschema
        
        for tool in get_file_editing_tools():
            # Should not raise
            jsonschema.Draft7Validator.check_schema(tool["input_schema"])
    
    def test_required_fields_present(self):
        """Test that all tools have required fields."""
        from aider.tools import get_file_editing_tools
        
        for tool in get_file_editing_tools():
            assert "name" in tool
            assert "description" in tool
            assert "input_schema" in tool
            assert "type" in tool["input_schema"]
            assert tool["input_schema"]["type"] == "object"
            assert "properties" in tool["input_schema"]
            assert "required" in tool["input_schema"]


class TestConvertToolCalls:
    """Tests for convert_tool_calls_to_messages."""
    
    def test_conversion(self):
        """Test converting tool calls to message format."""
        from aider.tools import convert_tool_calls_to_messages
        
        # Mock tool calls
        tool_call1 = Mock()
        tool_call1.id = "call_1"
        tool_call1.name = "str_replace"
        tool_call1.input = {"path": "test.py", "old_str": "old", "new_str": "new"}
        
        tool_call2 = Mock()
        tool_call2.id = "call_2"
        tool_call2.name = "create_file"
        tool_call2.input = {"path": "new.py", "content": "hello"}
        
        # Convert
        messages = convert_tool_calls_to_messages([tool_call1, tool_call2])
        
        # Verify
        assert len(messages) == 1
        assert messages[0]["role"] == "assistant"
        content = messages[0]["content"]
        assert len(content) == 2
        
        assert content[0]["type"] == "tool_use"
        assert content[0]["id"] == "call_1"
        assert content[0]["name"] == "str_replace"
        
        assert content[1]["type"] == "tool_use"
        assert content[1]["id"] == "call_2"
        assert content[1]["name"] == "create_file"

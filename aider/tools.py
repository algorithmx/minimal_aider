"""
Anthropic SDK Tools for structured file editing and bash execution.

This module defines tools that Claude can call for file operations,
replacing text-based SEARCH/REPLACE parsing with structured JSON.
"""

import json
from dataclasses import dataclass, asdict
from typing import List, Optional, Dict, Any
from pathlib import Path

from aider.prompts import Prompts
from aider.bash_executor import BashExecutor, get_bash_tool, get_bash_history_tool, get_bash_search_tool
from aider.ssh_executor import SSHExecutor, SSHConfig, get_ssh_exec_tool, get_ssh_history_tool, get_ssh_search_tool


@dataclass
class FileEdit:
    """A single file edit operation."""
    path: str
    old_str: str
    new_str: str
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "old_str": self.old_str,
            "new_str": self.new_str
        }


@dataclass
class FileCreate:
    """Create a new file."""
    path: str
    content: str
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "content": self.content
        }


@dataclass
class FileDelete:
    """Delete a file."""
    path: str
    
    def to_dict(self) -> Dict[str, Any]:
        return {"path": self.path}


def get_file_editing_tools() -> List[Dict[str, Any]]:
    """Get tool definitions for Anthropic API.
    
    Returns:
        List of tool definition dictionaries
    """
    prompts = Prompts.get()
    return _get_file_editing_tools_list(prompts)


def _get_file_editing_tools_list(prompts) -> List[Dict[str, Any]]:
    """Internal: Get the list of file editing tool definitions."""
    return [
        {
            "name": "read_file",
            "description": prompts.tools.read_file,
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "The relative path to the file to read"
                    }
                },
                "required": ["path"]
            }
        },
        {
            "name": "str_replace",
            "description": prompts.tools.str_replace,
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "The relative path to the file to edit"
                    },
                    "old_str": {
                        "type": "string",
                        "description": "The exact text to search for. Use empty string to append."
                    },
                    "new_str": {
                        "type": "string",
                        "description": "The replacement text"
                    }
                },
                "required": ["path", "old_str", "new_str"]
            }
        },
        {
            "name": "create_file",
            "description": prompts.tools.create_file,
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "The relative path for the new file"
                    },
                    "content": {
                        "type": "string",
                        "description": "The full content of the new file"
                    }
                },
                "required": ["path", "content"]
            }
        },
        {
            "name": "delete_file",
            "description": prompts.tools.delete_file,
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "The relative path to the file to delete"
                    }
                },
                "required": ["path"]
            }
        },
        {
            "name": "rename_file",
            "description": prompts.tools.rename_file,
            "input_schema": {
                "type": "object",
                "properties": {
                    "old_path": {
                        "type": "string",
                        "description": "The current relative path"
                    },
                    "new_path": {
                        "type": "string",
                        "description": "The new relative path"
                    }
                },
                "required": ["old_path", "new_path"]
            }
        }
    ]


def get_all_tools(include_bash: bool = True, include_ssh_exec: bool = False) -> List[Dict[str, Any]]:
    """
    Get all tool definitions including file editing and optionally bash/ssh_exec.
    
    Args:
        include_bash: Whether to include the bash tool and history tools
        include_ssh_exec: Whether to include the ssh_exec tool and history tools
        
    Returns:
        List of tool definition dictionaries
    """
    tools = get_file_editing_tools()
    if include_bash:
        tools.append(get_bash_tool())
        tools.append(get_bash_history_tool())
        tools.append(get_bash_search_tool())
    if include_ssh_exec:
        tools.append(get_ssh_exec_tool())
        tools.append(get_ssh_history_tool())
        tools.append(get_ssh_search_tool())
    return tools


class ToolExecutor:
    """Executes file editing tools and tracks results."""
    
    def __init__(self, io, backup_manager, root=".", bash_executor=None):
        self.io = io
        self.backup_manager = backup_manager
        self.root = Path(root)
        self.results = []
        self.prompts = Prompts.get()
        self._bash_executor = bash_executor
        self._ssh_executors = {}  # host -> SSHExecutor cache
    
    def execute_tool_calls(self, tool_calls: List[Any]) -> List[Dict[str, Any]]:
        """
        Execute a list of tool calls and return results.
        
        Args:
            tool_calls: List of tool call objects from Claude's response
            
        Returns:
            List of tool result messages for sending back to Claude.
            Each tool result is a user message with content block(s).
        """
        tool_results = []
        
        for tool_call in tool_calls:
            result = self._execute_single_tool(tool_call)
            # Anthropic API format: tool results are content blocks in a user message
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
    
    def _execute_single_tool(self, tool_call) -> str:
        """Execute a single tool call."""
        import json
        
        # Handle both AdapterToolCall (function.name/arguments) and Mock/Anthropic format (name/input)
        # Check for AdapterToolCall format first (has function attribute with name and arguments)
        func = getattr(tool_call, 'function', None)
        if func is not None:
            func_name = getattr(func, 'name', None)
            func_args = getattr(func, 'arguments', None)
            # Make sure we have actual string values, not Mock objects
            if isinstance(func_name, str) and func_name:
                tool_name = func_name
                arguments = json.loads(func_args) if isinstance(func_args, str) and func_args else {}
            else:
                # function attribute exists but doesn't have valid data, fall through
                tool_name = None
                arguments = {}
        
        # Check for direct name/input format (Anthropic SDK or Mock)
        if not tool_name:
            direct_name = getattr(tool_call, 'name', None)
            direct_input = getattr(tool_call, 'input', None)
            if isinstance(direct_name, str) and direct_name:
                tool_name = direct_name
                arguments = direct_input if direct_input else {}
        
        try:
            if tool_name == "read_file":
                return self._read_file(arguments)
            elif tool_name == "str_replace":
                return self._str_replace(arguments)
            elif tool_name == "create_file":
                return self._create_file(arguments)
            elif tool_name == "delete_file":
                return self._delete_file(arguments)
            elif tool_name == "rename_file":
                return self._rename_file(arguments)
            elif tool_name == "bash":
                return self._bash(arguments)
            elif tool_name == "ssh_exec":
                return self._ssh_exec(arguments)
            elif tool_name == "bash_history":
                return self._bash_history(arguments)
            elif tool_name == "bash_search":
                return self._bash_search(arguments)
            elif tool_name == "ssh_history":
                return self._ssh_history(arguments)
            elif tool_name == "ssh_search":
                return self._ssh_search(arguments)
            else:
                return self.prompts.errors.unknown_tool.format(tool_name=tool_name)
        except Exception as e:
            return self.prompts.errors.tool_execution_error.format(tool_name=tool_name, error=str(e))
    
    def _str_replace(self, args: Dict[str, Any]) -> str:
        """Execute str_replace tool."""
        from aider.editblock import do_replace
        
        path = args["path"]
        old_str = args.get("old_str", "")
        new_str = args.get("new_str", "")
        
        abs_path = self.root / path
        abs_path = abs_path.resolve()
        
        # Check if file exists
        if not abs_path.exists():
            return self.prompts.errors.file_not_exist.format(path=path)
        
        # Read current content
        try:
            current_content = self.io.read_text(str(abs_path))
        except FileOperationError:
            current_content = ""
        
        # Backup before edit
        self.backup_manager.backup_file(str(abs_path))
        
        # Apply edit
        new_content = do_replace(str(abs_path), current_content, old_str, new_str)
        
        if new_content is None:
            # Try to provide helpful error message
            from aider.editblock import find_similar_lines
            similar = find_similar_lines(old_str, current_content, threshold=0.5)
            
            error_msg = self.prompts.errors.search_no_match
            if similar:
                error_msg += "\n\n" + self.prompts.errors.did_you_mean.format(similar=similar)
            return f"Error: {error_msg}"
        
        # Write new content
        self.io.write_text(str(abs_path), new_content)
        
        return self.prompts.ui.successfully_edited.format(path=path)
    
    def _create_file(self, args: Dict[str, Any]) -> str:
        """Execute create_file tool."""
        path = args["path"]
        content = args["content"]
        
        abs_path = self.root / path
        abs_path = abs_path.resolve()
        
        # Check if file already exists
        if abs_path.exists():
            return self.prompts.errors.file_already_exists.format(path=path)
        
        # Create parent directories if needed
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Backup (records that file didn't exist)
        self.backup_manager.backup_file(str(abs_path))
        
        # Write file
        self.io.write_text(str(abs_path), content)
        
        return self.prompts.ui.successfully_created.format(path=path)
    
    def _delete_file(self, args: Dict[str, Any]) -> str:
        """Execute delete_file tool."""
        path = args["path"]
        
        abs_path = self.root / path
        abs_path = abs_path.resolve()
        
        if not abs_path.exists():
            return self.prompts.errors.file_not_exist.format(path=path)
        
        # Backup before delete
        self.backup_manager.backup_file(str(abs_path))
        
        # Delete file
        abs_path.unlink()
        
        return self.prompts.ui.successfully_deleted.format(path=path)
    
    def _rename_file(self, args: Dict[str, Any]) -> str:
        """Execute rename_file tool."""
        old_path = args["old_path"]
        new_path = args["new_path"]
        
        old_abs = (self.root / old_path).resolve()
        new_abs = (self.root / new_path).resolve()
        
        if not old_abs.exists():
            return self.prompts.errors.file_not_exist.format(path=old_path)
        
        if new_abs.exists():
            return self.prompts.errors.file_already_exists.format(path=new_path)
        
        # Backup both (old will be deleted, new will be created)
        self.backup_manager.backup_file(str(old_abs))
        self.backup_manager.backup_file(str(new_abs))
        
        # Rename
        old_abs.rename(new_abs)
        
        return self.prompts.ui.successfully_renamed.format(old_path=old_path, new_path=new_path)
    
    def _read_file(self, args: Dict[str, Any]) -> str:
        """Execute read_file tool."""
        path = args["path"]
        
        abs_path = self.root / path
        abs_path = abs_path.resolve()
        
        # Security check: ensure path is within root
        try:
            abs_path.relative_to(self.root.resolve())
        except ValueError:
            return self.prompts.errors.access_denied.format(path=path)
        
        if not abs_path.exists():
            return self.prompts.errors.file_not_exist.format(path=path)
        
        if not abs_path.is_file():
            return self.prompts.errors.not_a_file.format(path=path)
        
        # Read file content
        try:
            content = self.io.read_text(str(abs_path))
            return content
        except FileOperationError as e:
            return self.prompts.errors.cannot_read.format(path=path, error=str(e))
    
    def _bash(self, args: dict) -> str:
        """Execute bash tool."""
        command = args["command"]
        timeout = args.get("timeout")
        
        # Use injected bash executor or create one
        if self._bash_executor is None:
            self._bash_executor = BashExecutor(self.io, self.root)
        
        return self._bash_executor.execute(command, timeout)
    
    def _get_ssh_executor(self, host: str, user: Optional[str] = None) -> SSHExecutor:
        """Get or create cached SSHExecutor for host."""
        cache_key = f"{user}@{host}" if user else host
        if cache_key not in self._ssh_executors:
            config = SSHConfig(host=host, user=user)
            self._ssh_executors[cache_key] = SSHExecutor(self.io, config, require_confirmation=True)
        return self._ssh_executors[cache_key]
    
    def _ssh_exec(self, args: Dict[str, Any]) -> str:
        """Execute ssh_exec tool for remote SSH command execution."""
        host = args["host"]
        command = args["command"]
        user = args.get("user")
        timeout = args.get("timeout", 60)
        
        executor = self._get_ssh_executor(host, user)
        return executor.execute(command, timeout)
    
    def _bash_history(self, args: Dict[str, Any]) -> str:
        """View bash command history."""
        if self._bash_executor is None:
            return "Error: No bash commands in history yet"
        index = args.get("index", -1)
        return self._bash_executor.view_log(index)
    
    def _bash_search(self, args: Dict[str, Any]) -> str:
        """Search bash command history."""
        if self._bash_executor is None:
            return "Error: No bash commands in history yet"
        pattern = args["pattern"]
        return self._bash_executor.search_history(pattern)
    
    def _ssh_history(self, args: Dict[str, Any]) -> str:
        """View SSH command history."""
        host = args["host"]
        user = args.get("user")
        index = args.get("index", -1)
        
        executor = self._get_ssh_executor(host, user)
        return executor.view_log(index)
    
    def _ssh_search(self, args: Dict[str, Any]) -> str:
        """Search SSH command history."""
        host = args["host"]
        user = args.get("user")
        pattern = args["pattern"]
        
        executor = self._get_ssh_executor(host, user)
        return executor.search_history(pattern)


def convert_tool_calls_to_messages(tool_calls: List[Any]) -> List[Dict[str, Any]]:
    """
    Convert tool calls from Claude's response to message format.
    
    This creates the assistant message containing tool calls
    that should be added to conversation history.
    """
    tool_use_blocks = []
    
    for tool_call in tool_calls:
        tool_use_blocks.append({
            "type": "tool_use",
            "id": tool_call.id,
            "name": tool_call.name,
            "input": tool_call.input
        })
    
    return [{
        "role": "assistant",
        "content": tool_use_blocks
    }]

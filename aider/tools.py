"""
Anthropic SDK Tools — schema definitions for structured file editing and bash execution.

This module defines tool schemas that Claude can call for file operations.
Tool execution lives in tool_processor.py; this file is purely declarations.
"""

from typing import Any, Dict, List

from aider.bash_executor import get_bash_tool, get_bash_history_tool, get_bash_search_tool
from aider.prompts import Prompts
from aider.ssh_executor import get_ssh_exec_tool, get_ssh_history_tool, get_ssh_search_tool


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

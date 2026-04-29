"""Internal runtime models for the staged architecture migration."""

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set


class ToolRequestParseError(ValueError):
    """Raised when a raw tool call cannot be parsed into a typed request."""


@dataclass
class AgentSessionState:
    """Mutable per-session state owned by the runtime."""

    cur_messages: List[Dict[str, Any]] = field(default_factory=list)
    done_messages: List[Dict[str, Any]] = field(default_factory=list)
    partial_response_content: str = ""
    partial_response_tool_call: List[Any] = field(default_factory=list)
    multi_response_content: str = ""
    aider_edited_files: Set[str] = field(default_factory=set)

    def move_back(self, message=None):
        """Archive cur_messages into done_messages, optionally with a followup."""
        from aider.prompts import Prompts

        self.done_messages += self.cur_messages
        if message:
            p = Prompts.get()
            self.done_messages += [
                dict(role="user", content=message),
                dict(role="assistant", content=p.files.ok_reply),
            ]
        self.cur_messages = []


@dataclass
class ToolRequest:
    """Typed tool call request parsed from a provider adapter object."""

    call_id: str
    tool_name: str
    arguments: Dict[str, Any]
    order: int
    category: str
    raw_call: Any

    @classmethod
    def from_tool_call(cls, tc: Any, order: int) -> "ToolRequest":
        """Parse and classify a raw tool call object."""
        function = getattr(tc, "function", None)
        tool_name = getattr(function, "name", None)
        if not tool_name:
            raise ToolRequestParseError("Tool call is missing a function name")

        raw_arguments = getattr(function, "arguments", None)
        arguments = cls._parse_arguments(tool_name, raw_arguments)

        return cls(
            call_id=getattr(tc, "id", ""),
            tool_name=tool_name,
            arguments=arguments,
            order=order,
            category=cls._classify_category(tool_name),
            raw_call=tc,
        )

    @staticmethod
    def _parse_arguments(tool_name: str, raw_arguments: Optional[str]) -> Dict[str, Any]:
        if not raw_arguments:
            return {}

        try:
            arguments = json.loads(raw_arguments)
        except json.JSONDecodeError as exc:
            raise ToolRequestParseError(
                f"Invalid JSON arguments for tool '{tool_name}': {exc.msg}"
            ) from exc

        if not isinstance(arguments, dict):
            raise ToolRequestParseError(
                f"Tool '{tool_name}' arguments must decode to an object"
            )

        return arguments

    @staticmethod
    def _classify_category(tool_name: str) -> str:
        if tool_name == "read_file":
            return "read"
        if tool_name in {"str_replace", "create_file", "delete_file", "rename_file"}:
            return "edit"
        if tool_name in {"bash", "bash_history", "bash_search"}:
            return "bash"
        if tool_name in {"ssh_exec", "ssh_history", "ssh_search"}:
            return "ssh"
        return "mcp"


@dataclass
class FileOpResult:
    """Structured file-operation result for future workspace service migration."""

    operation: str
    path: str
    success: bool
    message: str = ""
    error: Optional[str] = None
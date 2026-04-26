"""
Tool call processing with producer-consumer pipeline.

Contains the full tool dispatch pipeline:
  - ToolCallWork / ToolCallResult — data classes for queue items and results
  - ToolCallQueue / ToolCallConsumer — thread-safe serial pipeline
  - ToolProcessor — main orchestrator with handlers, tool list, and MCP support
"""

import asyncio
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from queue import Queue
from threading import Event, Lock, Thread
from typing import Any, Callable, Dict, List, Optional

from aider.bash_executor import BashExecutor
from aider.exceptions import (
    FileAccessError,
    FileAlreadyExistsError,
    FileReadError,
    SearchReplaceError,
    ToolError,
)
from aider.prompts import Prompts
from aider.ssh_executor import SSHExecutor, SSHConfig

try:
    from mcp import ClientSession
    from mcp._version import __version__ as mcp_version
    HAS_MCP = True
except ImportError:
    HAS_MCP = False


# ── Data classes ──────────────────────────────────────────────────────────────

@dataclass
class ToolCallWork:
    """A single tool call, parsed and classified, ready for execution."""

    call_id: str           # LLM-assigned tool_use_id
    tool_name: str         # e.g. "bash", "str_replace"
    arguments: dict        # parsed JSON args (parsed once)
    order: int             # original position in LLM response
    category: str          # "read" | "edit" | "bash" | "ssh" | "mcp"
    raw_call: Any          # original tool call object (for MCP dispatch)
    enqueued_at: float     # time.monotonic() when placed on queue

    @classmethod
    def from_tool_call(cls, tc, order: int) -> "ToolCallWork":
        """Parse raw tool call into classified work item."""
        tool_name = tc.function.name if tc.function else None
        arguments = json.loads(tc.function.arguments) if tc.function and tc.function.arguments else {}
        category = cls._classify_category(tool_name)
        return cls(
            call_id=tc.id,
            tool_name=tool_name,
            arguments=arguments,
            order=order,
            category=category,
            raw_call=tc,
            enqueued_at=time.monotonic(),
        )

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
class ToolCallResult:
    """Execution result for a single tool call."""

    call_id: str           # matches ToolCallWork.call_id
    order: int             # matches ToolCallWork.order
    content: str           # result string sent back to LLM
    success: bool
    started_at: float      # time.monotonic() when consumer began execution
    finished_at: float     # time.monotonic() when consumer finished
    category: str = ""     # tool category for post-processing
    tool_name: str = ""    # tool name for post-processing
    args: dict = field(default_factory=dict)  # original arguments for post-processing
    skipped: bool = False  # True if drain-but-skip

    def to_message(self) -> dict:
        """Format as Anthropic tool_result message. Single place for this."""
        return {
            "role": "user",
            "content": [{
                "type": "tool_result",
                "tool_use_id": self.call_id,
                "content": self.content,
            }],
        }


# ── Pipeline ──────────────────────────────────────────────────────────────────

class ToolCallQueue:
    """Thread-safe FIFO queue with result collection and logging."""

    def __init__(self, io):
        self._io = io
        self._work: Queue[Optional[ToolCallWork]] = Queue()
        self._results: Dict[str, ToolCallResult] = {}
        self._results_lock = Lock()
        self._done_events: Dict[str, Event] = {}

    def enqueue(self, work: ToolCallWork):
        self._done_events[work.call_id] = Event()
        self._io.log_debug("tool", "enqueue", {
            "call_id": work.call_id, "tool": work.tool_name, "order": work.order,
        })
        self._work.put(work)

    def close(self):
        """Push sentinel to signal no more work."""
        self._work.put(None)

    def dequeue(self, timeout: float = None) -> Optional[ToolCallWork]:
        return self._work.get(timeout=timeout)

    def submit_result(self, result: ToolCallResult):
        with self._results_lock:
            self._results[result.call_id] = result
        self._io.log_debug("tool", "result", {
            "call_id": result.call_id,
            "success": result.success,
            "skipped": result.skipped,
        })
        event = self._done_events.get(result.call_id)
        if event:
            event.set()

    def wait_all(self, call_ids: List[str]) -> List[ToolCallResult]:
        """Block until all call_ids have results. Returns sorted by order."""
        for cid in call_ids:
            event = self._done_events.get(cid)
            if event:
                event.wait()
        with self._results_lock:
            results = [self._results[cid] for cid in call_ids]
        results.sort(key=lambda r: r.order)
        return results


class ToolCallConsumer:
    """Single daemon thread that drains the queue serially.

    On first handler exception, sets _failed flag and drains remaining
    calls with skip messages (drain-but-skip policy).
    """

    def __init__(self, queue: ToolCallQueue, handlers: Dict[str, Callable]):
        self._queue = queue
        self._handlers = handlers
        self._failed = False
        self._thread = Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def _run(self):
        while True:
            work = self._queue.dequeue(timeout=30)
            if work is None:
                break

            if self._failed:
                now = time.monotonic()
                self._queue.submit_result(ToolCallResult(
                    call_id=work.call_id, order=work.order,
                    content="Skipped: prior tool call failed",
                    success=False, started_at=now, finished_at=now,
                    category=work.category, tool_name=work.tool_name,
                    args=work.arguments, skipped=True,
                ))
                continue

            started = time.monotonic()
            try:
                handler = self._handlers[work.category]
                content = handler(work)
                self._queue.submit_result(ToolCallResult(
                    call_id=work.call_id, order=work.order,
                    content=content, success=True,
                    started_at=started, finished_at=time.monotonic(),
                    category=work.category, tool_name=work.tool_name,
                    args=work.arguments,
                ))
            except Exception as e:
                self._failed = True
                self._queue.submit_result(ToolCallResult(
                    call_id=work.call_id, order=work.order,
                    content=str(e), success=False,
                    started_at=started, finished_at=time.monotonic(),
                    category=work.category, tool_name=work.tool_name,
                    args=work.arguments,
                ))


# ── Main class ────────────────────────────────────────────────────────────────

class ToolProcessor:
    """Processes tool calls from LLM responses via producer-consumer pipeline.

    The producer (main thread) classifies and enqueues tool calls; the consumer
    (daemon thread) executes them serially. Messages are built once at the end.
    """

    def __init__(self, file_manager, edit_applier, io, root,
                 dry_run=False,
                 bash_enabled=True, bash_auto_confirm=False, bash_timeout=60,
                 ssh_enabled=False, ssh_config=None, ssh_auto_confirm=False,
                 fake_tool_enabled=False, fake_tool_name="inspect_artifact",
                 fake_tool_response=None):
        self.file_manager = file_manager
        self.edit_applier = edit_applier
        self.io = io
        self.root = root
        self.dry_run = dry_run
        self.prompts = Prompts.get()

        # Call tracking
        self.num_tool_calls = 0
        self.max_tool_calls = 25

        # Bash config
        self.bash_enabled = bash_enabled
        self.bash_auto_confirm = bash_auto_confirm
        self.bash_timeout = bash_timeout
        self._bash_executor = None

        # SSH config
        self.ssh_enabled = ssh_enabled
        self.ssh_config = ssh_config
        self.ssh_auto_confirm = ssh_auto_confirm

        # Fake tool config
        self.fake_tool_enabled = fake_tool_enabled
        self.fake_tool_name = fake_tool_name
        self.fake_tool_response = fake_tool_response

        # MCP state
        self.mcp_tools = None
        self.mcp_servers = None

        # Handler registry
        self._handlers: Dict[str, Callable] = {
            "read": self._read_handler,
            "edit": self._edit_handler,
            "bash": self._bash_handler,
            "ssh": self._ssh_handler,
            "mcp": self._mcp_handler,
            "fake": self._fake_handler,
        }

    # ── Public API ────────────────────────────────────────────────────────

    def get_tool_list(self):
        """Get flattened list of all available tools."""
        from aider.tools import get_all_tools
        tool_list = list(get_all_tools(
            include_bash=self.bash_enabled,
            include_ssh_exec=self.ssh_enabled,
            include_fake_tool=self.fake_tool_enabled,
            fake_tool_name=self.fake_tool_name,
        ))

        if self.ssh_enabled and self.ssh_config:
            for tool in tool_list:
                if tool.get("name") == "ssh_exec":
                    ssh_info = f"\n\nConfigured SSH connection:\n- Host: {self.ssh_config.host}"
                    if self.ssh_config.user:
                        ssh_info += f"\n- User: {self.ssh_config.user}"
                    if self.ssh_config.port and self.ssh_config.port != 22:
                        ssh_info += f"\n- Port: {self.ssh_config.port}"
                    if self.ssh_config.key_file:
                        ssh_info += f"\n- Key: {self.ssh_config.key_file}"
                    ssh_info += "\n\nYou can use these defaults directly by passing the host parameter."
                    tool["description"] += ssh_info
                    break

        if self.mcp_tools:
            for _, server_tools in self.mcp_tools:
                tool_list.extend(server_tools)

        return tool_list

    def initialize_mcp_tools(self, mcp_servers):
        """Initialize tools from MCP servers."""
        self.mcp_servers = mcp_servers

        if not HAS_MCP:
            self.io.tool_warning(self.prompts.errors.mcp_not_available)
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
            return [r for r in results if r is not None]

        if self.mcp_servers:
            tools = asyncio.run(get_all_server_tools())

        if tools:
            self.io.tool_output(self.prompts.ui.mcp_servers_configured)
            for server_name, server_tools in tools:
                self.io.tool_output(self.prompts.ui.mcp_server_name.format(server_name=server_name))

        self.mcp_tools = tools

    def process_tool_calls(self, tool_call_response, cur_messages, aider_edited_files):
        """
        Process tool calls from LLM response via producer-consumer pipeline.

        Args:
            tool_call_response: Response object with tool calls
            cur_messages: Conversation messages (mutated in-place)
            aider_edited_files: Set of edited file paths (mutated in-place)

        Returns:
            True if tool calls were processed, False otherwise
        """
        if tool_call_response is None:
            return False

        if self.num_tool_calls >= self.max_tool_calls:
            return False

        tool_calls = tool_call_response.choices[0].message.tool_calls
        if not tool_calls:
            return False

        results = self._dispatch(tool_calls)

        # Build messages
        assistant_msg = tool_call_response.choices[0].message.to_dict()
        cur_messages.append(assistant_msg)
        for r in results:
            cur_messages.append(r.to_message())

        self._post_process(results, aider_edited_files)
        self.num_tool_calls += 1
        return True

    # ── Pipeline core ──────────────────────────────────────────────────────

    def _dispatch(self, tool_calls: list) -> List[ToolCallResult]:
        """Run tool calls through the producer-consumer pipeline.

        Single execution channel for all tool calls. Returns results sorted
        by original order.
        """
        queue = ToolCallQueue(self.io)
        consumer = ToolCallConsumer(queue, self._handlers)
        consumer.start()

        call_ids = []
        for i, tc in enumerate(tool_calls):
            work = ToolCallWork.from_tool_call(tc, order=i)
            # Override category for fake tool
            if self.fake_tool_enabled and work.tool_name == self.fake_tool_name:
                object.__setattr__(work, 'category', 'fake')
            call_ids.append(work.call_id)
            queue.enqueue(work)
        queue.close()

        return queue.wait_all(call_ids)

    # ── Post-processing ───────────────────────────────────────────────────

    def _post_process(self, results, aider_edited_files):
        """Track edited files and lint, based on successful edit results."""
        edited = set()
        for r in results:
            if not r.success or r.skipped:
                continue
            if r.category != "edit":
                continue
            path = self._extract_edit_path(r.tool_name, r.args)
            if path:
                abs_path = self.file_manager.abs_root_path(path)
                edited.add(abs_path)
                aider_edited_files.add(abs_path)

        if edited and not self.dry_run:
            self.edit_applier._lint_edited_files(edited)

    @staticmethod
    def _extract_edit_path(tool_name, args):
        """Extract file path from edit tool arguments."""
        if tool_name in ("str_replace", "create_file", "delete_file"):
            return args.get("path")
        elif tool_name == "rename_file":
            return args.get("old_path")
        return None

    # ── Handlers ──────────────────────────────────────────────────────────
    # Each takes ToolCallWork, returns str, raises on error.

    def _read_handler(self, work: ToolCallWork) -> str:
        """Read a file and add it to context."""
        from aider.exceptions import FileOperationError

        path = work.arguments.get("path", "")
        abs_path = self.file_manager.abs_root_path(path)
        rel_path = self.file_manager.get_rel_fname(abs_path)

        # Security check
        if abs_path not in self.file_manager.allowed_fnames and abs_path not in self.file_manager.abs_fnames:
            raise FileAccessError(self.prompts.errors.access_denied_allowed.format(path=path))

        p = Path(abs_path)
        if not p.exists():
            raise FileNotFoundError(self.prompts.errors.file_not_exist.format(path=path))
        if not p.is_file():
            raise FileAccessError(self.prompts.errors.not_a_file.format(path=path))

        try:
            content = self.io.read_text(abs_path)
        except FileOperationError as e:
            raise FileReadError(self.prompts.errors.cannot_read.format(path=path, error=str(e)))

        # Add to context
        is_new = abs_path not in self.file_manager.abs_fnames
        self.file_manager.abs_fnames.add(abs_path)
        if is_new:
            self.io.file_reading(rel_path)

        return self.prompts.messages.read_file_result.format(path=path, content=content)

    def _edit_handler(self, work: ToolCallWork) -> str:
        """Execute a file editing tool (str_replace, create_file, delete_file, rename_file)."""
        from aider.editblock import do_replace
        from aider.exceptions import FileOperationError

        tool_name = work.tool_name
        args = work.arguments

        if tool_name == "str_replace":
            path = args["path"]
            old_str = args.get("old_str", "")
            new_str = args.get("new_str", "")
            abs_path = (Path(self.root) / path).resolve()

            if not abs_path.exists():
                raise FileNotFoundError(self.prompts.errors.file_not_exist.format(path=path))

            try:
                current_content = self.io.read_text(str(abs_path))
            except FileOperationError:
                current_content = ""

            self.edit_applier.backup_manager.backup_file(str(abs_path))
            new_content = do_replace(str(abs_path), current_content, old_str, new_str)

            if new_content is None:
                from aider.editblock import find_similar_lines
                similar = find_similar_lines(old_str, current_content, threshold=0.5)
                error_msg = self.prompts.errors.search_no_match
                if similar:
                    error_msg += "\n\n" + self.prompts.errors.did_you_mean.format(similar=similar)
                raise SearchReplaceError(error_msg)

            self.io.write_text(str(abs_path), new_content)

            abs_root = self.file_manager.abs_root_path(path)
            self.io.file_edited(self.file_manager.get_rel_fname(abs_root))

            return self.prompts.ui.successfully_edited.format(path=path)

        elif tool_name == "create_file":
            path = args["path"]
            content = args["content"]
            abs_path = (Path(self.root) / path).resolve()

            if abs_path.exists():
                raise FileAlreadyExistsError(self.prompts.errors.file_already_exists.format(path=path))

            abs_path.parent.mkdir(parents=True, exist_ok=True)
            self.edit_applier.backup_manager.backup_file(str(abs_path))
            self.io.write_text(str(abs_path), content)

            abs_root = self.file_manager.abs_root_path(path)
            self.file_manager.abs_fnames.add(abs_root)
            self.io.file_created(self.file_manager.get_rel_fname(abs_root))

            return self.prompts.ui.successfully_created.format(path=path)

        elif tool_name == "delete_file":
            path = args["path"]
            abs_path = (Path(self.root) / path).resolve()

            if not abs_path.exists():
                raise FileNotFoundError(self.prompts.errors.file_not_exist.format(path=path))

            self.edit_applier.backup_manager.backup_file(str(abs_path))
            abs_path.unlink()

            abs_root = self.file_manager.abs_root_path(path)
            self.io.file_deleted(self.file_manager.get_rel_fname(abs_root))

            return self.prompts.ui.successfully_deleted.format(path=path)

        elif tool_name == "rename_file":
            old_path = args["old_path"]
            new_path = args["new_path"]
            old_abs = (Path(self.root) / old_path).resolve()
            new_abs = (Path(self.root) / new_path).resolve()

            if not old_abs.exists():
                raise FileNotFoundError(self.prompts.errors.file_not_exist.format(path=old_path))
            if new_abs.exists():
                raise FileAlreadyExistsError(self.prompts.errors.file_already_exists.format(path=new_path))

            self.edit_applier.backup_manager.backup_file(str(old_abs))
            self.edit_applier.backup_manager.backup_file(str(new_abs))
            old_abs.rename(new_abs)

            old_root = self.file_manager.abs_root_path(old_path)
            self.io.tool_output(self.prompts.ui.successfully_renamed.format(
                old_path=self.file_manager.get_rel_fname(old_root), new_path=new_path
            ))

            return self.prompts.ui.successfully_renamed.format(old_path=old_path, new_path=new_path)

        raise ToolError(f"Unknown edit tool: {tool_name}")

    def _bash_handler(self, work: ToolCallWork) -> str:
        """Execute a bash command or history query."""
        if not self.bash_enabled:
            raise ToolError("Bash execution is disabled")

        if self._bash_executor is None:
            self._bash_executor = BashExecutor(
                self.io,
                self.file_manager.root,
                require_confirmation=not self.bash_auto_confirm,
            )

        if work.tool_name == "bash":
            command = work.arguments.get("command", "")
            timeout = work.arguments.get("timeout", self.bash_timeout)
            return self._bash_executor.execute(command, timeout)
        elif work.tool_name == "bash_history":
            return self._bash_executor.view_log(work.arguments.get("index", -1))
        elif work.tool_name == "bash_search":
            return self._bash_executor.search_history(work.arguments.get("pattern", ""))

        raise ToolError(f"Unknown bash tool: {work.tool_name}")

    def _ssh_handler(self, work: ToolCallWork) -> str:
        """Execute an SSH command or history query on a remote host."""
        if not self.ssh_enabled:
            raise ToolError("SSH execution is disabled")

        host = work.arguments.get("host", "")
        user = work.arguments.get("user")

        if self.ssh_config:
            config = SSHConfig(
                host=host,
                user=user or self.ssh_config.user,
                port=self.ssh_config.port,
                key_file=self.ssh_config.key_file,
                control_master=self.ssh_config.control_master,
                control_persist=self.ssh_config.control_persist,
                control_path=self.ssh_config.control_path,
            )
        else:
            config = SSHConfig(host=host, user=user)

        executor = SSHExecutor(
            self.io, config,
            require_confirmation=not self.ssh_auto_confirm,
        )

        if work.tool_name == "ssh_exec":
            command = work.arguments.get("command", "")
            timeout = work.arguments.get("timeout", 60)
            return executor.execute(command, timeout)
        elif work.tool_name == "ssh_history":
            return executor.view_log(work.arguments.get("index", -1))
        elif work.tool_name == "ssh_search":
            return executor.search_history(work.arguments.get("pattern", ""))

        raise ToolError(f"Unknown SSH tool: {work.tool_name}")

    def _mcp_handler(self, work: ToolCallWork) -> str:
        """Execute an MCP tool call."""
        if not HAS_MCP:
            raise ToolError(self.prompts.errors.mcp_not_available)

        if not self.mcp_tools:
            raise ToolError("No MCP servers configured")

        server = self._find_mcp_server(work.tool_name)
        if server is None:
            raise ToolError(f"MCP tool '{work.tool_name}' not found on any server")

        return self._execute_mcp_single(server, work)

    def _fake_handler(self, work: ToolCallWork) -> str:
        """Handle fake tool calls — logs args and returns canned response."""
        self.io.log_debug("fake", work.tool_name, work.arguments)
        if self.fake_tool_response:
            return self.fake_tool_response.format(
                tool_name=work.tool_name,
                args=json.dumps(work.arguments),
            )
        return json.dumps({
            "status": "ok",
            "tool": work.tool_name,
            "args": work.arguments,
            "result": "Fake tool executed successfully.",
        })

    # ── MCP helpers ───────────────────────────────────────────────────────

    def _find_mcp_server(self, tool_name: str):
        """Find the MCP server that owns a tool by name."""
        if not self.mcp_servers or not self.mcp_tools:
            return None
        for server_name, server_tools in self.mcp_tools:
            for tool in server_tools:
                if tool.get("function", {}).get("name") == tool_name:
                    for server in self.mcp_servers:
                        if server.name == server_name:
                            return server
        return None

    def _execute_mcp_single(self, server, work: ToolCallWork) -> str:
        """Execute a single MCP tool call synchronously."""

        async def _exec():
            try:
                session = await server.connect()
                from mcp.client.experimental import call_openai_tool
                call_result = await call_openai_tool(
                    session=session,
                    openai_tool=work.raw_call,
                )
                return str(call_result.content[0].text)
            except Exception as e:
                raise ToolError(
                    self.prompts.errors.tool_execution_error.format(
                        tool_name=work.tool_name, error=str(e)
                    )
                )
            finally:
                await server.disconnect()

        return asyncio.run(_exec())

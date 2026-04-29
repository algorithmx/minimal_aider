"""Tool execution runtime owning dispatch, policy, and executor lifecycle."""

import asyncio
import json
import time
from dataclasses import dataclass, field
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
from aider.runtime_types import ToolRequest, ToolRequestParseError
from aider.ssh_executor import SSHConfig, SSHExecutor

try:
    from mcp import ClientSession
    from mcp._version import __version__ as mcp_version

    HAS_MCP = True
except ImportError:
    HAS_MCP = False


@dataclass
class ToolCallWork:
    call_id: str
    tool_name: str
    arguments: dict
    order: int
    category: str
    raw_call: Any
    enqueued_at: float

    @classmethod
    def from_request(cls, request: ToolRequest) -> "ToolCallWork":
        return cls(
            call_id=request.call_id,
            tool_name=request.tool_name,
            arguments=request.arguments,
            order=request.order,
            category=request.category,
            raw_call=request.raw_call,
            enqueued_at=time.monotonic(),
        )


@dataclass
class ToolCallResult:
    call_id: str
    order: int
    content: str
    success: bool
    started_at: float
    finished_at: float
    category: str = ""
    tool_name: str = ""
    args: dict = field(default_factory=dict)
    skipped: bool = False

    def to_message(self) -> dict:
        return {
            "role": "user",
            "content": [{
                "type": "tool_result",
                "tool_use_id": self.call_id,
                "content": self.content,
            }],
        }


class ToolCallQueue:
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
        for cid in call_ids:
            event = self._done_events.get(cid)
            if event:
                event.wait()
        with self._results_lock:
            results = [self._results[cid] for cid in call_ids]
        results.sort(key=lambda r: r.order)
        return results


class ToolCallConsumer:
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


class ToolRuntime:
    def __init__(self, file_manager, edit_applier, io, root,
                 workspace_service=None,
                 dry_run=False,
                 bash_enabled=True, bash_auto_confirm=False, bash_timeout=60,
                 ssh_enabled=False, ssh_config=None, ssh_auto_confirm=False,
                 fake_tool_enabled=False, fake_tool_name="inspect_artifact",
                 fake_tool_response=None):
        self.file_manager = file_manager
        self.edit_applier = edit_applier
        self.io = io
        self.root = root
        self.workspace_service = workspace_service
        self.dry_run = dry_run
        self.prompts = Prompts.get()

        self.num_tool_calls = 0
        self.max_tool_calls = 25

        self.bash_enabled = bash_enabled
        self.bash_auto_confirm = bash_auto_confirm
        self.bash_timeout = bash_timeout
        self._bash_executor = None

        self.ssh_enabled = ssh_enabled
        self.ssh_config = ssh_config
        self.ssh_auto_confirm = ssh_auto_confirm
        self._ssh_executors: Dict[tuple[str, Optional[str]], SSHExecutor] = {}

        self.fake_tool_enabled = fake_tool_enabled
        self.fake_tool_name = fake_tool_name
        self.fake_tool_response = fake_tool_response

        self.mcp_tools = None
        self.mcp_servers = None
        self._mcp_loop = asyncio.new_event_loop()

        self._handlers: Dict[str, Callable] = {
            "read": self._read_handler,
            "edit": self._edit_handler,
            "bash": self._bash_handler,
            "ssh": self._ssh_handler,
            "mcp": self._mcp_handler,
            "fake": self._fake_handler,
        }

    def get_tool_list(self):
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
            tools = self._mcp_loop.run_until_complete(get_all_server_tools())

        if tools:
            self.io.tool_output(self.prompts.ui.mcp_servers_configured)
            for server_name, _server_tools in tools:
                self.io.tool_output(self.prompts.ui.mcp_server_name.format(server_name=server_name))

        self.mcp_tools = tools

    def process_tool_calls(self, tool_call_response, cur_messages, aider_edited_files):
        if tool_call_response is None:
            return False

        if self.num_tool_calls >= self.max_tool_calls:
            return False

        tool_calls = tool_call_response.choices[0].message.tool_calls
        if not tool_calls:
            return False

        results = self._dispatch(tool_calls)
        assistant_msg = tool_call_response.choices[0].message.to_dict()
        cur_messages.append(assistant_msg)
        for result in results:
            cur_messages.append(result.to_message())

        self._post_process(results, aider_edited_files)
        self.num_tool_calls += 1
        return True

    def _dispatch(self, tool_calls: list) -> List[ToolCallResult]:
        queue = ToolCallQueue(self.io)
        consumer = ToolCallConsumer(queue, self._handlers)
        consumer.start()

        call_ids = []
        early_results = []
        for i, tc in enumerate(tool_calls):
            try:
                request = ToolRequest.from_tool_call(tc, order=i)
                if self.fake_tool_enabled and request.tool_name == self.fake_tool_name:
                    request.category = "fake"
                work = ToolCallWork.from_request(request)
                call_ids.append(work.call_id)
                queue.enqueue(work)
            except ToolRequestParseError as error:
                now = time.monotonic()
                tool_name = getattr(getattr(tc, "function", None), "name", "")
                early_results.append(ToolCallResult(
                    call_id=getattr(tc, "id", f"invalid-{i}"),
                    order=i,
                    content=str(error),
                    success=False,
                    started_at=now,
                    finished_at=now,
                    tool_name=tool_name,
                ))
        queue.close()

        results = early_results + queue.wait_all(call_ids)
        results.sort(key=lambda r: r.order)
        return results

    def _post_process(self, results, aider_edited_files):
        edited = set()
        for result in results:
            if not result.success or result.skipped:
                continue
            if result.category != "edit":
                continue
            path = self._extract_edit_path(result.tool_name, result.args)
            if path:
                abs_path = self.file_manager.abs_root_path(path)
                edited.add(abs_path)
                aider_edited_files.add(abs_path)

        if edited and not self.dry_run:
            self.edit_applier._lint_edited_files(edited)

    @staticmethod
    def _extract_edit_path(tool_name, args):
        if tool_name in ("str_replace", "create_file", "delete_file"):
            return args.get("path")
        if tool_name == "rename_file":
            return args.get("old_path")
        return None

    def _read_handler(self, work: ToolCallWork) -> str:
        from aider.exceptions import FileOperationError

        path = work.arguments.get("path", "")
        abs_path = str(self.workspace_service.resolve_path(path))
        rel_path = self.file_manager.get_rel_fname(abs_path)

        if abs_path not in self.file_manager.allowed_fnames and abs_path not in self.file_manager.abs_fnames:
            raise FileAccessError(self.prompts.errors.access_denied_allowed.format(path=path))

        resolved_path = self.workspace_service.resolve_existing_file(path)
        if not resolved_path.is_file():
            raise FileAccessError(self.prompts.errors.not_a_file.format(path=path))

        try:
            content = self.io.read_text(abs_path)
        except FileOperationError as e:
            raise FileReadError(self.prompts.errors.cannot_read.format(path=path, error=str(e)))

        is_new = abs_path not in self.file_manager.abs_fnames
        self.file_manager.abs_fnames.add(abs_path)
        if is_new:
            self.io.file_reading(rel_path)

        return self.prompts.messages.read_file_result.format(path=path, content=content)

    def _edit_handler(self, work: ToolCallWork) -> str:
        from aider.editblock import do_replace
        from aider.exceptions import FileOperationError

        tool_name = work.tool_name
        args = work.arguments

        if tool_name == "str_replace":
            path = args["path"]
            old_str = args.get("old_str", "")
            new_str = args.get("new_str", "")
            abs_path = self.workspace_service.resolve_existing_file(path)

            try:
                current_content = self.workspace_service.read_text(path)
            except FileOperationError:
                current_content = ""

            new_content = do_replace(str(abs_path), current_content, old_str, new_str)

            if new_content is None:
                from aider.editblock import find_similar_lines

                similar = find_similar_lines(old_str, current_content, threshold=0.5)
                error_msg = self.prompts.errors.search_no_match
                if similar:
                    error_msg += "\n\n" + self.prompts.errors.did_you_mean.format(similar=similar)
                raise SearchReplaceError(error_msg)

            if self.dry_run:
                return self.prompts.ui.successfully_edited.format(path=path)

            self.edit_applier.backup_manager.backup_file(str(abs_path))
            self.workspace_service.write_text(path, new_content)
            self.io.file_edited(self.file_manager.get_rel_fname(str(abs_path)))
            return self.prompts.ui.successfully_edited.format(path=path)

        if tool_name == "create_file":
            path = args["path"]
            content = args["content"]
            abs_path = self.workspace_service.resolve_for_create(path)

            if abs_path.exists():
                raise FileAlreadyExistsError(self.prompts.errors.file_already_exists.format(path=path))

            if self.dry_run:
                return self.prompts.ui.successfully_created.format(path=path)

            self.edit_applier.backup_manager.backup_file(str(abs_path))
            self.workspace_service.write_text(path, content)
            self.file_manager.abs_fnames.add(str(abs_path))
            self.io.file_created(self.file_manager.get_rel_fname(str(abs_path)))
            return self.prompts.ui.successfully_created.format(path=path)

        if tool_name == "delete_file":
            path = args["path"]
            abs_path = self.workspace_service.resolve_existing_file(path)

            if self.dry_run:
                return self.prompts.ui.successfully_deleted.format(path=path)

            self.edit_applier.backup_manager.backup_file(str(abs_path))
            self.workspace_service.delete_file(path)
            self.io.file_deleted(self.file_manager.get_rel_fname(str(abs_path)))
            return self.prompts.ui.successfully_deleted.format(path=path)

        if tool_name == "rename_file":
            old_path = args["old_path"]
            new_path = args["new_path"]
            old_abs = self.workspace_service.resolve_existing_file(old_path)
            new_abs = self.workspace_service.resolve_for_create(new_path)

            if new_abs.exists():
                raise FileAlreadyExistsError(self.prompts.errors.file_already_exists.format(path=new_path))

            if self.dry_run:
                return self.prompts.ui.successfully_renamed.format(old_path=old_path, new_path=new_path)

            self.edit_applier.backup_manager.backup_file(str(old_abs))
            self.edit_applier.backup_manager.backup_file(str(new_abs))
            self.workspace_service.rename_file(old_path, new_path)
            self.io.tool_output(self.prompts.ui.successfully_renamed.format(
                old_path=self.file_manager.get_rel_fname(str(old_abs)), new_path=new_path
            ))
            return self.prompts.ui.successfully_renamed.format(old_path=old_path, new_path=new_path)

        raise ToolError(f"Unknown edit tool: {tool_name}")

    def _bash_handler(self, work: ToolCallWork) -> str:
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
        if work.tool_name == "bash_history":
            return self._bash_executor.view_log(work.arguments.get("index", -1))
        if work.tool_name == "bash_search":
            return self._bash_executor.search_history(work.arguments.get("pattern", ""))

        raise ToolError(f"Unknown bash tool: {work.tool_name}")

    def _ssh_handler(self, work: ToolCallWork) -> str:
        if not self.ssh_enabled:
            raise ToolError("SSH execution is disabled")

        host = work.arguments.get("host", "")
        user = work.arguments.get("user")
        executor = self._get_ssh_executor(host, user)

        if work.tool_name == "ssh_exec":
            command = work.arguments.get("command", "")
            timeout = work.arguments.get("timeout", 60)
            return executor.execute(command, timeout)
        if work.tool_name == "ssh_history":
            return executor.view_log(work.arguments.get("index", -1))
        if work.tool_name == "ssh_search":
            return executor.search_history(work.arguments.get("pattern", ""))

        raise ToolError(f"Unknown SSH tool: {work.tool_name}")

    def _get_ssh_executor(self, host: str, user: Optional[str]) -> SSHExecutor:
        cache_key = (host, user or (self.ssh_config.user if self.ssh_config else None))
        executor = self._ssh_executors.get(cache_key)
        if executor is not None:
            return executor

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
            self.io,
            config,
            require_confirmation=not self.ssh_auto_confirm,
        )
        self._ssh_executors[cache_key] = executor
        return executor

    def _mcp_handler(self, work: ToolCallWork) -> str:
        if not HAS_MCP:
            raise ToolError(self.prompts.errors.mcp_not_available)

        if not self.mcp_tools:
            raise ToolError("No MCP servers configured")

        server = self._find_mcp_server(work.tool_name)
        if server is None:
            raise ToolError(f"MCP tool '{work.tool_name}' not found on any server")

        return self._execute_mcp_single(server, work)

    def _fake_handler(self, work: ToolCallWork) -> str:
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

    def _find_mcp_server(self, tool_name: str):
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

        return self._mcp_loop.run_until_complete(_exec())
"""
Tool call dispatch: read_file, file editing tools, and MCP server tools.

Extracted from Coder to isolate tool-processing responsibilities.
"""

import asyncio
import json
from pathlib import Path

try:
    from mcp import ClientSession
    from mcp._version import __version__ as mcp_version
    HAS_MCP = True
except ImportError:
    HAS_MCP = False

from aider.exceptions import FileOperationError
from aider.tools import get_file_editing_tools, get_all_tools, ToolExecutor
from aider.bash_executor import BashExecutor
from aider.ssh_executor import SSHExecutor, SSHConfig
from aider.prompts import Prompts


class ToolProcessor:
    """Dispatches tool calls from LLM responses to appropriate handlers."""

    def __init__(self, file_manager, edit_applier, io, root, dry_run=False, tool_executor=None,
                 bash_enabled=True, bash_auto_confirm=False, bash_timeout=60,
                 ssh_enabled=False, ssh_config=None, ssh_auto_confirm=False):
        self.file_manager = file_manager
        self.edit_applier = edit_applier
        self.io = io
        self.root = root
        self.dry_run = dry_run
        self.mcp_tools = None
        self.mcp_servers = None
        self.num_tool_calls = 0
        self.max_tool_calls = 25
        self.prompts = Prompts.get()
        self._tool_executor = tool_executor
        
        # Bash tool configuration
        self.bash_enabled = bash_enabled
        self.bash_auto_confirm = bash_auto_confirm
        self.bash_timeout = bash_timeout
        self._bash_executor = None
        
        # SSH tool configuration
        self.ssh_enabled = ssh_enabled
        self.ssh_config = ssh_config
        self.ssh_auto_confirm = ssh_auto_confirm
        self._ssh_executor = None

    def get_tool_list(self):
        """Get flattened list of all tools including MCP, file editing, bash, and ssh tools."""
        tool_list = []

        # Add file editing tools and optionally bash/ssh_exec
        tool_list.extend(get_all_tools(
            include_bash=self.bash_enabled,
            include_ssh_exec=self.ssh_enabled
        ))

        # Annotate ssh_exec tool with configured SSH details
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

        # Add MCP tools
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
                self.io.tool_warning(
                    f"Error initializing MCP server {server.name}:\n{e}"
                )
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
            self.io.tool_output(self.prompts.ui.mcp_servers_configured)
            for server_name, server_tools in tools:
                self.io.tool_output(self.prompts.ui.mcp_server_name.format(server_name=server_name))

        self.mcp_tools = tools

    def process_tool_calls(self, tool_call_response, cur_messages, aider_edited_files):
        """
        Process tool calls from both file editing tools and MCP servers.

        Args:
            tool_call_response: Response object with tool calls
            cur_messages: List of current conversation messages (mutated in-place)
            aider_edited_files: Set of edited files (mutated in-place)

        Returns:
            True if tool calls were processed, False otherwise
        """
        if tool_call_response is None:
            return False

        tool_calls = tool_call_response.choices[0].message.tool_calls

        # Log tool calls being processed
        tool_calls_data = []
        for tc in tool_calls:
            tool_calls_data.append({
                "id": tc.id,
                "name": tc.function.name if tc.function else None,
                "arguments": tc.function.arguments if tc.function else None
            })
        self.io.log_debug("tool", "tool_call", tool_calls_data)

        # Separate file editing tools, read_file tools, bash tools, ssh tools, and MCP tools
        file_editing_calls = []
        read_file_calls = []
        bash_calls = []
        ssh_calls = []
        mcp_calls = []

        file_tool_names = {'str_replace', 'create_file', 'delete_file', 'rename_file'}

        for tc in tool_calls:
            if tc.function and tc.function.name == 'read_file':
                read_file_calls.append(tc)
            elif tc.function and tc.function.name in file_tool_names:
                file_editing_calls.append(tc)
            elif tc.function and tc.function.name == 'bash':
                bash_calls.append(tc)
            elif tc.function and tc.function.name == 'ssh_exec':
                ssh_calls.append(tc)
            else:
                mcp_calls.append(tc)

        # Process read_file tools (add files to context)
        if read_file_calls and self.num_tool_calls < self.max_tool_calls:
            tool_results = self._process_read_file_calls(read_file_calls)

            # Add assistant message with tool calls
            assistant_msg = tool_call_response.choices[0].message.to_dict()
            cur_messages.append(assistant_msg)

            # Add tool results
            for result in tool_results:
                cur_messages.append(result)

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
                return self.process_tool_calls(remaining_response, cur_messages, aider_edited_files)

            return True

        # Process file editing tools
        if file_editing_calls and self.num_tool_calls < self.max_tool_calls:
            edited, tool_results = self.apply_tool_calls(file_editing_calls)

            # Add assistant message with tool calls
            assistant_msg = tool_call_response.choices[0].message.to_dict()
            cur_messages.append(assistant_msg)

            # Add tool results
            for result in tool_results:
                cur_messages.append(result)

            if edited:
                aider_edited_files.update(edited)

            self.num_tool_calls += 1

            # If there are also bash, ssh, or MCP calls, continue processing
            if bash_calls:
                remaining_calls = bash_calls + ssh_calls + mcp_calls
                remaining_response = type('obj', (object,), {
                    'choices': [type('obj', (object,), {
                        'message': type('obj', (object,), {
                            'tool_calls': remaining_calls,
                            'to_dict': lambda: assistant_msg
                        })()
                    })()]
                })()
                return self.process_tool_calls(remaining_response, cur_messages, aider_edited_files)
            
            if ssh_calls:
                return self._process_ssh_calls(ssh_calls, tool_call_response, cur_messages, aider_edited_files)
            
            if mcp_calls:
                return self._process_mcp_tool_calls(mcp_calls, tool_call_response, cur_messages)

            return True

        # Process bash tools
        if bash_calls and self.num_tool_calls < self.max_tool_calls and self.bash_enabled:
            tool_results = self._process_bash_calls(bash_calls)

            # Add assistant message with tool calls
            assistant_msg = tool_call_response.choices[0].message.to_dict()
            cur_messages.append(assistant_msg)

            # Add tool results
            for result in tool_results:
                cur_messages.append(result)

            self.num_tool_calls += 1

            # If there are also ssh or MCP calls, continue processing
            if ssh_calls:
                return self._process_ssh_calls(ssh_calls, tool_call_response, cur_messages, aider_edited_files)
            
            if mcp_calls:
                return self._process_mcp_tool_calls(mcp_calls, tool_call_response, cur_messages)

            return True

        # Process ssh_exec tools
        if ssh_calls and self.num_tool_calls < self.max_tool_calls and self.ssh_enabled:
            return self._process_ssh_calls(ssh_calls, tool_call_response, cur_messages, aider_edited_files)

        # Process MCP tools
        if mcp_calls:
            return self._process_mcp_tool_calls(mcp_calls, tool_call_response, cur_messages)

        return False

    def _process_read_file_calls(self, read_file_calls):
        """Process read_file tool calls - add files to context."""
        tool_results = []

        for tool_call in read_file_calls:
            args = json.loads(tool_call.function.arguments) if tool_call.function.arguments else {}
            path = args.get("path", "")
            abs_path = self.file_manager.abs_root_path(path)
            rel_path = self.file_manager.get_rel_fname(abs_path)

            # Security check: file must be in allowed_fnames
            if abs_path not in self.file_manager.allowed_fnames and abs_path not in self.file_manager.abs_fnames:
                result = self.prompts.errors.access_denied_allowed.format(path=path)
            elif not Path(abs_path).exists():
                result = self.prompts.errors.file_not_exist.format(path=path)
            elif not Path(abs_path).is_file():
                result = self.prompts.errors.not_a_file.format(path=path)
            else:
                # Read file content
                try:
                    content = self.io.read_text(abs_path)
                    # Add file to active context
                    is_new = abs_path not in self.file_manager.abs_fnames
                    self.file_manager.abs_fnames.add(abs_path)
                    result = self.prompts.messages.read_file_result.format(path=path, content=content)
                    # Show output
                    if is_new:
                        self.io.file_reading(rel_path)
                except FileOperationError as e:
                    result = self.prompts.errors.cannot_read.format(path=path, error=str(e))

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

        # Log tool results
        self.io.log_debug("tool", "tool_result", tool_results)

        return tool_results

    def _process_bash_calls(self, bash_calls):
        """Process bash tool calls - execute shell commands."""
        tool_results = []
        
        # Create bash executor if needed
        if self._bash_executor is None:
            self._bash_executor = BashExecutor(
                self.io,
                self.file_manager.root,
                require_confirmation=not self.bash_auto_confirm
            )

        for tool_call in bash_calls:
            args = json.loads(tool_call.function.arguments) if tool_call.function.arguments else {}
            command = args.get("command", "")
            timeout = args.get("timeout", self.bash_timeout)

            # Execute the command
            result = self._bash_executor.execute(command, timeout)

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

        # Log tool results
        self.io.log_debug("tool", "tool_result", tool_results)

        return tool_results

    def _process_ssh_calls(self, ssh_calls, tool_call_response, cur_messages, aider_edited_files):
        """Process ssh_exec tool calls - execute commands on remote hosts."""
        if ssh_calls and self.num_tool_calls < self.max_tool_calls and self.ssh_enabled:
            tool_results = self._process_ssh_exec_calls(ssh_calls)

            # Add assistant message with tool calls
            assistant_msg = tool_call_response.choices[0].message.to_dict()
            cur_messages.append(assistant_msg)

            # Add tool results
            for result in tool_results:
                cur_messages.append(result)

            self.num_tool_calls += 1

            return True
        elif self.num_tool_calls >= self.max_tool_calls:
            self.io.tool_warning(self.prompts.ui.only_n_tool_calls.format(max=self.max_tool_calls))
            return False

        return False

    def _process_ssh_exec_calls(self, ssh_calls):
        """Execute ssh_exec tool calls on remote hosts."""
        tool_results = []

        for tool_call in ssh_calls:
            args = json.loads(tool_call.function.arguments) if tool_call.function.arguments else {}
            host = args.get("host", "")
            command = args.get("command", "")
            user = args.get("user")
            timeout = args.get("timeout", 60)

            # Create config with defaults from CLI if available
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

            # Create executor
            executor = SSHExecutor(
                self.io,
                config,
                require_confirmation=not self.ssh_auto_confirm
            )

            # Execute
            result = executor.execute(command, timeout)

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

        # Log tool results
        self.io.log_debug("tool", "tool_result", tool_results)

        return tool_results

    def _process_mcp_tool_calls(self, mcp_calls, tool_call_response, cur_messages):
        """Process MCP server tool calls."""
        server_tool_calls = self._gather_server_tool_calls(mcp_calls)

        if server_tool_calls and self.num_tool_calls < self.max_tool_calls:
            self._print_tool_call_info(server_tool_calls)

            if self.io.confirm_ask("Run MCP tools?"):
                tool_responses = self._execute_tool_calls(server_tool_calls)

                # Only add the message if not already added
                if not any(m.get('role') == 'assistant' and m.get('tool_calls') for m in cur_messages[-2:]):
                    cur_messages.append(tool_call_response.choices[0].message.to_dict())

                for tool_response in tool_responses:
                    cur_messages.append(tool_response)

                self.num_tool_calls += 1
                return True
        elif self.num_tool_calls >= self.max_tool_calls:
            self.io.tool_warning(self.prompts.ui.only_n_tool_calls.format(max=self.max_tool_calls))
            return False

        return False

    def _print_tool_call_info(self, server_tool_calls):
        """Print information about MCP tool calls."""
        self.io.tool_output(self.prompts.ui.mcp_tools_title, bold=True)

        for server, tool_calls in server_tool_calls.items():
            for tool_call in tool_calls:
                self.io.tool_output(self.prompts.ui.mcp_tool_call.format(tool_name=tool_call.function.name))
                self.io.tool_output(self.prompts.ui.mcp_tool_args.format(args=tool_call.function.arguments))
                self.io.tool_output(self.prompts.ui.mcp_server.format(server_name=server.name))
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
            self.io.tool_warning(self.prompts.errors.mcp_not_available)
            return tool_responses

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
                        tool_error = self.prompts.errors.tool_execution_error.format(
                            tool_name=tool_call.function.name, error=str(e)
                        )
                        # Report tool execution failure
                        self.io.tool_execution_failed(tool_call.function.name, str(e))
                        tool_responses.append(
                            {"role": "tool", "tool_call_id": tool_call.id, "content": tool_error}
                        )
            except Exception as e:
                connection_error = self.prompts.errors.mcp_connection_error.format(
                    server_name=server.name, error=str(e)
                )
                # Report MCP connection failure for all tools in this server
                for tool_call in tool_calls_list:
                    self.io.tool_execution_failed(tool_call.function.name, f"MCP connection error: {str(e)}")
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

        # Log MCP tool results
        self.io.log_debug("tool", "tool_result", tool_responses)

        return tool_responses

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

        # Create bash executor if needed
        if self._bash_executor is None:
            self._bash_executor = BashExecutor(
                self.io, 
                self.file_manager.root,
                require_confirmation=not self.bash_auto_confirm
            )
        
        # Use injected executor or create new
        executor = self._tool_executor or ToolExecutor(
            self.io, self.edit_applier.backup_manager, self.file_manager.root,
            bash_executor=self._bash_executor
        )

        # Execute tools
        tool_results = executor.execute_tool_calls(tool_calls)

        # Log file editing tool calls and results
        file_edit_data = []
        for tool_call in tool_calls:
            if tool_call.function:
                file_edit_data.append({
                    "name": tool_call.function.name,
                    "arguments": tool_call.function.arguments
                })
        if file_edit_data:
            self.io.log_debug("tool", "tool_call", file_edit_data)
            self.io.log_debug("tool", "tool_result", tool_results)

        # Collect edited files and show output
        edited = set()
        for tool_call in tool_calls:
            tool_name = tool_call.function.name
            if tool_name in ('str_replace', 'create_file', 'delete_file', 'rename_file'):
                tool_input = json.loads(tool_call.function.arguments) if tool_call.function.arguments else {}
                path = tool_input.get('path') or tool_input.get('old_path')
                if path:
                    abs_path = self.file_manager.abs_root_path(path)
                    rel_path = self.file_manager.get_rel_fname(abs_path)
                    edited.add(abs_path)

                    # Show output for file operations
                    if tool_name == 'create_file':
                        self.io.file_created(rel_path)
                        self.file_manager.abs_fnames.add(abs_path)
                    elif tool_name == 'str_replace':
                        self.io.file_edited(rel_path)
                    elif tool_name == 'delete_file':
                        self.io.file_deleted(rel_path)
                    elif tool_name == 'rename_file':
                        new_path = tool_input.get('new_path')
                        if new_path:
                            self.io.tool_output(self.prompts.ui.successfully_renamed.format(
                                old_path=rel_path, new_path=new_path
                            ))

        # Lint edited files
        if edited and not self.dry_run:
            self.edit_applier._lint_edited_files(edited)

        return edited, tool_results

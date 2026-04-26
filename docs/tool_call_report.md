# Aider Tool Call Architecture Report

## Overview

Aider implements two distinct mechanisms for executing shell commands:

1. **Shell Command Suggestion System** - LLM suggests commands in code blocks, which are parsed and executed
2. **MCP (Model Context Protocol) Tool Calls** - LLM invokes tools via function/tool call APIs

## Architecture Overview

### 1. Shell Command Suggestion System

This is the primary mechanism for running bash commands in Aider.

**Key Files:**
- `aider/coders/base_coder.py` - Main orchestrator
- `aider/coders/editblock_coder.py` - Parses shell commands from LLM responses
- `aider/run_cmd.py` - Executes shell commands
- `aider/coders/shell.py` - Prompts for shell command suggestions

**Flow:**

```
LLM Response → Parse shell code blocks → Store in shell_commands → User confirmation → Execute via run_cmd()
```

**Critical Details:**

1. **Command Extraction** (`editblock_coder.py`, lines 439-530):
   - Parses LLM responses for shell code blocks with markers like:
     - ```bash, ```sh, ```shell, ```cmd, ```batch, ```powershell, etc.
   - Extracts commands from these blocks
   - Stores them in `self.shell_commands` list

2. **Command Execution** (`base_coder.py`, lines 2646-2690):
   - `run_shell_commands()` method iterates through `self.shell_commands`
   - Uses `ConfirmGroup` to batch confirm multiple commands
   - Calls `handle_shell_commands()` which prompts user for confirmation
   - Executes via `run_cmd()` from `aider/run_cmd.py`

3. **Command Execution Engine** (`run_cmd.py`):
   - **pexpect** (Unix-like systems): For interactive shell with real-time output
   - **subprocess** (Windows/fallback): For non-interactive execution
   - Real-time output streaming to console
   - Returns exit status and combined stdout/stderr

4. **Prompt Engineering** (`aider/coders/shell.py`):
   - System prompt instructs LLM to suggest shell commands in code blocks
   - Examples include: opening browsers, running tests, installing dependencies
   - Commands run from project root directory

### 2. MCP (Model Context Protocol) Tool Calls

This is a newer mechanism for invoking external tools via MCP servers.

**Key Files:**
- `aider/coders/base_coder.py` - Tool call processing
- `aider/mcp/server.py` - MCP server client implementation
- `aider/mcp/__init__.py` - MCP server loading

**Flow:**

```
LLM Response → Parse tool_calls → Group by MCP server → Execute via MCP client → Return results
```

**Critical Details:**

1. **Tool Call Processing** (`base_coder.py`, lines 1653-1770):
   - `process_tool_calls()` checks if LLM response contains tool calls
   - `_gather_server_tool_calls()` groups tool calls by MCP server
   - `_execute_tool_calls()` executes all tool calls concurrently using asyncio
   - Results are added to chat history as tool responses

2. **MCP Server Connection** (`mcp/server.py`):
   - Uses `mcp` library's `ClientSession` and `stdio_client`
   - Connects to MCP servers via stdio transport
   - Supports async connection/disconnection with cleanup

3. **Tool Call Storage** (`base_coder.py`, lines 115-116):
   - `partial_response_tool_call = []` - Accumulates streaming tool call chunks
   - `partial_response_function_call = {}` - Stores function call arguments

4. **Streaming Processing** (`base_coder.py`, lines 2108-2130):
   - Chunks with `tool_calls` are accumulated
   - `litellm.stream_chunk_builder()` reconstructs complete tool call response
   - User confirmation required before executing tools

## Critical Implementation Details

### Shell Command System

1. **Command Parsing** (`editblock_coder.py`, lines 460-480):
   ```python
   shell_starts = [
       "```bash", "```sh", "```shell", "```cmd", 
       "```batch", "```powershell", "```ps1", ...
   ]
   ```
   - Detects shell code blocks in LLM response
   - Extracts commands until closing ``` marker

2. **User Confirmation** (`base_coder.py`, lines 2662-2685):
   - Uses `ConfirmGroup` for batch confirmation
   - `explicit_yes_required=True` for safety
   - Commands added to input history as `/run <command>`

3. **Execution Environment** (`run_cmd.py`):
   - Uses `SHELL` environment variable or `/bin/sh` as default
   - Windows: Detects parent process (PowerShell/CMD) for compatibility
   - Real-time output streaming with unbuffered reads

### MCP Tool System

1. **Tool Call Accumulation** (`base_coder.py`, lines 2121-2130):
   ```python
   if chunk.choices[0].delta.tool_calls:
       self.partial_response_tool_call.append(chunk)
   ```

2. **Tool Execution** (`base_coder.py`, lines 1723-1770):
   - Async execution with `asyncio.gather()` for concurrent tool calls
   - Error handling per tool call with individual error messages
   - Results formatted as tool response messages with `tool_call_id`

3. **Tool Discovery** (`base_coder.py`, lines 1772-1800):
   - `initialize_mcp_tools()` loads tools from all configured MCP servers
   - Uses `experimental_mcp_client.load_mcp_tools()` to get OpenAI-formatted tools
   - Tools stored as `(server_name, tools)` tuples in `self.mcp_tools`

## Security Considerations

1. **Shell Commands**:
   - User must explicitly confirm each command execution
   - Commands run with user's permissions
   - No sandboxing or isolation

2. **MCP Tools**:
   - User must confirm tool execution
   - Tools run via MCP server's own security model
   - Connection errors handled gracefully

## Key Differences

| Aspect | Shell Commands | MCP Tools |
|--------|----------------|-----------|
| **Trigger** | Code blocks in LLM response | Function/tool call API |
| **Confirmation** | Per-command or batch | Single confirmation for all tools |
| **Execution** | Direct subprocess/pexpect | Via MCP server connection |
| **Output** | Real-time streaming to console | Returned as tool response content |
| **Use Case** | General shell operations | Specialized external tools |

## Integration Points

1. **Main Loop** (`base_coder.py`, lines 1569-1640):
   - After applying edits, calls `run_shell_commands()`
   - After tool calls, continues with `run(with_message="Continue...")`

2. **Chat History**:
   - Shell command output added as user message with formatted prompt
   - Tool call responses added as `{"role": "tool", "tool_call_id": ..., "content": ...}`

3. **Command History**:
   - Shell commands added to input history as `/run <command>`
   - Allows user to re-run commands later

## Configuration

- `suggest_shell_commands=True` (default) - Enable shell command suggestions
- `mcp_servers` / `mcp_servers_file` - Configure MCP servers
- `max_tool_calls=25` - Limit MCP tool call iterations

## Summary

Aider's tool call system is dual-pronged:
- **Shell commands** are extracted from natural language responses and executed with user confirmation
- **MCP tools** use structured function calling APIs for specialized external tools

Both systems prioritize user safety through explicit confirmation, with shell commands being more flexible and MCP tools being more structured and secure.

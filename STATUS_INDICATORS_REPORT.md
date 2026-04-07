# Status Indicators Comprehensive Report

## Overview

This document provides a comprehensive reference for all status indicators in the minimal_aider codebase, including their triggering conditions, colors, and locations in the code.

## Status Indicator Categories

### 1. File Operation Messages

| Indicator | Color | Method | Triggering Conditions |
|-----------|-------|--------|----------------------|
| `[read]` | Bright Blue | `io.file_reading(filepath)` | When `read_file` tool successfully reads a file that wasn't already in the active context. Triggered in `tool_processor.py:_process_read_file_calls()` at line 288. |
| `[added]` | Green | `io.file_added(filepath)` | When `/add` command successfully adds a file to the active context. Triggered in `slash_command_handler.py:_cmd_add()` at line 112. |
| `[dropped]` | Yellow | `io.file_dropped(filepath)` | When `/drop` command removes a file from the active context. Triggered in `slash_command_handler.py:_cmd_drop()` at line 128. Also triggered in `file_manager.py` when files are removed. |
| `[created]` | Green | `io.file_created(filepath)` | When `create_file` tool successfully creates a new file. Triggered in `tool_processor.py:apply_tool_calls()` at line 591. |
| `[edited]` | Green | `io.file_edited(filepath)` | When `str_replace` tool successfully edits a file. Triggered in `tool_processor.py:apply_tool_calls()` at line 594. |
| `[deleted]` | Red | `io.file_deleted(filepath)` | When `delete_file` tool successfully deletes a file. Triggered in `tool_processor.py:apply_tool_calls()` at line 596. |

### 2. Context Messages

| Indicator | Color | Method | Triggering Conditions |
|-----------|-------|--------|----------------------|
| `[system]` | Cyan | `io.files_allowed(count)` | On startup, when files are specified via CLI and added to the allowed list. Triggered in `coder.py:__init__()` at line 243. |
| `[context]` | Cyan | `io.files_in_context(count)` | Shows the number of files currently in the conversation context. |

### 3. LLM Status Messages

| Indicator | Color | Method | Triggering Conditions |
|-----------|-------|--------|----------------------|
| `[llm]` | Bright Magenta | `io.llm_request(sent_tokens)` | Immediately before sending messages to LLM. Shows token count of messages being sent. Triggered in `stream_handler.py:send()` at line 43. |
| `[llm]` | Bright Magenta | `io.llm_waiting()` | Immediately after `llm_request`, indicates waiting for LLM response. Triggered in `stream_handler.py:send()` at line 46. |
| `[llm]` | Bright Magenta | `io.llm_response(received_tokens)` | After receiving complete response from LLM. Shows token count received. Triggered in `stream_handler.py:send()` finally block at line 107. |
| `[llm]` | Yellow | `io.llm_empty_response()` | **Implicit Failure**: When stream completes but no content or tool calls were received. Triggered in `stream_handler.py:send()` at line 105. |
| `[llm]` | Yellow | `io.llm_stream_incomplete()` | **Implicit Failure**: When streaming ends without a `finish_reason` signal. Triggered in `stream_handler.py:show_send_output_stream()` at line 168. |
| `[thinking]` | Bright Yellow | `io.llm_thinking()` | When model starts outputting reasoning/thinking content (e.g., Claude's extended thinking). Triggered in `stream_handler.py:show_send_output_stream()` at line 143. |
| `[thinking]` | Bright Yellow | `io.llm_thinking_complete()` | When model finishes reasoning/thinking and starts outputting actual content. Triggered in `stream_handler.py:show_send_output_stream()` at line 149. |

### 4. API/Retry Failure Messages

| Indicator | Color | Method | Triggering Conditions |
|-----------|-------|--------|----------------------|
| `[api]` | Yellow | `io.api_error(error, will_retry=True, delay)` | When API error occurs but will retry. Shows error and retry delay. Triggered in `agentic_loop.py:run()` at line 85. |
| `[api]` | Red | `io.api_error(error, will_retry=False)` | When API error occurs and will NOT retry (final error). Triggered in `agentic_loop.py:run()` at line 85 (when `should_retry=False`). |
| `[retry]` | Red | `io.retry_exhausted(error)` | When retry limit reached (delay > RETRY_TIMEOUT) or unexpected error occurs. Triggered in `agentic_loop.py:run()` at lines 79 and 117. |
| `[api]` | Red | `io.token_limit_hit("context_window", tokens)` | When `ContextWindowExceededError` is received from API. Triggered in `agentic_loop.py:run()` at line 68. |
| `[api]` | Red | `io.token_limit_hit("output_limit")` | When `FinishReasonLength` exception occurs (output token limit hit). Triggered in `agentic_loop.py:run()` at line 97. |

### 5. Tool Failure Messages

| Indicator | Color | Method | Triggering Conditions |
|-----------|-------|--------|----------------------|
| `[tool]` | Red | `io.tool_execution_failed(tool_name, error)` | When MCP tool execution fails with an exception. Triggered in `tool_processor.py:_execute_tool_calls()` at line 497. |
| `[tool]` | Red | `io.tool_execution_failed(tool_name, error)` | When MCP server connection fails. Triggered in `tool_processor.py:_execute_tool_calls()` at line 507. |
| `[api]` | Red | `io.stream_error(error)` | When stream processing breaks with an exception. Triggered in `stream_handler.py:show_send_output_stream()` at line 176. |

### 6. General Status Messages

| Indicator | Color | Method | Triggering Conditions |
|-----------|-------|--------|----------------------|
| `[action]` | Bright Cyan | `io.action(msg)` | General action in progress indicator (currently used for various actions). |
| `[success]` | Green | `io.success(msg)` | Success confirmation messages. |
| `[info]` | Cyan | `io.info(msg)` | Informational messages (e.g., file already in context). Used in `slash_command_handler.py` at line 85. |

## Prefix Constants

All prefix labels are defined in `aider/prompts.py` under the `ui` namespace:

```python
ns.prefix_read = "read"
ns.prefix_added = "added"
ns.prefix_dropped = "dropped"
ns.prefix_created = "created"
ns.prefix_edited = "edited"
ns.prefix_deleted = "deleted"
ns.prefix_system = "system"
ns.prefix_context = "context"
ns.prefix_llm = "llm"
ns.prefix_api = "api"
ns.prefix_retry = "retry"
ns.prefix_tool = "tool"
ns.prefix_thinking = "thinking"
ns.prefix_bash = "bash"
```

## Message Templates

All message templates are defined in `aider/prompts.py`:

```python
# LLM Status
ns.llm_sent_tokens = "sent {tokens} tokens"
ns.llm_waiting = "waiting for reply..."
ns.llm_received_tokens = "received {tokens} tokens"
ns.llm_empty_response = "warning: LLM returned empty response"
ns.llm_stream_incomplete = "warning: stream ended unexpectedly without completion signal"
ns.llm_thinking = "thinking..."
ns.llm_thinking_complete = "thinking complete"
ns.stream_error = "stream error: {error}"

# API/Retry Status
ns.api_error_retry = "{error} - retrying in {delay:.1f}s"
ns.api_error_final = "{error} - giving up"
ns.retry_exhausted = "retry limit reached for: {error}"

# Token Limits
ns.token_limit_context = "context window exceeded (~{tokens} tokens)"
ns.token_limit_output = "output token limit reached"

# Tool Failures
ns.tool_execution_failed = "{tool_name} failed: {error}"
```

## Implicit Failures Detected

The following are implicit failures that are now reported:

1. **Empty LLM Response** (`llm_empty_response`): When the LLM returns no content and no tool calls
2. **Incomplete Stream** (`llm_stream_incomplete`): When streaming ends without a proper finish signal
3. **Context Window Exceeded** (`token_limit_hit`): When input exceeds model's context limit
4. **Output Limit Hit** (`token_limit_hit`): When output exceeds model's token limit
5. **Retry Exhausted** (`retry_exhausted`): When API retries are exhausted
6. **Tool Execution Failed** (`tool_execution_failed`): When MCP or other tools fail to execute
7. **Stream Error** (`stream_error`): When stream processing breaks unexpectedly

## Color Reference

| Color | ANSI Code | Usage |
|-------|-----------|-------|
| Red | `\033[31m` | Errors, deletions, failures |
| Green | `\033[32m` | Success, additions, creations, edits |
| Yellow | `\033[33m` | Warnings, drops, retry indicators |
| Cyan | `\033[36m` | System info, context info |
| Bright Blue | `\033[94m` | File reading |
| Bright Magenta | `\033[95m` | LLM status |
| Bright Yellow | `\033[93m` | Thinking/reasoning |
| Bright Cyan | `\033[96m` | Action in progress |

## Debug Logging

When `AIDER_DEBUG_LOG` environment variable is set, all interactions are logged to the specified file in NDJSON format with the following structure:

```json
{
  "timestamp": "2026-04-06T21:16:15.207061",
  "direction": "to_llm|from_llm|user|tool",
  "type": "messages|response|tool_call|tool_result|user_input",
  "data": { ... }
}
```

## Files Involved

| File | Role |
|------|------|
| `aider/io.py` | Defines all status indicator methods and `DebugLogger` class |
| `aider/prompts.py` | Defines all prefix constants and message templates |
| `aider/stream_handler.py` | Triggers LLM status indicators |
| `aider/agentic_loop.py` | Triggers API/retry failure indicators |
| `aider/tool_processor.py` | Triggers file operation and tool failure indicators |
| `aider/slash_command_handler.py` | Triggers file add/drop indicators |
| `aider/coder.py` | Triggers initial file allowed indicator |
| `aider/file_manager.py` | Triggers file drop indicators |

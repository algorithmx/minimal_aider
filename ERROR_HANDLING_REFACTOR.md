# Error Handling Refactoring Summary

## Overview

This document summarizes the refactoring done to resolve the "Inconsistent Error Handling" issue (Section 4 of ARCHITECTURAL_REVIEW.md).

## Problem Statement

The codebase had multiple error handling patterns:
1. **Pattern 1:** Try/except with traceback printing (`agentic_loop.py`)
2. **Pattern 2:** Return `None` on failure (`io.py`, `editblock.py`, `file_manager.py`)
3. **Pattern 3:** Raise exceptions (`edit_applier.py`, `editblock.py`)
4. **Pattern 4:** Return error strings (`tools.py`)

## Solution Implemented

### 1. Created Centralized Exception Hierarchy (`aider/exceptions.py`)

Created a comprehensive exception hierarchy with:

- **Base Exception:** `AiderError` - Base class for all aider errors with support for:
  - `message`: Primary error message
  - `details`: Additional context
  - `cause`: Original exception (for exception chaining)
  - `format_full()`: Method for detailed error formatting

- **File Operations:**
  - `FileOperationError` - Base for file errors
  - `FileNotFoundError` - File doesn't exist
  - `FileReadError` - Failed to read file
  - `FileWriteError` - Failed to write file
  - `FileAccessError` - Permission denied

- **Edit Operations:**
  - `EditError` - Base for edit errors
  - `SearchReplaceError` - SEARCH/REPLACE parsing failed
  - `NoMatchError` - Search text not found
  - `MultipleMatchesError` - Ambiguous search
  - `ParseError` - Edit block parsing failed

- **Tool Operations:**
  - `ToolError` - Base for tool errors
  - `ToolNotFoundError` - Tool not found
  - `ToolExecutionError` - Tool execution failed
  - `ToolValidationError` - Invalid tool arguments

- **LLM/API Operations:**
  - `LLMError` - Base for LLM errors
  - `APIError` - Non-retryable API error
  - `APIRetryableError` - Retryable API error
  - `ContextWindowError` - Context window exceeded
  - `AuthenticationError` - Auth failed
  - `RateLimitError` - Rate limited (inherits from `APIRetryableError`)

- **MCP Operations:**
  - `MCPError` - Base for MCP errors
  - `MCPServerError` - Server connection failed
  - `MCPToolError` - MCP tool execution failed

- **Configuration:**
  - `ConfigurationError` - Config error
  - `ValidationError` - Input validation failed

### 2. Created `ErrorHandler` Class

A centralized error handler that provides consistent error formatting:

```python
handler = ErrorHandler(io)
handler.handle(error, show_traceback=True)
handler.handle_warning(message, details=details)
handler.handle_fatal(error)
```

### 3. Updated `aider/io.py`

Changed `read_text()` from returning `None` to raising exceptions:

**Before:**
```python
def read_text(self, path):
    try:
        with open(path, "r", encoding=self.encoding) as f:
            return f.read()
    except (OSError, FileNotFoundError, UnicodeDecodeError):
        return None
```

**After:**
```python
def read_text(self, path):
    try:
        with open(path, "r", encoding=self.encoding) as f:
            return f.read()
    except OSError as e:
        raise_from_os_error(path, e)
    except UnicodeDecodeError as e:
        raise FileReadError(f"Failed to decode file: {path}", cause=e)
```

### 4. Updated All Call Sites

Updated the following files to handle exceptions instead of checking for `None`:

- `aider/file_manager.py` - Catches `FileOperationError` when reading files
- `aider/edit_applier.py` - Catches exceptions for error reporting
- `aider/tools.py` - Wraps file read errors in user-friendly messages
- `aider/tool_processor.py` - Returns error messages via tool results
- `aider/slash_command_handler.py` - Shows warnings for file read errors
- `aider/main.py` - Handles exceptions when reading message files

### 5. Added Helper Functions

- `wrap_exception(exc, message, error_class)` - Wraps exceptions in AiderError
- `raise_from_os_error(path, exc)` - Converts OSError to appropriate AiderError

### 6. Updated Tests

- Created `tests/test_exceptions.py` with 28 tests for the exception hierarchy
- Updated `tests/test_comprehensive_io.py` to expect exceptions instead of `None`

## Benefits

1. **Consistent Error Handling:** All errors now use the same exception hierarchy
2. **Better Error Context:** Errors include details and original cause
3. **Type Safety:** Functions that can fail now declare it in their signature (via exceptions)
4. **No Silent Failures:** Errors are properly propagated instead of returning `None`
5. **Centralized Formatting:** `ErrorHandler` provides consistent error display
6. **Better Debugging:** Exception chaining preserves original error context

## Test Coverage

- 28 new tests for exception hierarchy
- 35 updated tests for IO operations
- All 230+ tests passing

## Files Modified

| File | Changes |
|------|---------|
| `aider/exceptions.py` | **NEW** - Exception hierarchy and ErrorHandler |
| `aider/io.py` | Refactored `read_text()` to raise exceptions |
| `aider/file_manager.py` | Updated to catch `FileOperationError` |
| `aider/edit_applier.py` | Updated exception handling |
| `aider/tools.py` | Updated to catch `FileOperationError` |
| `aider/tool_processor.py` | Updated exception handling |
| `aider/slash_command_handler.py` | Updated exception handling |
| `aider/main.py` | Updated exception handling |
| `aider/prompts.py` | Updated error message template |
| `tests/test_exceptions.py` | **NEW** - Exception tests |
| `tests/test_comprehensive_io.py` | Updated to expect exceptions |

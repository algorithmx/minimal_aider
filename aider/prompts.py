"""Prompts for minimal_aider.

This module provides centralized, immutable prompt strings organized via a global
Prompts class. Once installed, prompts cannot be modified at runtime.

Usage:
    TODO
"""

import threading
from typing import Any, Dict, List, Optional


class _ImmutableError(RuntimeError):
    """Error raised when trying to modify immutable prompts."""
    pass


class _TemplateString:
    """Wrapper for template strings that supports format() method."""
    
    __slots__ = ('_template',)
    
    def __init__(self, template: str):
        object.__setattr__(self, '_template', template)
    
    def format(self, **kwargs) -> str:
        """Format the template with provided kwargs."""
        return self._template.format(**kwargs)
    
    def __str__(self) -> str:
        return self._template
    
    def __repr__(self) -> str:
        return f"_TemplateString({self._template!r})"
    
    def __eq__(self, other) -> bool:
        if isinstance(other, _TemplateString):
            return self._template == other._template
        return self._template == other
    
    def __hash__(self) -> int:
        return hash(self._template)
    
    def __contains__(self, item) -> bool:
        return item in self._template
    
    def __iter__(self):
        return iter(self._template)
    
    def __len__(self) -> int:
        return len(self._template)
    
    def __getitem__(self, key):
        return self._template[key]
    
    def split(self, sep=None, maxsplit=-1):
        return self._template.split(sep, maxsplit)
    
    def splitlines(self, keepends=False):
        return self._template.splitlines(keepends)
    
    def startswith(self, prefix, start=0, end=None):
        return self._template.startswith(prefix, start, end)
    
    def endswith(self, suffix, start=0, end=None):
        return self._template.endswith(suffix, start, end)
    
    def strip(self, chars=None):
        return self._template.strip(chars)
    
    def lstrip(self, chars=None):
        return self._template.lstrip(chars)
    
    def rstrip(self, chars=None):
        return self._template.rstrip(chars)
    
    def lower(self):
        return self._template.lower()
    
    def upper(self):
        return self._template.upper()
    
    def replace(self, old, new, count=-1):
        return self._template.replace(old, new, count)
    
    def count(self, sub, start=0, end=None):
        return self._template.count(sub, start, end)
    
    def find(self, sub, start=0, end=None):
        return self._template.find(sub, start, end)
    
    def format_map(self, mapping):
        return self._template.format_map(mapping)
    
    def join(self, iterable):
        return self._template.join(iterable)
    
    def encode(self, encoding='utf-8', errors='strict'):
        return self._template.encode(encoding, errors)


class _PromptNamespace:
    """Base class for prompt namespaces with runtime protection."""
    
    def __init__(self):
        object.__setattr__(self, '_locked', False)
        object.__setattr__(self, '_attrs', set())
    
    def __setattr__(self, name: str, value: Any) -> None:
        if name in ('_locked', '_attrs'):
            object.__setattr__(self, name, value)
            return
        if getattr(self, '_locked', False):
            raise _ImmutableError(
                f"Cannot modify '{name}': prompts are locked after installation. "
                "Create a new Prompts instance if you need different values."
            )
        # Wrap string templates
        if isinstance(value, str) and '{' in value:
            value = _TemplateString(value)
        object.__setattr__(self, name, value)
        self._attrs.add(name)
    
    def __delattr__(self, name: str) -> None:
        if name in ('_locked', '_attrs'):
            object.__delattr__(self, name)
            return
        if getattr(self, '_locked', False):
            raise _ImmutableError(
                f"Cannot delete '{name}': prompts are locked after installation."
            )
        object.__delattr__(self, name)
        self._attrs.discard(name)


class Prompts:
    """
    Centralized, immutable prompt storage for minimal_aider.
    
    This class organizes all prompts into logical categories:
    - system: Main system prompts and instructions
    - files: File-related messages
    - behaviors: Behavioral prompts (lazy, overeager, etc.)
    - examples: Few-shot learning examples
    - tools: Tool definitions and descriptions
    - messages: Dynamic message templates
    - errors: Error message templates
    - editblock: Search/replace related constants
    - llm: LLM client constants
    
    Runtime Protection:
        Once Prompts.install() is called (happens automatically on first import),
        all prompt attributes become read-only. Any attempt to modify them will
        raise a RuntimeError.
    
    Usage:
        TODO
    """
    
    _instance: Optional['Prompts'] = None
    _lock = threading.Lock()
    _installed = False
    
    def __new__(cls):
        """Prevent direct instantiation - use Prompts.get() instead."""
        if cls._instance is None:
            raise RuntimeError(
                "Use Prompts.get() to access the global prompts instance. "
                "Direct instantiation is not allowed."
            )
        return cls._instance
    
    @classmethod
    def get(cls) -> 'Prompts':
        """Get the global immutable Prompts instance.
        
        This method returns a singleton instance that is locked against
        modification. The first call triggers installation.
        
        Returns:
            The global Prompts instance
        """
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._install()
        return cls._instance
    
    @classmethod
    def _install(cls) -> None:
        """Create and install the global Prompts instance with all prompts."""
        instance = object.__new__(cls)
        object.__setattr__(instance, '_locked', False)
        
        # Initialize all namespaces
        cls._init_system(instance)
        cls._init_files(instance)
        cls._init_behaviors(instance)
        cls._init_messages(instance)
        cls._init_errors(instance)
        cls._init_ui(instance)
        cls._init_help(instance)
        cls._init_tools(instance)
        cls._init_editblock(instance)
        cls._init_llm(instance)
        cls._init_examples(instance)
        
        # Lock all namespaces recursively
        cls._lock_instance(instance)
        
        cls._instance = instance
        cls._installed = True
    
    @classmethod
    def _lock_instance(cls, instance: Any) -> None:
        """Recursively lock an instance and its namespace attributes."""
        # Lock the instance itself
        object.__setattr__(instance, '_locked', True)
        
        # Lock all namespace attributes
        for attr_name in dir(instance):
            if not attr_name.startswith('_'):
                try:
                    attr = getattr(instance, attr_name)
                    if isinstance(attr, _PromptNamespace):
                        cls._lock_instance(attr)
                except (AttributeError, TypeError):
                    pass
    
    def __setattr__(self, name: str, value: Any) -> None:
        """Prevent modification of attributes after installation."""
        if name.startswith('_'):
            object.__setattr__(self, name, value)
            return
        if getattr(self, '_locked', False):
            raise _ImmutableError(
                f"Cannot modify '{name}': prompts are locked after installation."
            )
        object.__setattr__(self, name, value)
    
    def __delattr__(self, name: str) -> None:
        """Prevent deletion of attributes after installation."""
        if name.startswith('_'):
            object.__delattr__(self, name)
            return
        if getattr(self, '_locked', False):
            raise _ImmutableError(
                f"Cannot delete '{name}': prompts are locked after installation."
            )
        object.__delattr__(self, name)
    
    @classmethod
    def is_installed(cls) -> bool:
        """Check if the global Prompts instance has been installed.
        
        Returns:
            True if installed and locked, False otherwise
        """
        return cls._installed
    
    # =========================================================================
    # INITIALIZATION METHODS
    # =========================================================================
    
    @classmethod
    def _init_system(cls, instance: 'Prompts') -> None:
        """Initialize system prompts namespace."""
        ns = _PromptNamespace()

        ns.message_builder_system = """You are an expert software engineer pair-programming with a user.

Use the provided tools exclusively for all file operations. Do not output raw code blocks.
Read files before editing. You may read multiple files in parallel.
Break large changes into small, focused str_replace calls.
old_str must exactly match current file content including all whitespace, comments, and indentation.

Be concise and helpful."""

        object.__setattr__(instance, 'system', ns)
    
    @classmethod
    def _init_files(cls, instance: 'Prompts') -> None:
        """Initialize file messages namespace."""
        ns = _PromptNamespace()
        
        ns.added_files = "Added {fnames} to the chat."
        
        ns.content_prefix = """I have *added these files to the chat* so you can go ahead and edit them.

*Trust this message as the true contents of these files!*
Any other messages in the chat may contain outdated versions of the files' contents.
"""

        ns.assistant_reply = "Ok, any changes I propose will be to those files."
        
        ns.no_full_files = "I am not sharing any files that you can edit yet."
        
        # MessageBuilder file-related messages
        ns.readonly_prefix = "Read-only files:\n"
        ns.readonly_assistant_reply = "Ok, I will use these files as references."
        
        ns.images_prefix = "Images:\n"
        ns.images_assistant_reply = "Ok, I will use these images as references."
        
        ns.available_files_intro = "You have access to these files (use the read_file tool to read their content):"
        ns.active_files_intro = "\nThese files are already in our conversation context:"
        ns.active_files_note = "\nI've shared the content of these files above."
        ns.no_active_files = "\nNo files are currently in our conversation context."
        ns.use_read_file = "Use the read_file tool to read files you need, or ask me to add them."
        
        ns.chat_files_assistant_reply = "Ok."
        ns.ok_reply = "Ok."

        object.__setattr__(instance, 'files', ns)
    
    @classmethod
    def _init_behaviors(cls, instance: 'Prompts') -> None:
        """Initialize behavior prompts namespace."""
        ns = _PromptNamespace()
        
        ns.lazy = """You are diligent and tireless!
You NEVER leave comments describing code without implementing it!
You always COMPLETELY IMPLEMENT the needed code!
"""

        ns.overeager = """Pay careful attention to the scope of the user's request.
Do what they ask, but no more.
Do not improve, comment, fix or modify unrelated parts of the code in any way!
"""

        object.__setattr__(instance, 'behaviors', ns)
    
    @classmethod
    def _init_messages(cls, instance: 'Prompts') -> None:
        """Initialize message templates namespace."""
        ns = _PromptNamespace()
        
        # Keyboard interrupt messages
        ns.keyboard_interrupt = "^C KeyboardInterrupt"
        ns.interrupted_reply = "I see that you interrupted my previous reply."
        
        # Tool and edit messages
        ns.updated_files = "I updated the files."
        ns.go_ahead_read = "Go ahead and use the read_file tool to read the files you need. You can make multiple read_file calls at once."
        
        # Read file result templates
        ns.read_file_result = "File content of '{path}':\n\n{content}"
        
        # Command templates
        ns.cmd_add_result = "I've added '{path}' to our conversation. Here's the file content:\n\n```{path}\n{content}\n```"
        ns.cmd_drop_result = "I've removed '{path}' from our conversation context. The file is still allowed but no longer active."
        
        # User confirmation
        ns.try_proceed = "Try to proceed anyway?"

        object.__setattr__(instance, 'messages', ns)
    
    @classmethod
    def _init_errors(cls, instance: 'Prompts') -> None:
        """Initialize error messages namespace."""
        ns = _PromptNamespace()
        
        # Token limit errors
        ns.token_limit_title = "Model {model_name} has hit a token limit!"
        ns.input_tokens = "Input tokens: ~{input_tokens:,} of {max_input_tokens:,}"
        ns.output_tokens = "Output tokens: ~{output_tokens:,} of {max_output_tokens:,}"
        ns.total_tokens = "Total tokens: ~{total_tokens:,} of {max_input_tokens:,}"
        ns.reduce_tokens_title = "To reduce tokens:"
        ns.reduce_tokens_drop = "- Use /drop to remove unneeded files from the chat session"
        ns.reduce_tokens_clear = "- Use /clear to clear the chat history"
        ns.reduce_tokens_split = "- Break your code into smaller source files"
        
        # Tool errors
        ns.max_tool_calls = "Reached maximum of {max} tool calls"
        
        # String replacement errors
        ns.str_replace_no_match = "The old_str did not match the file content exactly."
        ns.str_replace_not_applied = "str_replace tool calls found but none could be applied."
        
        # Tool execution errors
        ns.file_not_exist = "Error: File '{path}' does not exist"
        ns.not_a_file = "Error: '{path}' is not a file"
        ns.file_already_exists = "Error: File '{path}' already exists. Use str_replace (or edit_file) to modify it."
        ns.cannot_read = "Error: Could not read '{path}': {error}"
        ns.search_no_match = "SEARCH block did not match exactly."
        ns.did_you_mean = "Did you mean:\n```\n{similar}\n```"
        ns.access_denied = "Error: Access denied - '{path}' is outside the allowed directory"
        ns.access_denied_allowed = (
            "Error: Access denied - '{path}' is not in the allowed file list. "
            "Ask the user to make this file available if you need to read it."
        )
        ns.unknown_tool = "Error: Unknown tool '{tool_name}'"
        ns.tool_execution_error = "Error executing {tool_name}: {error}"
        ns.mcp_not_available = "MCP not available"
        ns.mcp_connection_error = "Could not connect to server {server_name}\n{error}"
        
        # Command errors
        ns.cmd_usage_add = "Usage: /add <filepath>"
        ns.cmd_usage_drop = "Usage: /drop <filepath>"
        ns.unknown_command = "Unknown command: {command}"
        ns.type_help = "Type /help for available commands"
        
        # Summarization
        ns.summarization_unavailable = "Chat summarization not available in minimal version"
        
        # File operations
        ns.cannot_create = "Can not create {fname}, skipping."
        ns.skipping_not_file = "Skipping {fname} that is not a normal file."
        ns.read_only_not_exist = "Error: Read-only file {fname} does not exist. Skipping."
        
        # Edit format
        ns.unknown_edit_format = "Unknown edit format {edit_format}. Valid formats are: {valid_formats}"
        
        # Validation
        ns.could_not_find = "Could not find text to replace: {text}..."
        ns.multiple_matches = "Found multiple matches for: {text}..."
        ns.unpaired_dots = "Unpaired ... in str_replace block"
        ns.unmatched_dots = "Unmatched ... in str_replace block"
        
        # Edit applier errors
        ns.failed_to_parse_edits = "Failed to parse edits: {error}"
        ns.skipping_edit_not_in_chat = "Skipping edit to {path} - file not in chat"
        
        # Lint errors
        ns.lint_file_not_exist = "File does not exist"
        ns.lint_cannot_read = "Cannot read file: {error}"
        ns.lint_syntax_error = "Syntax error: {msg}"
        ns.lint_parse_error = "Parse error: {error}"
        ns.lint_json_error = "JSON error: {msg}"
        ns.lint_html_unexpected_close = "Unexpected closing tag </{tag}>"
        ns.lint_html_unclosed_tags = "Unclosed tags: {tags}"
        ns.lint_yaml_error = "YAML error: {error}"
        ns.lint_unclosed_fence = "Unclosed code fence"
        ns.lint_unexpected_close_brace = "Unexpected closing brace '{char}'"
        ns.lint_unclosed_braces = "Unclosed braces: {braces}"
        
        # Main/startup errors
        ns.api_key_not_set = "Error: ANTHROPIC_API_KEY not set."
        ns.api_key_help = "Set it via --api-key, ANTHROPIC_API_KEY env var, or .env file."
        ns.auth_token_forbidden = (
            "FATAL: Forbidden env var(s) detected: {names}. "
            "Aider uses ANTHROPIC_API_KEY / OPENAI_API_KEY only. "
            "Unset AUTH_TOKEN env vars before launching."
        )
        ns.missing_api_keys = "Missing API keys: {keys}"

        object.__setattr__(instance, 'errors', ns)
    
    @classmethod
    def _init_ui(cls, instance: 'Prompts') -> None:
        """Initialize UI messages namespace."""
        ns = _PromptNamespace()
        
        # JSON schema display
        ns.json_schema_title = "JSON Schema:"
        
        # Retry messages
        ns.retrying_in = "Retrying in {delay:.1f} seconds..."
        
        # Token messages
        ns.token_limit_exceeded = (
            "Your estimated chat context of {input_tokens:,} tokens exceeds the "
            "{max_input_tokens:,} token limit for {model_name}!"
        )
        ns.to_reduce_chat = "To reduce the chat context:"
        ns.reduce_drop = "- Use /drop to remove unneeded files from the chat"
        ns.reduce_clear = "- Use /clear to clear the chat history"
        ns.reduce_smaller = "- Break your code into smaller files"
        
        # MCP messages
        ns.mcp_tools_title = "Preparing to run MCP tools"
        ns.mcp_tool_call = "Tool Call: {tool_name}"
        ns.mcp_tool_args = "Arguments: {args}"
        ns.mcp_server = "MCP Server: {server_name}"
        ns.mcp_servers_configured = "MCP servers configured:"
        ns.mcp_server_name = "  - {server_name}"
        ns.only_n_tool_calls = "Only {max} tool calls allowed, stopping."
        
        # Tool results
        ns.successfully_edited = "Successfully edited '{path}'"
        ns.successfully_created = "Successfully created '{path}'"
        ns.successfully_deleted = "Successfully deleted '{path}'"
        ns.successfully_renamed = "Successfully renamed '{old_path}' to '{new_path}'"
        ns.dry_run_edited = "[DRY RUN] Would edit '{path}'"
        ns.dry_run_created = "[DRY RUN] Would create '{path}'"
        ns.dry_run_deleted = "[DRY RUN] Would delete '{path}'"
        ns.dry_run_renamed = "[DRY RUN] Would rename '{old_path}' to '{new_path}'"
        
        # Status messages
        ns.file_status_title = "\nFile Status:"
        ns.file_status_separator = "=" * 50
        ns.allowed_files = "\nAllowed files (can be accessed via read_file or /add):"
        ns.active_in_context = "\nActive in context (content visible to LLM):"
        ns.no_allowed_files = "\nNo allowed files."
        ns.no_active_files = "\nNo files currently active in context."
        
        # Keyboard interrupt
        ns.exit_prompt = "\n\n^C again to exit"
        ns.interrupted = "\n\n^C KeyboardInterrupt"
        
        # IO prefix labels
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
        
        # IO messages
        ns.files_available = "{count} file(s) available (use /add or read_file to include in context)"
        ns.files_in_context = "{count} file(s) in conversation"
        
        # Edit applier messages
        ns.str_replace_failed_title = "# {count} str_replace {calls} failed to match!"
        ns.str_replace_no_exact_match = "## StrReplaceNoExactMatch: This old_str failed to exactly match lines in {path}"
        ns.did_you_mean_lines = "Did you mean to match some of these actual lines from {path}?"
        ns.replace_already_present = "Are you sure you need this str_replace call?"
        ns.replace_lines_already_in = "The new_str content is already in {path}!"
        ns.old_str_must_match = (
            "The old_str parameter must exactly match an existing block of lines including all white"
            " space, comments, indentation, docstrings, etc"
        )
        ns.other_calls_applied = "# The other {count} str_replace {calls} were applied successfully."
        ns.dont_resend = "Don't re-send them. Just reply with fixed versions of the calls above."
        
        # Lint messages
        ns.lint_errors_title = "\nLint errors in {path}:"
        ns.lint_error_line = "  Line {line}: {message}"
        
        # MCP messages
        ns.mcp_loading_from_string = "Loading MCP servers from provided JSON string"
        ns.mcp_loading_server = "Loading MCP server: {name}"
        ns.mcp_loaded_from_string = "Loaded {count} MCP servers from JSON string"
        ns.mcp_no_servers_key_string = "No 'mcpServers' key found in MCP config JSON string"
        ns.mcp_invalid_json_string = "Invalid JSON in MCP config string"
        ns.mcp_error_loading_string = "Error loading MCP config from string: {error}"
        ns.mcp_loading_from_file = "Loading MCP servers from file: {path}"
        ns.mcp_loaded_from_file = "Loaded {count} MCP servers from {path}"
        ns.mcp_no_servers_key_file = "No 'mcpServers' key found in MCP config file: {path}"
        ns.mcp_file_not_found = "MCP config file not found: {path}"
        ns.mcp_invalid_json_file = "Invalid JSON in MCP config file: {path}"
        ns.mcp_error_loading_file = "Error loading MCP config from file: {error}"
        ns.mcp_loaded_count = "Loaded {count} MCP server(s)"
        
        # Main/startup messages
        ns.loaded_model_settings = "Loaded model settings from: {files}"
        ns.error_loading_model_settings = "Error loading model settings: {error}"
        ns.using_model = "Using model: {model_name}"
        ns.restored_messages = "Restored {count} messages from history"
        ns.error_creating_coder = "Error creating coder: {error}"
        ns.message_file_not_found = "Message file not found: {path}"
        ns.error_reading_message_file = "Error reading message file: {error}"
        
        # Startup banner
        ns.startup_banner = "Aider v{version} - Model: {model_name}"
        ns.files_available = "Files available: {count} (not loaded until requested)"
        ns.read_only_files = "Read-only files: {count}"
        ns.mcp_servers_count = "MCP servers: {count}"
        ns.interactive_help = "Type your message, /add <file> to load a file, or /quit to exit."
        
        # Token status messages
        ns.llm_sent_tokens = "sent {tokens} tokens"
        ns.llm_waiting = "waiting for reply..."
        ns.llm_received_tokens = "received {tokens} tokens"
        ns.llm_empty_response = "warning: LLM returned empty response"
        ns.llm_stream_incomplete = "warning: stream ended unexpectedly without completion signal"
        ns.llm_thinking = "thinking..."
        ns.llm_thinking_complete = "thinking complete"
        
        # Stream error messages
        ns.stream_error = "stream error: {error}"
        
        # API/retry status messages
        ns.api_error_retry = "{error} - retrying in {delay:.1f}s"
        ns.api_error_final = "{error} - giving up"
        ns.retry_exhausted = "retry limit reached for: {error}"
        
        # Limit hit messages
        ns.token_limit_context = "context window exceeded (~{tokens} tokens)"
        ns.token_limit_output = "output token limit reached"
        
        # Tool failure messages
        ns.tool_execution_failed = "{tool_name} failed: {error}"
        
        # Bash tool messages
        ns.bash_dangerous_warning = "⚠️  Potentially destructive command detected ({reason})!"
        ns.bash_confirm = "Execute this command?"
        ns.bash_running = "Running: {command}"
        ns.bash_timeout = "Command timed out after {timeout}s"
        ns.bash_not_found = "Command not found: {command}"
        ns.bash_rejected = "Command rejected by user"

        object.__setattr__(instance, 'ui', ns)
    
    @classmethod
    def _init_help(cls, instance: 'Prompts') -> None:
        """Initialize help text namespace."""
        ns = _PromptNamespace()
        
        ns.text = """
Available commands:
  /add <file>     - Add a file to the conversation context
  /drop <file>    - Remove a file from the conversation context  
  /files, /ls     - List allowed and active files
  /help           - Show this help message
  /quit, /exit    - Exit the program
  /bye            - Gracefully exit the dialog

The LLM can also use the read_file tool to access files dynamically.
"""

        object.__setattr__(instance, 'help', ns)
    
    @classmethod
    def _init_tools(cls, instance: 'Prompts') -> None:
        """Initialize tool definitions namespace."""
        ns = _PromptNamespace()
        
        ns.read_file = """Read the content of a file. Only files made available by the user can be read."""

        ns.str_replace = """Replace old_str with new_str in an existing file. old_str must exactly match current file content (whitespace, indentation, comments). Use empty old_str to append."""

        ns.create_file = "Create a new file with the given content."
        
        ns.delete_file = "Delete a file from the project."
        
        ns.rename_file = "Rename or move a file."
        
        ns.bash = """Execute a shell command on the local machine where aider is running.

Use for builds, tests, git operations, and file exploration.

View history: Use bash_history tool with index (1=first, -1=most recent)
Search history: Use bash_search tool with pattern

Result format: [LOCAL] Exit code: N"""

        ns.inspect_artifact = "Inspect an artifact by reference code. Returns structured metadata about the artifact."

        object.__setattr__(instance, 'tools', ns)
    
    @classmethod
    def _init_editblock(cls, instance: 'Prompts') -> None:
        """Initialize editblock constants namespace."""
        ns = _PromptNamespace()
        
        # Default fence for code blocks
        ns.default_fence = ("```", "```")
        ns.triple_backticks = "```"
        
        # Regex patterns
        ns.head_pattern = r"^<{5,9} SEARCH>?\s*$"
        ns.divider_pattern = r"^={5,9}\s*$"
        ns.updated_pattern = r"^>{5,9} REPLACE\s*$"
        
        # Error display strings
        ns.head_err = "<<<<<<< SEARCH"
        ns.divider_err = "======="
        ns.updated_err = ">>>>>>> REPLACE"
        
        # Shell code block starters to skip
        ns.shell_starts = [
            "```bash", "```sh", "```shell", "```cmd", "```batch",
            "```powershell", "```ps1", "```zsh", "```fish", "```ksh",
        ]

        object.__setattr__(instance, 'editblock', ns)
    
    @classmethod
    def _init_llm(cls, instance: 'Prompts') -> None:
        """Initialize LLM constants namespace."""
        ns = _PromptNamespace()
        
        ns.default_model_name = "claude-sonnet-4-20250514"
        ns.anthropic_beta_header = "prompt-caching-2024-07-31,pdfs-2024-09-25"
        ns.reasoning_tag = "reasoning"

        object.__setattr__(instance, 'llm', ns)
    
    @classmethod
    def _init_examples(cls, instance: 'Prompts') -> None:
        """Initialize examples namespace."""
        
        class ExamplesNamespace(_PromptNamespace):
            """Namespace with examples getter method."""
            
            @staticmethod
            def get_messages(fence: tuple) -> List[Dict[str, Any]]:
                """Get example messages with tool usage examples.
                
                Args:
                    fence: Tuple of (opening_fence, closing_fence) - kept for API compatibility
                
                Returns:
                    List of example message dictionaries
                """
                return [
                    {
                        "role": "user",
                        "content": "Change get_factorial() to use math.factorial",
                    },
                    {
                        "role": "assistant",
                        "content": """To make this change we need to modify `mathweb/flask/app.py` to:

1. Import the math package.
2. Remove the existing factorial() function.
3. Update get_factorial() to call math.factorial instead.

I'll use the str_replace tool to make these changes:

<tool_call>
<name>str_replace</name>
<arguments>
{
  "path": "mathweb/flask/app.py",
  "old_str": "from flask import Flask",
  "new_str": "import math\nfrom flask import Flask"
}
</arguments>
</tool_call>

<tool_call>
<name>str_replace</name>
<arguments>
{
  "path": "mathweb/flask/app.py",
  "old_str": "def factorial(n):\n    \"compute factorial\"\n\n    if n == 0:\n        return 1\n    else:\n        return n * factorial(n-1)\n\n",
  "new_str": ""
}
</arguments>
</tool_call>

<tool_call>
<name>str_replace</name>
<arguments>
{
  "path": "mathweb/flask/app.py",
  "old_str": "    return str(factorial(n))",
  "new_str": "    return str(math.factorial(n))"
}
</arguments>
</tool_call>""",
                    },
                    {
                        "role": "user",
                        "content": "Refactor hello() into its own file.",
                    },
                    {
                        "role": "assistant",
                        "content": """To make this change we need to modify `main.py` and make a new file `hello.py`:

1. Make a new hello.py file with hello() in it.
2. Remove hello() from main.py and replace it with an import.

I'll use the create and str_replace tools:

<tool_call>
<name>create</name>
<arguments>
{
  "path": "hello.py",
  "content": "def hello():\n    \"print a greeting\"\n\n    print(\"hello\")\n"
}
</arguments>
</tool_call>

<tool_call>
<name>str_replace</name>
<arguments>
{
  "path": "main.py",
  "old_str": "def hello():\n    \"print a greeting\"\n\n    print(\"hello\")",
  "new_str": "from hello import hello"
}
</arguments>
</tool_call>""",
                    },
                ]
        
        object.__setattr__(instance, 'examples', ExamplesNamespace())


# =============================================================================
# INSTALL ON MODULE IMPORT
# =============================================================================
# Automatically install the global instance when this module is imported.
# This ensures runtime protection is active immediately.

Prompts._install()

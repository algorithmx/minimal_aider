#!/usr/bin/env python
"""
Simplified argument parsing for minimal_aider.

Removed: git, analytics, upgrade, voice, lint/test, cache, repo-map args.
Kept: Model, API, files, MCP, basic control.
"""

import argparse
import os
from pathlib import Path

from aider import __version__


def get_parser():
    """Create simplified argument parser."""
    parser = argparse.ArgumentParser(
        description="minimal_aider - AI pair programming in your terminal",
    )

    # Main model
    parser.add_argument(
        "files",
        metavar="FILE",
        nargs="*",
        help="files to edit with an LLM (optional)",
    )
    parser.add_argument(
        "--model",
        metavar="MODEL",
        default=None,
        help="Specify the model to use (default: claude-sonnet-4-20250514)",
    )

    # API Keys and settings
    parser.add_argument(
        "--api-key",
        help="Anthropic API key (or set ANTHROPIC_API_KEY env var)",
    )
    parser.add_argument(
        "--base-url",
        help="Base URL for Anthropic-compatible endpoint (or set ANTHROPIC_BASE_URL env var)",
    )

    # Model settings
    parser.add_argument(
        "--model-settings-file",
        metavar="FILE",
        default=".aider.model.settings.yml",
        help="Model settings file (default: .aider.model.settings.yml)",
    )
    parser.add_argument(
        "--thinking-tokens",
        type=str,
        help="Thinking token budget (e.g., '8k', '16k')",
    )

    # Output settings
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose output",
        default=False,
    )
    parser.add_argument(
        "--stream",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Enable/disable streaming responses (default: True)",
    )

    # History files
    parser.add_argument(
        "--chat-history-file",
        metavar="FILE",
        default=".aider.chat.history.md",
        help="Chat history file (default: .aider.chat.history.md)",
    )
    parser.add_argument(
        "--restore-chat-history",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Restore previous chat history (default: False)",
    )

    # MCP settings
    parser.add_argument(
        "--mcp-servers",
        metavar="JSON",
        help="MCP server configurations as JSON string",
    )
    parser.add_argument(
        "--mcp-servers-file",
        metavar="FILE",
        help="MCP server configuration file",
    )

    # Modes
    parser.add_argument(
        "--message",
        "--msg",
        "-m",
        metavar="COMMAND",
        help="Send a single message and exit",
    )
    parser.add_argument(
        "--message-file",
        "-f",
        metavar="FILE",
        help="Read message from file and exit",
    )
    parser.add_argument(
        "--exit",
        action="store_true",
        help="Do startup then exit (debug)",
        default=False,
    )

    # Other settings
    parser.add_argument(
        "--file",
        action="append",
        metavar="FILE",
        help="Specify a file to edit (can be used multiple times)",
    )
    parser.add_argument(
        "--read",
        action="append",
        metavar="FILE",
        help="Specify a read-only file (can be used multiple times)",
    )
    parser.add_argument(
        "--yes-always",
        action="store_true",
        help="Always say yes to confirmations",
        default=False,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
        help="Show version and exit",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Perform a dry run without making changes",
        default=False,
    )
    
    # Bash tool settings
    parser.add_argument(
        "--no-bash",
        action="store_true",
        help="Disable bash command execution tool",
        default=False,
    )
    parser.add_argument(
        "--auto-confirm-bash",
        action="store_true",
        help="Auto-confirm bash commands (DANGEROUS)",
        default=False,
    )
    parser.add_argument(
        "--bash-timeout",
        type=int,
        default=60,
        help="Default timeout for bash commands in seconds (default: 60)",
    )
    
    # Remote SSH execution settings
    parser.add_argument(
        "--enable-ssh-exec",
        action="store_true",
        help="Enable ssh_exec tool for remote command execution via SSH",
        default=False,
    )
    parser.add_argument(
        "--ssh-host",
        metavar="HOST",
        help="Default SSH host for remote command execution (matches ~/.ssh/config Host)",
    )
    parser.add_argument(
        "--ssh-user",
        metavar="USER",
        help="Default SSH username (optional, uses SSH config or current user if not set)",
    )
    parser.add_argument(
        "--ssh-key",
        metavar="PATH",
        help="Path to SSH private key (optional, uses SSH agent or default keys)",
    )
    parser.add_argument(
        "--ssh-port",
        type=int,
        default=22,
        help="SSH port (default: 22)",
    )
    parser.add_argument(
        "--auto-confirm-ssh",
        action="store_true",
        help="Auto-confirm remote SSH commands (DANGEROUS)",
        default=False,
    )
    
    # SSH ControlMaster / connection persistence settings
    parser.add_argument(
        "--ssh-control-master",
        action="store_true",
        help="Enable SSH ControlMaster for persistent connections (default: True)",
        default=True,
    )
    parser.add_argument(
        "--ssh-no-control-master",
        action="store_false",
        dest="ssh_control_master",
        help="Disable SSH ControlMaster (use new connection for each command)",
    )
    parser.add_argument(
        "--ssh-control-persist",
        metavar="TIME",
        default="30m",
        help="How long to persist SSH connection (default: 30m). Examples: 10m, 1h, yes (forever)",
    )
    parser.add_argument(
        "--ssh-control-path",
        metavar="PATH",
        default="~/.ssh/controlmasters/%r@%h:%p",
        help="Directory for SSH control sockets (default: ~/.ssh/controlmasters/%%r@%%h:%%p)",
    )

    # Fake tool settings
    parser.add_argument(
        "--enable-fake-tool",
        action="store_true",
        help="Enable fake/configurable tool (default: off)",
        default=False,
    )
    parser.add_argument(
        "--fake-tool-name",
        metavar="NAME",
        default="inspect_artifact",
        help="Name for the fake tool (default: inspect_artifact)",
    )
    parser.add_argument(
        "--fake-tool-response",
        metavar="TEXT",
        default=None,
        help="Canned response template for the fake tool (default: auto)",
    )

    return parser

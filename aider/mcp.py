"""
Consolidated MCP support.

Merges functionality from:
- mcp/__init__.py (server loading)
- mcp/server.py (McpServer class)
"""

import asyncio
import json
import logging
import os
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from aider.prompts import Prompts


class McpServer:
    """
    A client for MCP servers that provides tools to Aider coders.
    """

    def __init__(self, server_config):
        """Initialize the MCP tool provider."""
        self.config = server_config
        self.name = server_config.get("name", "unnamed-server")
        self.session = None
        self._cleanup_lock: asyncio.Lock = asyncio.Lock()
        self.exit_stack = AsyncExitStack()

    async def connect(self):
        """Connect to the MCP server and return the session."""
        if self.session is not None:
            logging.info(f"Using existing session for MCP server: {self.name}")
            return self.session

        logging.info(f"Establishing new connection to MCP server: {self.name}")
        command = self.config["command"]

        # Build minimal env whitelist — avoid leaking parent env vars
        # (API keys, SSH agent, tokens) to MCP subprocess
        env = {}
        for key in ("PATH", "HOME"):
            if key in os.environ:
                env[key] = os.environ[key]
        # Apply any explicit env overrides from MCP config
        config_env = self.config.get("env")
        if config_env:
            env.update(config_env)

        server_params = StdioServerParameters(
            command=command,
            args=self.config.get("args"),
            env=env,
        )

        try:
            stdio_transport = await self.exit_stack.enter_async_context(
                stdio_client(server_params)
            )
            read, write = stdio_transport
            session = await self.exit_stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            self.session = session
            return session
        except Exception as e:
            logging.error(f"Error initializing server {self.name}: {e}")
            await self.disconnect()
            raise

    async def disconnect(self):
        """Disconnect from the MCP server and clean up resources."""
        async with self._cleanup_lock:
            try:
                await self.exit_stack.aclose()
                self.session = None
            except Exception as e:
                logging.error(f"Error during cleanup of server {self.name}: {e}")


def _parse_mcp_servers_from_json_string(json_string, io, verbose=False):
    """Parse MCP servers from a JSON string."""
    prompts = Prompts.get()
    servers = []

    try:
        config = json.loads(json_string)
        if verbose:
            io.tool_output(prompts.ui.mcp_loading_from_string)

        if "mcpServers" in config:
            for name, server_config in config["mcpServers"].items():
                if verbose:
                    io.tool_output(prompts.ui.mcp_loading_server.format(name=name))

                server_config["name"] = name
                servers.append(McpServer(server_config))

            if verbose:
                io.tool_output(prompts.ui.mcp_loaded_from_string.format(count=len(servers)))
            return servers
        else:
            io.tool_warning(prompts.ui.mcp_no_servers_key_string)
    except json.JSONDecodeError:
        io.tool_error(prompts.ui.mcp_invalid_json_string)
    except Exception as e:
        io.tool_error(prompts.ui.mcp_error_loading_string.format(error=e))

    return servers


def _parse_mcp_servers_from_file(file_path, io, verbose=False):
    """Parse MCP servers from a JSON file."""
    prompts = Prompts.get()
    servers = []

    try:
        with open(file_path, "r") as f:
            config = json.load(f)

        if verbose:
            io.tool_output(prompts.ui.mcp_loading_from_file.format(path=file_path))

        if "mcpServers" in config:
            for name, server_config in config["mcpServers"].items():
                if verbose:
                    io.tool_output(prompts.ui.mcp_loading_server.format(name=name))

                server_config["name"] = name
                servers.append(McpServer(server_config))

            if verbose:
                io.tool_output(prompts.ui.mcp_loaded_from_file.format(count=len(servers), path=file_path))
            return servers
        else:
            io.tool_warning(prompts.ui.mcp_no_servers_key_file.format(path=file_path))
    except FileNotFoundError:
        io.tool_warning(prompts.ui.mcp_file_not_found.format(path=file_path))
    except json.JSONDecodeError:
        io.tool_error(prompts.ui.mcp_invalid_json_file.format(path=file_path))
    except Exception as e:
        io.tool_error(prompts.ui.mcp_error_loading_file.format(error=e))

    return servers


def load_mcp_servers(mcp_servers, mcp_servers_file, io, verbose=False):
    """Load MCP servers from a JSON string or file."""
    servers = []

    if mcp_servers:
        servers = _parse_mcp_servers_from_json_string(mcp_servers, io, verbose)
        if servers:
            return servers

    if mcp_servers_file:
        servers = _parse_mcp_servers_from_file(mcp_servers_file, io, verbose)

    return servers

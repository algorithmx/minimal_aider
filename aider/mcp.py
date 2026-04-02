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
        server_params = StdioServerParameters(
            command=command,
            args=self.config.get("args"),
            env={**os.environ, **self.config["env"]} if self.config.get("env") else None,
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
    servers = []

    try:
        config = json.loads(json_string)
        if verbose:
            io.tool_output("Loading MCP servers from provided JSON string")

        if "mcpServers" in config:
            for name, server_config in config["mcpServers"].items():
                if verbose:
                    io.tool_output(f"Loading MCP server: {name}")

                server_config["name"] = name
                servers.append(McpServer(server_config))

            if verbose:
                io.tool_output(f"Loaded {len(servers)} MCP servers from JSON string")
            return servers
        else:
            io.tool_warning("No 'mcpServers' key found in MCP config JSON string")
    except json.JSONDecodeError:
        io.tool_error("Invalid JSON in MCP config string")
    except Exception as e:
        io.tool_error(f"Error loading MCP config from string: {e}")

    return servers


def _parse_mcp_servers_from_file(file_path, io, verbose=False):
    """Parse MCP servers from a JSON file."""
    servers = []

    try:
        with open(file_path, "r") as f:
            config = json.load(f)

        if verbose:
            io.tool_output(f"Loading MCP servers from file: {file_path}")

        if "mcpServers" in config:
            for name, server_config in config["mcpServers"].items():
                if verbose:
                    io.tool_output(f"Loading MCP server: {name}")

                server_config["name"] = name
                servers.append(McpServer(server_config))

            if verbose:
                io.tool_output(f"Loaded {len(servers)} MCP servers from {file_path}")
            return servers
        else:
            io.tool_warning(f"No 'mcpServers' key found in MCP config file: {file_path}")
    except FileNotFoundError:
        io.tool_warning(f"MCP config file not found: {file_path}")
    except json.JSONDecodeError:
        io.tool_error(f"Invalid JSON in MCP config file: {file_path}")
    except Exception as e:
        io.tool_error(f"Error loading MCP config from file: {e}")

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

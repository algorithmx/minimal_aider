# Minimal Aider Set for Agentic Loop + MCP + Anthropic

This directory contains the minimal set of Aider source files required to support:

1. **Full agentic loop** (observe → reason → act → edit → repeat)
2. **Native MCP support** (Model Context Protocol)
3. **Anthropic-compatible endpoints** (via LiteLLM)

## Files Included

| File | Purpose |
|------|---------|
| `base_coder.py` | Core agentic loop implementation with MCP tool support |
| `llm.py` | LiteLLM wrapper for Anthropic endpoints |
| `models.py` | Model and tool registry |
| `sendchat.py` | LLM request/response handling |
| `main.py` | Session bootstrap and Coder instantiation |
| `args.py` | CLI argument parsing with MCP flags |
| `base_prompts.py` | System prompts with MCP tool reminder |
| `aider/mcp/__init__.py` | MCP module entry point |
| `aider/mcp/server.py` | MCP server/client logic |
| `requirements.txt` | Minimal Python dependencies |
| `pyproject.toml` | Package configuration for derived package |

## Installation

### Using pip (from this directory)
```bash
pip install -r requirements.txt
```

### As a package
```bash
pip install .
```

## Verification

Run the diff comparison script to verify files match the originals:

```bash
./diff_compare.sh
```

## Current Status

- ✅ **Agentic loop** - Fully implemented in `base_coder.py`
- ✅ **Anthropic endpoints** - Supported via LiteLLM
- ✅ **MCP support** - Fully implemented (PR #3937 merged)

## Usage

### Command Line
```bash
# Using Anthropic API
export ANTHROPIC_API_KEY="sk-..."
aider-minimal --model claude-3-7-sonnet-20250219

# With MCP servers
aider-minimal --model claude-3-7-sonnet-20250219 --mcp-servers-file mcp-servers.json
```

### Programmatic
```python
from aider.main import main
from aider.args import Args
import os

# Configure Anthropic-compatible endpoint
os.environ["ANTHROPIC_API_BASE"] = "https://your-custom-endpoint/v1"
os.environ["ANTHROPIC_API_KEY"] = "sk-..."

# Configure MCP servers
args = Args([
    "--model", "claude-3-7-sonnet-20250219",
    "--mcp-servers", "your-mcp-server.json"
])
main(args)
```

## MCP Server Configuration Example

Create a JSON file (`mcp-servers.json`):

```json
{
  "mcpServers": {
    "filesystem": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/path/to/dir"],
      "env": {}
    }
  }
}
```

## Dependencies

Core dependencies:
- `litellm` - LLM API calls (supports Anthropic, OpenAI, etc.)
- `mcp` - Model Context Protocol client
- `jsonschema` - Function schema validation
- `rich` - Terminal output formatting
- `pydantic` - Data models

See `requirements.txt` for the complete list.

## Package Structure

```
minimal_set/
├── aider/
│   └── mcp/
│       ├── __init__.py
│       └── server.py
├── args.py
├── base_coder.py
├── base_prompts.py
├── diff_compare.sh
├── llm.py
├── main.py
├── models.py
├── pyproject.toml
├── README.md
├── requirements.txt
└── sendchat.py
```

## References

- Main documentation: `/usr/local/lib/node_modules/@mariozechner/pi-coding-agent/README.md`
- MCP PR #3937: Adds MCP client via LiteLLM's `experimental_mcp_client`
- Original files: `/home/dabajabaza/Documents/Workspace/aider/aider/`

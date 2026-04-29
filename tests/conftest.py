"""Pytest configuration — load test environment before anything else."""

import os
from pathlib import Path
from dotenv import load_dotenv

_env_path = Path(__file__).parent / ".env"
if _env_path.exists():
    load_dotenv(_env_path, override=True)

# Purge forbidden auth-token env vars that may leak from the host shell.
# The Anthropic SDK reads ANTHROPIC_AUTH_TOKEN and will prefer it over
# ANTHROPIC_API_KEY, causing 401 errors against third-party endpoints.
for _bad in ("ANTHROPIC_AUTH_TOKEN", "OPENAI_AUTH_TOKEN"):
    os.environ.pop(_bad, None)

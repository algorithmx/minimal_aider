#!/usr/bin/env python
"""Entry point for running aider as a module."""

import sys

from aider.main import main

if __name__ == "__main__":
    status = main()
    sys.exit(status)

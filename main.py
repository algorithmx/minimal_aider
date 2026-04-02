#!/usr/bin/env python
"""
Entry point for minimal_aider.
Simply imports and runs from aider.main.
"""

import sys

from aider.main import main

if __name__ == "__main__":
    status = main()
    sys.exit(status)

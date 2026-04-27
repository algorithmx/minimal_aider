"""
Reasoning content handling utilities.

Provides functions to handle reasoning/thinking content from models.
"""

import re

# Default reasoning tag
REASONING_TAG = "reasoning"


def remove_reasoning_content(content, reasoning_tag=None):
    """Remove reasoning content from response."""
    if content is None:
        return None
    tag = reasoning_tag or REASONING_TAG
    pattern = rf'<{tag}>.*?</{tag}>'
    return re.sub(pattern, '', content, flags=re.DOTALL).strip()

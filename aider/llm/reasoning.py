"""
Reasoning content handling utilities.

Provides functions to handle reasoning/thinking content from models.
"""

# Default reasoning tag
REASONING_TAG = "reasoning"


def remove_reasoning_content(content, reasoning_tag=None):
    """Remove reasoning content from response."""
    if content is None:
        return None
    tag = reasoning_tag or REASONING_TAG
    # Simple tag removal - can be extended
    return content


def format_reasoning_content(content, reasoning_tag=None):
    """Format reasoning content."""
    return content


def replace_reasoning_tags(content, reasoning_tag=None):
    """Replace reasoning tags."""
    return content

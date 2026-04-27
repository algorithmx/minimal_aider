"""
LLM utility functions.

Provides helper functions for message validation.
"""

def sanity_check_messages(messages):
    """Check if messages alternate between user and assistant."""
    last_role = None
    last_non_system_role = None

    for msg in messages:
        role = msg.get("role")
        if role == "system":
            continue

        if last_role and role == last_role:
            raise ValueError(f"Messages don't alternate user/assistant: {messages}")

        last_role = role
        last_non_system_role = role

    return last_non_system_role == "user"


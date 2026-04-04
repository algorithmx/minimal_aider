"""
LLM utility functions.

Provides helper functions for message validation and model settings management.
"""

import os
from pathlib import Path

import yaml

from aider.llm.models import MODEL_SETTINGS, ModelSettings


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


def register_models(model_settings_fnames):
    """Register model settings from files."""
    files_loaded = []
    for model_settings_fname in model_settings_fnames:
        if not os.path.exists(model_settings_fname):
            continue

        if not Path(model_settings_fname).read_text().strip():
            continue

        try:
            with open(model_settings_fname, "r") as model_settings_file:
                model_settings_list = yaml.safe_load(model_settings_file)

            for model_settings_dict in model_settings_list:
                model_settings = ModelSettings(**model_settings_dict)
                MODEL_SETTINGS[:] = [ms for ms in MODEL_SETTINGS if ms.name != model_settings.name]
                MODEL_SETTINGS.append(model_settings)
        except Exception as e:
            raise Exception(f"Error loading model settings from {model_settings_fname}: {e}")
        files_loaded.append(model_settings_fname)

    return files_loaded

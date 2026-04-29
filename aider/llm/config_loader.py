"""Model configuration loading and settings matching."""

from __future__ import annotations

import logging
import os
from dataclasses import fields
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

from aider.llm.provider_detector import PROVIDER_OPENAI

if TYPE_CHECKING:
    from aider.llm.models import ModelSettings


class ModelConfigLoader:
    """Loads and matches model-specific settings from YAML resources."""

    def __init__(self):
        self._settings = []
        self._defaults_loaded = False

    def load_defaults(self):
        """Load built-in model settings from package resources."""
        if self._defaults_loaded:
            return
        from aider.llm.models import ModelSettings

        try:
            import importlib_resources

            model_settings_path = (
                importlib_resources.files("aider.resources") / "model-settings.yml"
            )
            model_settings_list = yaml.safe_load(model_settings_path.read_text())
            for model_settings_dict in model_settings_list:
                self._settings.append(ModelSettings(**model_settings_dict))
            self._defaults_loaded = True
        except Exception as e:
            logging.warning(f"Failed to load model settings: {e}")

    def register_from_files(self, model_settings_fnames):
        """Register model settings from user-provided files.

        Returns:
            List of file paths that were successfully loaded.
        """
        self.load_defaults()
        from aider.llm.models import ModelSettings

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
                    self._settings[:] = [
                        ms for ms in self._settings if ms.name != model_settings.name
                    ]
                    self._settings.append(model_settings)
            except Exception as e:
                raise Exception(
                    f"Error loading model settings from {model_settings_fname}: {e}"
                )
            files_loaded.append(model_settings_fname)

        return files_loaded

    def find_settings(self, model_name):
        """Find exact-match ModelSettings for a model name."""
        self.load_defaults()
        for ms in self._settings:
            if model_name == ms.name:
                return ms
        return None

    def get_extra_params_settings(self):
        """Return the special 'aider/extra_params' settings entry if present."""
        self.load_defaults()
        for ms in self._settings:
            if ms.name == "aider/extra_params":
                return ms
        return None

    def apply_to(self, settings, model_name, provider):
        """Apply exact, generic, and extra parameter settings to a ModelSettings object.

        Args:
            settings: ModelSettings instance to mutate.
            model_name: Canonical model name.
            provider: Detected provider string.
        """
        self.load_defaults()
        from aider.llm.models import ModelSettings

        exact_match = False
        ms = self.find_settings(model_name)
        if ms is not None:
            self._copy_fields(settings, ms)
            exact_match = True

        if settings.accepts_settings is None:
            settings.accepts_settings = []

        model_lower = model_name.lower()

        if not exact_match:
            self._apply_generic(settings, model_lower, provider)

        # Apply override settings
        extra = self.get_extra_params_settings()
        if extra and extra.extra_params and extra.name == "aider/extra_params":
            if not settings.extra_params:
                settings.extra_params = {}

            for key, value in extra.extra_params.items():
                if isinstance(value, dict) and isinstance(
                    settings.extra_params.get(key), dict
                ):
                    settings.extra_params[key] = {
                        **settings.extra_params[key],
                        **value,
                    }
                else:
                    settings.extra_params[key] = value

    @staticmethod
    def _copy_fields(target, source):
        """Copy fields from one ModelSettings instance to another."""
        from aider.llm.models import ModelSettings

        for field in fields(ModelSettings):
            val = getattr(source, field.name)
            setattr(target, field.name, val)

        if target.reasoning_tag is None and target.remove_reasoning is not None:
            target.reasoning_tag = target.remove_reasoning

    @staticmethod
    def _apply_generic(settings, model_lower, provider):
        """Apply settings based on model name patterns."""
        if "claude" in model_lower:
            settings.edit_format = "diff"
            settings.use_repo_map = True
            settings.examples_as_sys_msg = True
            settings.reminder = "user"
            if "3-7-sonnet" in model_lower:
                if "thinking_tokens" not in settings.accepts_settings:
                    settings.accepts_settings.append("thinking_tokens")
            return

        # Ollama / local models — sensible defaults
        if provider == PROVIDER_OPENAI:
            settings.edit_format = "whole"
            settings.use_repo_map = False
            settings.streaming = True
            return

        # Default
        if settings.edit_format == "diff":
            settings.use_repo_map = True

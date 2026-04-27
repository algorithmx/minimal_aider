# God Class Audit: `Model` — `aider/llm/models.py`

**Date:** 2026-04-27
**Scope:** `aider/llm/models.py` (688 lines)

---

## Summary

The `Model` class (21 methods, ~470 lines) inherits from the `ModelSettings` dataclass (17 config fields) and accumulates API calls, retry logic, token counting, image processing, provider detection, sub-model instantiation, and configuration. It is the single point of coupling between LLM configuration and LLM execution — two concerns that should be separated.

---

## Class Structure

```
models.py (688 lines)
├── ModelSettings (@dataclass, 36 lines, 0 methods)
├── ModelInfoManager (12 lines, 1 method)
├── Model(ModelSettings)      ← God Class (21 methods, ~470 lines)
├── 4 module-level functions  (_detect_provider, _normalize_openai_messages,
│                               _convert_tools_to_openai, register_models)
└── Module-level mutable state (MODEL_SETTINGS list, model_info_manager singleton)
```

### Inheritance

```
ModelSettings (@dataclass)
  └── Model  (adds API execution, provider dispatch, token counting, image, etc.)
```

The inheritance is backwards: **configuration is the base class, execution is the subclass**. This means any code holding a `Model` reference also holds all 17 config fields. The typical pattern would be composition — a `ModelClient` that *has* a `ModelSettings`.

---

## Responsibility Breakdown

| # | Responsibility | Lines | Methods |
|---|---------------|-------|---------|
| 1 | Configuration (ModelSettings fields) | 36 | 0 (inherited dataclass) |
| 2 | Provider detection & API key validation | ~30 | `validate_environment` + `_detect_provider` (module fn) |
| 3 | API client construction & dispatch | ~30 | `_get_llm_client`, `send_completion` |
| 4 | Anthropic completion pipeline | ~80 | `_send_completion_anthropic` |
| 5 | OpenAI-compatible completion pipeline | ~50 | `send_completion_openai` |
| 6 | Tool format conversion | ~50 | `_convert_tools_to_openai` (module fn) |
| 7 | Message normalization | ~25 | `_normalize_openai_messages` (module fn) |
| 8 | Token counting (heuristic) | ~20 | `token_count`, `tokenizer` |
| 9 | Image processing & token cost | ~30 | `token_count_for_image`, `get_image_size` |
| 10 | Model settings application | ~40 | `configure_model_settings`, `apply_generic_model_settings`, `_copy_fields` |
| 11 | Weak/editor sub-model creation | ~40 | `get_weak_model`, `get_editor_model` |
| 12 | Thinking token budget | ~40 | `set_thinking_tokens`, `parse_token_value`, `get_thinking_tokens`, `get_raw_thinking_tokens` |
| 13 | Repo map token calculation | ~10 | `get_repo_map_tokens` |
| 14 | Exception handler factory | ~5 | `_get_exceptions` |
| 15 | Module-level mutable state | ~15 | `MODEL_SETTINGS`, `model_info_manager`, `MODEL_ALIASES`, `DEFAULT_MODEL_NAME` |

**13 distinct responsibilities** packed into one class and one module.

---

## Specific Problems

### 1. Inheritance Inversion

```python
class Model(ModelSettings):
```

`ModelSettings` is a pure data container (dataclass). `Model` adds 21 methods on top. Any code that needs just the config now gets the entire API client. The `get_weak_model()` and `get_editor_model()` methods create **recursive `Model` instances** — meaning each sub-model is a full API client with its own settings, provider detection, and client construction.

### 2. Duplicated Temperature Handling (L8 in audit report)

```python
# _send_completion_anthropic (lines 532-538)
if self.use_temperature is not False:
    if temperature is None:
        if isinstance(self.use_temperature, bool):
            temperature = 0
        else:
            temperature = float(self.use_temperature)
    kwargs["temperature"] = temperature

# send_completion_openai (lines 616-622) — identical 7 lines
if self.use_temperature is not False:
    if temperature is None:
        if isinstance(self.use_temperature, bool):
            temperature = 0
        else:
            temperature = float(self.use_temperature)
    kwargs["temperature"] = temperature
```

### 3. Duplicated `_get_llm_client()` Pattern

Both `_send_completion_anthropic` and `send_completion_openai` call `self._get_llm_client()` independently. The client type is chosen once at init, but the dispatch isn't abstracted — both methods repeat the full pipeline with slightly different kwarg handling.

### 4. Module-Level Mutable State

```python
MODEL_SETTINGS = []  # mutated by register_models()
model_info_manager = ModelInfoManager()  # global singleton
```

`MODEL_SETTINGS` is loaded at import time via `yaml.safe_load()` and mutated by `register_models()`. This creates:
- Import-time I/O side effects
- Global mutable state that persists across tests
- No way to reset or isolate between test runs

### 5. Provider Detection Scattered Across 3 Places

- `_detect_provider()` (module-level function, lines 137-159)
- `Model.__init__()` strips `ollama/` / `openai/` prefixes (lines 224-232)
- `configure_model_settings()` / `apply_generic_model_settings()` re-checks `self.provider` for defaults (lines 325-347)

### 6. Token Counting is Char-Counting

```python
def token_count(self, messages):
    # ...
    return total // 4  # chars ÷ 4 heuristic
```

No actual tokenizer integration. The `tokenizer()` method (line 393) returns `None`. The `chars // 4` heuristic is duplicated in `OllamaClient.count_tokens()`.

### 7. Image Processing in the Model Class

`get_image_size()` and `token_count_for_image()` use PIL to open image files and calculate Anthropic-specific tile-based token costs. This is:
- A presentation concern (image encoding lives in `file_manager.py`)
- An API-specific calculation that varies by provider
- Mixed with model configuration and completion dispatch

### 8. Sub-Model Creation is Recursive Construction

`get_weak_model()` and `get_editor_model()` (lines 348-391) instantiate new `Model` objects directly — each carries its own `_llm_client`, provider detection, environment validation, and settings application. This couples the factory pattern into the class itself.

---

## Caller Analysis

### Production callers

| Caller | What it uses |
|--------|-------------|
| `coder.py` | `main_model.name`, `main_model.info`, `main_model.streaming`, `main_model.cache_control`, `main_model.token_count()`, `main_model.edit_format` |
| `stream_handler.py` | `model.name`, `model.streaming` |
| `message_builder.py` | `main_model.info`, `main_model.edit_format`, `main_model.name` |
| `agent_runtime.py` | `main_model.send_completion()` (via Model.send) |
| `tool_runtime.py` | `main_model.info`, `main_model.token_count_for_image()`, `main_model.name` |
| `file_manager.py` | `model` passed for image message formatting |

### Test callers (7 test files)

Tests primarily exercise `send_completion_openai()`, provider detection, token counting, and model construction.

---

## Severity Assessment

| Problem | Severity | Effort |
|---------|----------|--------|
| 13 responsibilities in one class | LOW (working, deferred) | High (full refactor) |
| Duplicated temperature handling | LOW | Low |
| Module-level mutable state | LOW | Medium |
| `chars // 4` heuristic (no tokenizer) | LOW | Medium |
| Image processing in model class | LOW | Low |
| Recursive sub-model construction | LOW | Low |
| Inheritance inversion (config as base class) | LOW | High |

---

## Proposed Target Architecture

```
ModelSettings (@dataclass)          — pure configuration
ModelConfigLoader                   — YAML loading, settings matching (extracted from module-level)
ProviderDetector                    — auto-detection logic (extracted from _detect_provider)
TokenCounter                        — heuristic + optional real tokenizer (extracted from Model)
ImageProcessor                      — size + token cost (extracted from Model)
AnthropicCompletionClient           — Anthropic pipeline (extracted from _send_completion_anthropic)
OpenAICompletionClient              — OpenAI-compatible pipeline (extracted from send_completion_openai)
CompletionClientFactory             — creates the right client for the provider
Model                               — thin coordinator holding settings + client factory
```

The refactored `Model` would be ~50 lines:
```python
class Model:
    def __init__(self, settings: ModelSettings, client: CompletionClient):
        self.settings = settings
        self.client = client

    def send_completion(self, messages, ...):
        return self.client.send(messages, self.settings, ...)

    @property
    def name(self): return self.settings.name
    # ... a few delegating properties
```

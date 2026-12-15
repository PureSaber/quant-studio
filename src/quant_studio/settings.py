"""Per-request explicit settings; never mutate a running process's environment."""

import os
from contextlib import contextmanager
from contextvars import ContextVar

_settings: ContextVar[dict | None] = ContextVar("studio_settings", default=None)


def current_settings() -> dict | None:
    return _settings.get()


def setting(name: str) -> str | None:
    profile = current_settings()
    chosen = profile["environment"].get(name) if profile is not None else None
    return chosen or os.environ.get(name)


# The legacy bundles are shared. These strategies can also use distinct instruments.
SEPARATE_INPUTS = {
    "options-american-chain",
    "options-lifecycle",
    "inventory-market-making",
    "merger-event-research",
}


def template_workspace(template):
    """Keep frozen sample checkouts independent from active development trees."""
    if template.metadata.get("id") in {
        "crypto-basis-fixture",
        "futures-spread-fixture",
    }:
        fixed = setting("QUANT_STUDIO_FIXTURE_ROOT")
        if fixed:
            return fixed
    return setting("QUANT_WORKSPACE_ROOT")


def input_key(template):
    if template.id in SEPARATE_INPUTS:
        return "QUANT_INPUT_" + template.id.upper().replace("-", "_")
    return template.metadata.get("input_source", {}).get("environment")


def configured_input(template):
    key = input_key(template)
    if not key:
        return None
    return setting(key) or setting(template.metadata["input_source"]["environment"])


def subprocess_environment() -> dict[str, str]:
    profile = current_settings()
    selected = profile["environment"] if profile is not None else {}
    return {**os.environ, **selected, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}


@contextmanager
def use_settings(profile: dict | None):
    token = _settings.set(profile)
    try:
        yield
    finally:
        _settings.reset(token)

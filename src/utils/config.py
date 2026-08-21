"""
Centralised configuration loader.

The pattern:
  - Single source of truth: configs/config.yaml
  - Loaded once, cached in module-level singleton
  - Environment variables override at runtime
  - Dot-notation access via the AttrDict wrapper
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

# Resolve project root once. This file lives at src/utils/config.py,
# so root is two parents up from src/.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "configs" / "config.yaml"


def _load_dotenv(path: Path | None = None) -> None:
    """Minimal .env loader (no third-party dependency).

    Reads KEY=VALUE lines from the project-root .env into os.environ. Existing
    environment variables always win (os.environ.setdefault), so real shell
    config overrides the file. Without this, FRED_API_KEY in .env was never
    seen and live mode silently fell back to synthetic macro data.
    """
    env_path = path or (PROJECT_ROOT / ".env")
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


_load_dotenv()


class AttrDict(dict):
    """Dict with attribute access. Nested dicts are auto-wrapped."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for key, value in list(self.items()):
            if isinstance(value, dict):
                self[key] = AttrDict(value)
            elif isinstance(value, list):
                self[key] = [AttrDict(v) if isinstance(v, dict) else v for v in value]

    def __getattr__(self, item):
        try:
            return self[item]
        except KeyError as e:
            raise AttributeError(item) from e

    def __setattr__(self, key, value):
        self[key] = value


@lru_cache(maxsize=1)
def load_config(path: str | Path | None = None) -> AttrDict:
    """Load and cache the YAML config. Pass an explicit path to override."""
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not cfg_path.exists():
        raise FileNotFoundError(f"Config not found: {cfg_path}")
    with cfg_path.open() as f:
        raw = yaml.safe_load(f)
    cfg = AttrDict(raw)
    cfg["_project_root"] = str(PROJECT_ROOT)
    return cfg


def get_config() -> AttrDict:
    """Public accessor — returns the cached config."""
    return load_config()


def resolve_path(relative: str) -> Path:
    """Resolve a config-relative path against the project root."""
    return PROJECT_ROOT / relative


def get_env(key: str, default: Any = None, required: bool = False) -> str | None:
    """Read an environment variable with optional requirement check."""
    val = os.environ.get(key, default)
    if required and not val:
        raise EnvironmentError(f"Required env var missing: {key}")
    return val

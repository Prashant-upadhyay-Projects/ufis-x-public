"""
Small reusable helpers used across modules.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, date, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


class JsonEncoder(json.JSONEncoder):
    """JSON encoder that handles pandas/numpy/datetime types."""

    def default(self, obj: Any) -> Any:
        if isinstance(obj, (datetime, date, pd.Timestamp)):
            return obj.isoformat()
        if isinstance(obj, (np.integer,)):
            return int(obj)
        if isinstance(obj, (np.floating,)):
            return float(obj)
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        if isinstance(obj, pd.Series):
            return obj.to_dict()
        if isinstance(obj, pd.DataFrame):
            return obj.to_dict(orient="records")
        if hasattr(obj, "model_dump"):  # pydantic
            return obj.model_dump()
        return super().default(obj)


def utc_now() -> datetime:
    """Current UTC time as a NAIVE datetime.

    Exactly what the deprecated `datetime.utcnow()` returned, without the
    deprecation. Naive is deliberate, not an oversight: document timestamps
    throughout this system are parsed naive — from filenames, manifests and
    RSS dates — and mixing an aware `now` with a naive timestamp raises on
    subtraction. Making this aware would therefore not be a tidy-up but a
    breaking change to every age and recency calculation.

    Converting the whole system to timezone-aware datetimes is the correct
    long-term fix and is deliberately not attempted here.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


def save_json(data: Any, path: str | Path, indent: int = 2) -> Path:
    """Persist any payload as JSON, creating parents as needed."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w") as f:
        json.dump(data, f, cls=JsonEncoder, indent=indent)
    return p


def load_json(path: str | Path) -> Any:
    with Path(path).open() as f:
        return json.load(f)


def content_hash(payload: Any) -> str:
    """Deterministic short hash for cache keys / artifact naming."""
    s = json.dumps(payload, cls=JsonEncoder, sort_keys=True, default=str)
    return hashlib.md5(s.encode()).hexdigest()[:12]


def ensure_dir(path: str | Path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def safe_divide(num: float, den: float, default: float = 0.0) -> float:
    """Avoid ZeroDivisionError without try/except clutter."""
    return num / den if den not in (0, 0.0) else default


def winsorize(s: pd.Series, lower: float = 0.01, upper: float = 0.99) -> pd.Series:
    """Cap a series at percentile bounds — standard pre-modelling step."""
    lo, hi = s.quantile([lower, upper])
    return s.clip(lo, hi)


def rolling_zscore(s: pd.Series, window: int) -> pd.Series:
    """Rolling z-score — the heartbeat of regime detection."""
    mu = s.rolling(window).mean()
    sigma = s.rolling(window).std()
    return (s - mu) / sigma.replace(0, np.nan)

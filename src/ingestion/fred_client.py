"""
FRED API wrapper.

The Fed Reserve Economic Data API requires an API key (free). When unavailable,
we generate plausible macroeconomic time series for graceful degradation.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from src.utils.config import get_config, get_env, resolve_path
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)


def _synthetic_macro(series_id: str, start: str, end: str) -> pd.Series:
    """Plausible synthetic series matching FRED column shape."""
    idx = pd.date_range(start=start, end=end, freq="B")
    n = len(idx)
    rng = np.random.default_rng(abs(hash(series_id)) % (2**32 - 1))

    # Reasonable baselines per series id
    presets = {
        "DGS10": (4.2, 0.02),
        "DFF": (5.0, 0.01),
        "IRLTLT01JPM156N": (1.0, 0.03),
        "BOERUKM": (4.5, 0.01),
        "CPIAUCSL": (305.0, 0.001),
        "JPNCPIALLMINMEI": (103.0, 0.001),
        "VIXCLS": (18.0, 0.06),
        "TEDRATE": (0.25, 0.05),
    }
    base, vol = presets.get(series_id, (1.0, 0.02))
    rets = rng.normal(0.0, vol, n)
    rets[n // 2 : n // 2 + 30] += vol * 1.5  # mid-period stress
    vals = base * np.exp(np.cumsum(rets * 0.1))
    return pd.Series(vals, index=idx, name=series_id)


def fetch_fred_series(
    series_id: str,
    start: str | None = None,
    end: str | None = None,
    use_cache: bool = True,
    strict: bool = False,
) -> pd.Series:
    """
    Fetch a single FRED series.

    Returns a pandas Series indexed by date. Falls back to synthetic on failure
    UNLESS `strict=True`, which raises `DataProvenanceError` instead.

    Use `strict=True` on any path that claims a measurement — backtests,
    validation tests, threshold health. Synthetic data written to cache used to
    be indistinguishable from real data forever after; it is now marked, and in
    strict mode it is refused outright. See `ingestion/provenance.py`.
    """
    from src.ingestion.provenance import (
        DataProvenanceError, clear_synthetic, is_synthetic, mark_synthetic,
    )
    if end is None:
        end = datetime.today().strftime("%Y-%m-%d")
    if start is None:
        start = (datetime.today() - timedelta(days=730)).strftime("%Y-%m-%d")

    cfg = get_config()
    cache_dir = resolve_path(cfg.paths.data_raw) / "fred"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / f"{series_id}_{start}_{end}.parquet"
    if use_cache and cache_path.exists():
        if is_synthetic(cache_path):
            if strict:
                raise DataProvenanceError(
                    f"{series_id}: cached series is SYNTHETIC and a real measurement was "
                    f"required. Delete {cache_path} and re-fetch with a working FRED key.")
            logger.warning("FRED cache hit for %s is SYNTHETIC — not a real measurement",
                           series_id)
        else:
            logger.debug("FRED cache hit: %s", series_id)
        return pd.read_parquet(cache_path).iloc[:, 0]

    api_key = get_env("FRED_API_KEY")
    series: pd.Series | None = None
    if api_key:
        try:
            from fredapi import Fred
            fred = Fred(api_key=api_key)
            series = fred.get_series(series_id, observation_start=start, observation_end=end)
            series.name = series_id
        except Exception as e:
            logger.warning("FRED fetch failed for %s: %s", series_id, e)
            series = None
    else:
        logger.info("FRED_API_KEY missing — using synthetic series for %s", series_id)

    synthetic = series is None or series.empty
    if synthetic:
        if strict:
            raise DataProvenanceError(
                f"{series_id}: no real data available ("
                f"{'no FRED_API_KEY' if not api_key else 'fetch failed or empty'}) and a real "
                f"measurement was required. Refusing to fabricate.")
        logger.warning("FABRICATING synthetic series for %s — this is NOT a measurement",
                       series_id)
        series = _synthetic_macro(series_id, start, end)

    try:
        series.to_frame().to_parquet(cache_path)
        mark_synthetic(cache_path) if synthetic else clear_synthetic(cache_path)
    except Exception:
        pass
    return series


def fetch_all_configured_fred() -> pd.DataFrame:
    """Fetch every series defined in configs.ingestion.fred.series → wide frame."""
    cfg = get_config()
    out = {}
    for name, sid in cfg.ingestion.fred.series.items():
        out[name] = fetch_fred_series(sid)
    df = pd.DataFrame(out).ffill().bfill()
    df.index.name = "Date"
    return df

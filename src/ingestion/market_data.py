"""
Market data ingestion via yfinance.

Design notes:
  - All fetches are cached to data/raw/ by ticker + date range
  - If yfinance import or fetch fails (offline / API limited), we generate
    *deterministic* synthetic data with realistic statistical properties.
    This is essential — the platform must always run end-to-end for demos
    and CI, regardless of network state.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from src.utils.config import get_config, resolve_path
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)


def _cache_path(ticker: str, start: str, end: str) -> Path:
    cfg = get_config()
    cache_dir = resolve_path(cfg.paths.data_raw) / "market"
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = f"{ticker.replace('^', '_').replace('=', '_').replace('.', '_')}_{start}_{end}.parquet"
    return cache_dir / key


def _synthetic_series(
    ticker: str, start: str, end: str, seed_offset: int = 0
) -> pd.DataFrame:
    """Generate plausible OHLCV-style data when live fetch is unavailable."""
    idx = pd.date_range(start=start, end=end, freq="B")
    n = len(idx)
    # Seed deterministically off ticker so results are reproducible
    seed = abs(hash(ticker)) % (2**32 - 1) + seed_offset
    rng = np.random.default_rng(seed)

    # Different vol / drift per asset class — rough proxies
    if "JPY" in ticker:
        base, drift, vol = 145.0, -0.0001, 0.006
    elif "TNX" in ticker or ticker.upper().startswith("DGS"):
        base, drift, vol = 4.2, 0.0, 0.02
    elif "VIX" in ticker or ticker.startswith("^VIX"):
        base, drift, vol = 18.0, 0.0, 0.08
    elif ticker.endswith(".T"):
        base, drift, vol = 2500.0, 0.0002, 0.014
    else:  # generic equity
        base, drift, vol = 100.0, 0.0003, 0.012

    rets = rng.normal(drift, vol, n)
    # Inject a stress regime midway to make it interesting
    stress_start = n // 2
    stress_end = stress_start + max(20, n // 10)
    rets[stress_start:stress_end] -= vol * 1.5

    close = base * np.exp(np.cumsum(rets))
    df = pd.DataFrame(
        {
            "Open": close * (1 + rng.normal(0, 0.001, n)),
            "High": close * (1 + np.abs(rng.normal(0, 0.003, n))),
            "Low": close * (1 - np.abs(rng.normal(0, 0.003, n))),
            "Close": close,
            "Adj Close": close,
            "Volume": rng.integers(1_000_000, 10_000_000, n),
        },
        index=idx,
    )
    df.index.name = "Date"
    return df


def fetch_market_data(
    tickers: list[str] | str,
    start: str | None = None,
    end: str | None = None,
    use_cache: bool = True,
    strict: bool = False,
) -> dict[str, pd.DataFrame]:
    """
    Fetch market data for one or more tickers.

    Returns dict[ticker → DataFrame]. Falls back to deterministic synthetic data
    on failure, which keeps the pipeline runnable anywhere — UNLESS
    `strict=True`, which raises `DataProvenanceError` instead.

    Use `strict=True` wherever a number is being claimed as a measurement. The
    generic synthetic equity is base-100, so a failed `^FTMC` fetch (real:
    ~24,000) or `GBPUSD=X` (real: ~1.34) would silently become a plausible-
    looking series two orders of magnitude out. See `ingestion/provenance.py`.
    """
    from src.ingestion.provenance import (
        DataProvenanceError, clear_synthetic, is_synthetic, mark_synthetic,
    )
    if isinstance(tickers, str):
        tickers = [tickers]
    if end is None:
        end = datetime.today().strftime("%Y-%m-%d")
    if start is None:
        start = (datetime.today() - timedelta(days=730)).strftime("%Y-%m-%d")

    results: dict[str, pd.DataFrame] = {}
    try:
        import yfinance as yf
        yf_available = True
    except ImportError:
        logger.warning("yfinance not installed — falling back to synthetic data")
        yf_available = False

    for ticker in tickers:
        cache_path = _cache_path(ticker, start, end)
        if use_cache and cache_path.exists():
            if is_synthetic(cache_path):
                if strict:
                    raise DataProvenanceError(
                        f"{ticker}: cached series is SYNTHETIC and a real measurement was "
                        f"required. Delete {cache_path} and re-fetch.")
                logger.warning("Cache hit for %s is SYNTHETIC — not a real measurement", ticker)
            else:
                logger.debug("Cache hit: %s", ticker)
            results[ticker] = pd.read_parquet(cache_path)
            continue

        df: pd.DataFrame | None = None
        if yf_available:
            try:
                df = yf.download(
                    ticker, start=start, end=end, progress=False, auto_adjust=False
                )
                if df is None or df.empty:
                    logger.warning("yfinance returned empty for %s", ticker)
                    df = None
                else:
                    # yfinance sometimes returns multi-index columns
                    if isinstance(df.columns, pd.MultiIndex):
                        df.columns = df.columns.get_level_values(0)
            except Exception as e:
                logger.warning("yfinance fetch failed for %s: %s", ticker, e)
                df = None

        synthetic = df is None
        if synthetic:
            if strict:
                raise DataProvenanceError(
                    f"{ticker}: no real price data available and a real measurement was "
                    f"required. Refusing to fabricate.")
            df = _synthetic_series(ticker, start, end)
            logger.warning("FABRICATING synthetic series for %s (%d rows) — NOT a measurement",
                           ticker, len(df))

        try:
            df.to_parquet(cache_path)
            mark_synthetic(cache_path) if synthetic else clear_synthetic(cache_path)
        except Exception:
            # Parquet may not be available in minimal installs
            pass
        results[ticker] = df

    return results


def fetch_macro_proxies(start: str | None = None, end: str | None = None) -> pd.DataFrame:
    """
    One-call helper that returns the macro tickers as a single wide frame
    indexed by date, columns = ticker. Used by the macro engine.
    """
    cfg = get_config()
    tickers = list(cfg.ingestion.yfinance.tickers_macro)
    data = fetch_market_data(tickers, start=start, end=end)

    closes = {}
    for ticker, df in data.items():
        if "Close" in df.columns:
            closes[ticker] = df["Close"]
        elif "Adj Close" in df.columns:
            closes[ticker] = df["Adj Close"]
    out = pd.DataFrame(closes)
    out.index.name = "Date"
    out = out.ffill().bfill()
    return out

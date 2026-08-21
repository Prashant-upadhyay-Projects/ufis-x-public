"""
Data provenance — telling real measurements from fabricated ones.

Both fetchers fall back to synthetic data when a source fails, and both used to
write that fabrication into the SAME cache path as a real series, with nothing
to distinguish them. Once written it was indistinguishable from a genuine
observation for every subsequent run, forever.

That was survivable while Japan was the only market, because the synthetic
presets were written for Japan's series and were at least the right order of
magnitude. It is not survivable now:

    IRLTLT01GBM156N (UK 10y gilt)  no preset -> random walk around 1.0
    IUDSOIA         (SONIA)        no preset -> random walk around 1.0
    ^FTMC           (FTSE 250)     generic equity -> base 100 (real: ~24,000)
    GBPUSD=X                       generic equity -> base 100 (real: ~1.34)

A gilt series quietly reading 1.0% would not crash anything. It would just make
every UK regime, backtest and threshold wrong, silently and permanently.

TWO DEFENCES
------------
1. `mark_synthetic` writes a sidecar marker beside the cache file, so fabricated
   data is labelled on disk and stays labelled. Caches with no marker predate
   this and are treated as real — verified true at the time it was introduced.
2. `strict=True` raises instead of fabricating. Every path that CLAIMS A
   MEASUREMENT — backtests, the LDI test, the contagion A/B, threshold health —
   should use it. That is the house rule ("fail loudly on validation paths")
   made enforceable rather than aspirational.
"""
from __future__ import annotations

from pathlib import Path

from src.utils.logging_setup import get_logger

logger = get_logger(__name__)


class DataProvenanceError(RuntimeError):
    """A real measurement was required and could not be obtained.

    Raised instead of silently substituting synthetic data. Never catch this to
    fall back — that reinstates exactly the failure it exists to prevent.
    """


def marker_for(cache_path: Path) -> Path:
    """Sidecar path marking a cache entry as fabricated."""
    return Path(str(cache_path) + ".synthetic")


def mark_synthetic(cache_path: Path) -> None:
    try:
        marker_for(cache_path).write_text("synthetic\n", encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def clear_synthetic(cache_path: Path) -> None:
    """A real fetch overwriting a previously synthetic entry clears the mark."""
    try:
        m = marker_for(cache_path)
        if m.exists():
            m.unlink()
    except Exception:  # noqa: BLE001
        pass


def is_synthetic(cache_path: Path) -> bool:
    return marker_for(cache_path).exists()


# ---------------------------------------------------------------------------
# Sanity ranges: a coarse "is this the right order of magnitude" check.
# These are NOT calibration — they exist to catch a series that has silently
# become something else entirely, which is the failure mode that does not
# announce itself. Wide on purpose; a breach means investigate, not retune.
# ---------------------------------------------------------------------------
PLAUSIBLE_RANGES: dict[str, tuple[float, float]] = {
    # FRED
    "IRLTLT01GBM156N": (-1.0, 20.0),
    "IRLTLT01JPM156N": (-1.0, 12.0),
    "IUDSOIA": (-1.0, 20.0),
    "DGS10": (0.0, 20.0),
    "VIXCLS": (5.0, 100.0),
    "IRSTCI01JPM156N": (-1.0, 12.0),
    # Market
    "^FTSE": (2000.0, 40000.0),
    "^FTMC": (5000.0, 80000.0),
    "^N225": (5000.0, 150000.0),
    "IGLT.L": (3.0, 40.0),
    "VGOV.L": (5.0, 60.0),
    "GBPUSD=X": (0.8, 2.6),
    "JPY=X": (50.0, 250.0),
    "SPY": (50.0, 2000.0),
    "EEM": (10.0, 200.0),
    "TLT": (40.0, 300.0),
    "GC=F": (200.0, 20000.0),
    "2561.T": (500.0, 6000.0),
    "7203.T": (300.0, 10000.0),
    "SHY": (50.0, 150.0),
}


def check_range(name: str, last_value: float) -> tuple[bool, str]:
    """Is this series' latest value the right order of magnitude?"""
    rng = PLAUSIBLE_RANGES.get(name)
    if rng is None:
        return True, "no range defined"
    lo, hi = rng
    if lo <= last_value <= hi:
        return True, f"within [{lo:g}, {hi:g}]"
    return False, f"{last_value:g} OUTSIDE [{lo:g}, {hi:g}] — series may not be what it claims"

"""
Numerical Brain — the structured lane's MacroState producer.
============================================================

The Numerical half of the Two-Brain OS. It turns market/macro numbers into a
single v4 ``MacroState`` (regime + stress sub-indices) using the REAL macro
engine classifier — the same code path for both modes:

  - mode="live"      MacroEngine().run() → latest MacroState
                     (live FRED+yfinance; synthetic fallback when keys/network
                      are absent, so it always runs).
  - mode="snapshot"  Classify a stored point-in-time (the Aug-2024 yen-carry
                     unwind) through the SAME classify_regime + stress code, so
                     the snapshot regime is *computed*, not a hardcoded label.

Its output is one of the two inputs the ACL fuses (the other is IFLState from
the Narrative Brain). Keeping a single producer here means P3 fuses one well-
defined object, and P4's Tempo Layer can treat "run the Numerical Brain" as one
cheap-tier step.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from src.macro_engine.engine import MacroEngine
from src.macro_engine.regime_classifier import classify_regime
from src.macro_engine.stress_indicators import compute_stress_indicators
from src.utils.logging_setup import get_logger
from src.utils.schemas import MacroState

logger = get_logger(__name__)

SNAPSHOT_PATH = Path("data/trial_snapshot/snapshot.json")


def _macro_state_from_row(row: pd.Series, when: datetime) -> MacroState:
    """Mirror of MacroEngine._snapshot_latest, for a single classified row."""
    return MacroState(
        timestamp=when,
        regime=row["regime"],
        volatility_state=row["volatility_state"],
        confidence=float(row["regime_confidence"]),
        liquidity_stress=float(row["liquidity_stress"]),
        rate_pressure=float(row["rate_pressure"]),
        currency_stress=float(row["currency_stress"]),
        risk_appetite=float(row["risk_appetite"]),
        rate_differential_bps=float(row["rate_diff_bps"]),
        jpy_30d_change=float(row["jpy_30d_chg"]),
        jgb_10yr_yield=float(row["jp_10yr"]),
        vix=float(row["vix"]),
        narrative=row["regime_drivers"],
    )


def from_live(start: str | None = None, end: str | None = None) -> MacroState:
    """Latest MacroState from the live engine (synthetic fallback offline)."""
    _, state = MacroEngine().run(start=start, end=end, persist=False)
    return state


def from_snapshot(path: Path = SNAPSHOT_PATH) -> MacroState:
    """Classify a stored point-in-time through the real classifier + stress code."""
    snap = json.loads(Path(path).read_text(encoding="utf-8"))
    ms = snap["macro_state"]

    # One-row frame with exactly the columns the real classifier + stress code read.
    row = {
        "usdjpy": ms["usdjpy"],
        "us_10yr": ms["us_10y_yield"],
        "jp_10yr": ms["jp_10y_yield"],
        "vix": ms["vix"],
        "rate_diff_bps": ms["us_jp_rate_differential"] * 100.0,
        "jpy_30d_chg": ms["jpy_30d_chg"],
        "rate_diff_velocity": ms["rate_diff_velocity_bps"],
        "jpy_vol_30d": ms["jpy_vol_30d"],
        "jgb_velocity": ms["jgb_velocity"],
    }
    df = pd.DataFrame([row])
    df = compute_stress_indicators(df)
    df = classify_regime(df)

    asof = ms.get("asof", "2024-08-05T16:00:00+00:00").replace("Z", "+00:00")
    return _macro_state_from_row(df.iloc[0], datetime.fromisoformat(asof))


def from_market(profile, start: str | None = None, end: str | None = None) -> MacroState:
    """Latest MacroState for any market profile, via the generic frame builder.

    Japan keeps its own `MacroEngine` path so every validated result stands;
    this serves the profiles that came after it. The regime is CANONICAL here
    (carry_on..fiscal_crisis) — presentation translates via
    `MarketProfile.to_display()`, so downstream code that keys on regime names
    (ACL, sizing, memory) keeps working unchanged.
    """
    import pandas as pd

    from src.markets.frame import build_macro_frame, percentile_thresholds

    end = end or pd.Timestamp.today().strftime("%Y-%m-%d")
    start = start or (pd.Timestamp(end) - pd.DateOffset(years=12)).strftime("%Y-%m-%d")
    df = build_macro_frame(profile, start, end)

    resolved = percentile_thresholds(df, profile)
    thresholds = _Thresholds({
        "jgb_10yr_crisis_pct": resolved.get("long_rate_crisis", 2.5),
        "jgb_10yr_spike_pct": resolved.get("long_rate_spike", 1.5),
        "jpy_appreciation_30d": resolved.get("fx_stress_30d", -0.04),
        "jpy_appreciation_30d_crisis": resolved.get("fx_crisis_30d", -0.08),
        "vix_stress": resolved.get("vol_stress", 25.0),
        "vix_unwind": resolved.get("vol_unwind", 35.0),
        "vix_crisis": resolved.get("vol_crisis", 50.0),
    })
    # Driver wording comes from the profile, but the regime LABEL stays
    # canonical: `MacroState.regime` feeds the ACL, sizing and memory, all of
    # which key on the canonical names. Passing the UK ladder here would emit
    # "gilt_stress" into code that has never heard of it.
    from src.markets.profile import CANONICAL_LADDER
    df = classify_regime(compute_stress_indicators(df), thresholds=thresholds,
                         regime_ladder=CANONICAL_LADDER, profile=profile)
    row = df.iloc[-1]
    return _macro_state_from_row(row, df.index[-1].to_pydatetime())


class _Thresholds(dict):
    """Attribute access, so resolved percentile levels drop into the classifier,
    which reads `thresholds.<name>` from the Japan config object."""

    def __getattr__(self, item):
        try:
            return self[item]
        except KeyError as e:
            raise AttributeError(item) from e


def build_macro_state(mode: str = "live", market: str = "japan") -> MacroState:
    """Single entry point for the Numerical Brain.

    `market` defaults to japan so every existing caller is unaffected. Note
    that non-Japan markets have no bundled snapshot, so they always read live.
    """
    if market and str(market).lower() != "japan":
        from src.markets import get_profile
        return from_market(get_profile(market))
    if mode == "live":
        return from_live()
    if mode == "snapshot":
        return from_snapshot()
    raise ValueError(f"unknown mode {mode!r}; use 'live' or 'snapshot'")


if __name__ == "__main__":
    for mode in ("snapshot", "live"):
        st = build_macro_state(mode)
        print(f"\n=== Numerical Brain — mode={mode} ===")
        print(f"  regime     : {st.regime}  (confidence {st.confidence:.2f})")
        print(f"  vol_state  : {st.volatility_state}")
        print(f"  drivers    : {st.narrative}")
        print(
            f"  inputs     : vix={st.vix:.1f}  jp_10yr={st.jgb_10yr_yield:.3f}  "
            f"rate_diff={st.rate_differential_bps:.0f}bps  jpy_30d={st.jpy_30d_change:+.1%}"
        )
        print(
            f"  stress     : liq={st.liquidity_stress:.2f}  rate={st.rate_pressure:.2f}  "
            f"fx={st.currency_stress:.2f}  appetite={st.risk_appetite:.2f}"
        )

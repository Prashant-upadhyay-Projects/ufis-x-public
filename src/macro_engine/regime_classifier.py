"""
Japan macro regime classifier.

Hybrid design:
  1. Rule-based primary classifier (theoretically grounded, fully interpretable)
  2. Optional ML override at boundaries (LightGBM, trained on labeled history)

Four regimes:
  carry_on       — baseline; carry trade profitable, JPY stable
  carry_stress   — early warning; rate diff narrowing, JPY vol rising
  carry_unwind   — active unwind; sharp JPY appreciation, equity drawdown
  fiscal_crisis  — JGB market in trouble; BoJ intervention environment

The classifier produces both a label AND a confidence score derived from
how many corroborating signals are firing. This is essential for the ACL.
"""
from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd

from src.utils.config import get_config
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)

RegimeLabel = Literal["carry_on", "carry_stress", "carry_unwind", "fiscal_crisis"]


def _vol_state(vix: float, thresholds) -> str:
    if vix >= float(thresholds.vix_crisis):
        return "extreme"
    if vix >= float(thresholds.vix_unwind):
        return "high"
    if vix >= float(thresholds.vix_stress):
        return "elevated"
    return "calm"


def _labels(profile=None):
    """Driver wording for a market; Japan's is the default."""
    if profile is not None:
        return profile.drivers
    from src.markets.profile import DriverLabels
    return DriverLabels()


def classify_single(row: pd.Series, thresholds, profile=None) -> tuple[RegimeLabel, float, list[str]]:
    """
    Classify a single point-in-time. Returns (regime, confidence, drivers).

    Decision logic — checked from most-severe to least:
      fiscal_crisis: JGB >= crisis_pct, OR yen DEPRECIATING while JGB yields rise
                     (the Truss / loss-of-credibility pattern), OR VIX > 50
      carry_unwind:  JPY 30d <= -4% (yen appreciation; <= -8% = severe unwind),
                     OR rate_diff_velocity sharply negative, OR VIX > 35
      carry_stress:  rate_diff compression OR VIX > 25 OR JPY vol elevated
      else:          carry_on
    """
    drivers: list[str] = []
    score_crisis = 0
    score_unwind = 0
    score_stress = 0
    L = _labels(profile)

    jgb = float(row.get("jp_10yr", 0.0))
    jpy_chg = float(row.get("jpy_30d_chg", 0.0))
    vix = float(row.get("vix", 15.0))
    rate_diff_vel = float(row.get("rate_diff_velocity", 0.0))
    jpy_vol = float(row.get("jpy_vol_30d", 0.06))
    jgb_vel = float(row.get("jgb_velocity", 0.0))

    # The credibility-break direction is NOT always the negation of the unwind
    # direction. The yen appreciates in a carry unwind and depreciates in a
    # fiscal break (two directions); sterling falls in both (one direction).
    # Markets that differ supply `fx_credibility_move`; Japan falls through to
    # the unwind feature unchanged.
    fx_cred = float(row.get("fx_credibility_move", jpy_chg))

    crisis_appreciation = float(thresholds.jpy_appreciation_30d_crisis)  # e.g. -0.08

    # --- Crisis tests (FISCAL / bond-market dimension only) ------------------
    # fiscal_crisis is a JGB / fiscal-credibility event, NOT a violent carry
    # unwind. A high JGB LEVEL is NECESSARY but not SUFFICIENT on its own: a
    # single hairline breach of the crisis threshold with otherwise calm markets
    # must not sound the top alarm. So JGB-extreme scores +1 and needs a second,
    # corroborating stress signal (rising JGB, VIX elevated, rate-diff collapsing,
    # or yen unwinding) to reach fiscal_crisis. The "Truss pattern" (yen
    # depreciating while JGB yields rise) is inherently two-signal and stands alone.
    jgb_extreme = jgb >= float(thresholds.jgb_10yr_crisis_pct)
    jgb_rising = jgb_vel >= 0.15
    if jgb_extreme:
        score_crisis += 1
        drivers.append(f"{L.long_rate} at {jgb:.2f}% breaches crisis threshold")
        corroborators = [
            (f"{L.long_rate_short} still rising fast", jgb_rising),
            ("VIX elevated", vix >= float(thresholds.vix_unwind)),
            ("rate differential collapsing", rate_diff_vel < -75),
            (f"{L.currency.lower()} in {L.unwind_term}",
             jpy_chg <= float(thresholds.jpy_appreciation_30d)),
        ]
        fired = [name for name, cond in corroborators if cond]
        if fired:
            score_crisis += 1
            drivers.append("corroborated by: " + ", ".join(fired))
    if fx_cred >= 0.05 and jgb_rising:
        score_crisis += 2
        drivers.append(
            f"{L.currency} depreciating {fx_cred:+.1%} while {L.long_rate_short} yields rising "
            f"({jgb_vel:+.2f}pp/30d) — fiscal-credibility ({L.crisis_pattern}) pattern"
        )
    if vix >= float(thresholds.vix_crisis):
        score_crisis += 1
        drivers.append(f"VIX at {vix:.1f} indicates panic")

    # --- Unwind tests (yen APPRECIATION = carry trade unwinding) -------------
    if jgb >= float(thresholds.jgb_10yr_spike_pct):
        score_unwind += 1
        drivers.append(f"{L.long_rate} elevated at {jgb:.2f}%")
    if jgb_extreme:
        # An extreme JGB level always elevates the regime to at least carry_unwind,
        # even uncorroborated — so a high JGB never lands back in calm carry_on.
        score_unwind += 1
        drivers.append(f"{L.long_rate} at crisis-level {jgb:.2f}% — regime elevated")
    if jpy_chg <= float(thresholds.jpy_appreciation_30d):
        score_unwind += 2
        drivers.append(f"{L.currency_code} 30d move {jpy_chg:+.1%} — {L.unwind_term} territory")
    if jpy_chg <= crisis_appreciation:
        score_unwind += 2
        drivers.append(f"{L.currency_code} 30d move {jpy_chg:+.1%} — "
                       f"severe (crisis-magnitude) {L.unwind_term}")
    if vix >= float(thresholds.vix_unwind):
        score_unwind += 1
        drivers.append(f"VIX at {vix:.1f} — heightened stress")
    if rate_diff_vel < -75:
        score_unwind += 1
        drivers.append(f"Rate diff compressing rapidly ({rate_diff_vel:+.0f} bps/30d)")

    # --- Stress tests --------------------------------------------------------
    if vix >= float(thresholds.vix_stress):
        score_stress += 1
        drivers.append(f"VIX at {vix:.1f} — early stress signal")
    if rate_diff_vel < -30:
        score_stress += 1
        drivers.append(f"Rate diff compressing ({rate_diff_vel:+.0f} bps/30d)")
    if jpy_vol > 0.10:
        score_stress += 1
        drivers.append(f"{L.currency_code} realized vol elevated ({jpy_vol:.1%})")

    # --- Decision waterfall --------------------------------------------------
    if score_crisis >= 2:
        regime: RegimeLabel = "fiscal_crisis"
        confidence = min(1.0, 0.55 + 0.15 * score_crisis)
    elif score_unwind >= 2:
        regime = "carry_unwind"
        confidence = min(1.0, 0.55 + 0.10 * score_unwind)
    elif score_stress >= 1:
        regime = "carry_stress"
        confidence = min(1.0, 0.55 + 0.10 * score_stress)
    else:
        regime = "carry_on"
        confidence = 0.80  # high confidence in calm states

    if not drivers:
        drivers = ["No stress indicators triggered"]

    return regime, confidence, drivers


def classify_regime(df: pd.DataFrame, thresholds=None,
                    regime_ladder: tuple[str, ...] | None = None,
                    profile=None) -> pd.DataFrame:
    """
    Apply the classifier to a full macro frame.

    `thresholds` defaults to the Japan config values, preserving every existing
    caller. A market profile passes its own resolved levels instead — which for
    the UK are rolling percentiles rather than fixed numbers.

    `regime_ladder` renames the four severity states for a non-Japan market
    (e.g. stable / funding_stress / gilt_stress / fiscal_crisis). The waterfall,
    scoring and corroboration gating are unchanged — only the labels differ.

    Returns the input frame with added columns:
      regime, regime_confidence, volatility_state, regime_drivers
    """
    if thresholds is None:
        thresholds = get_config().macro_engine.thresholds
    # A profile supplies its own ladder and driver wording; an explicit
    # `regime_ladder=` still wins, so existing callers are unaffected.
    if regime_ladder is None and profile is not None:
        regime_ladder = profile.regime_ladder
    rename = (dict(zip(("carry_on", "carry_stress", "carry_unwind", "fiscal_crisis"),
                       regime_ladder)) if regime_ladder else None)

    regimes, confidences, vol_states, drivers_list = [], [], [], []
    for _, row in df.iterrows():
        regime, confidence, drivers = classify_single(row, thresholds, profile=profile)
        regimes.append(rename.get(regime, regime) if rename else regime)
        confidences.append(confidence)
        vol_states.append(_vol_state(float(row.get("vix", 15.0)), thresholds))
        drivers_list.append("; ".join(drivers[:3]))

    out = df.copy()
    out["regime"] = regimes
    out["regime_confidence"] = confidences
    out["volatility_state"] = vol_states
    out["regime_drivers"] = drivers_list

    # Stability: a regime is only "transitioned" if it persists for 2+ days
    out["regime_stable"] = (
        out["regime"] == out["regime"].shift(1)
    ) & (out["regime"] == out["regime"].shift(2))

    logger.info(
        "Regime distribution:\n%s",
        out["regime"].value_counts().to_string(),
    )
    return out

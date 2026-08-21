"""
Stress indicator sub-systems.

Four institutional stress measures, each scaled to [0, 1]:
  - liquidity_stress    (proxy: VIX + TED spread velocity)
  - rate_pressure       (proxy: rate_diff narrowing + JGB spike)
  - currency_stress     (proxy: JPY appreciation velocity + realized vol)
  - risk_appetite       (inverse — closer to 0 means risk-off)

These feed both the regime classifier and the dashboard's "stress sub-card" view.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.utils.config import get_config


def _normalize(value: float, lo: float, hi: float) -> float:
    """Clamp + scale a value to [0, 1] given bounds."""
    if hi <= lo:
        return 0.0
    return float(np.clip((value - lo) / (hi - lo), 0.0, 1.0))


def compute_stress_indicators(japan_macro: pd.DataFrame) -> pd.DataFrame:
    """
    Add stress sub-indices to the macro frame.

    Input columns required:
      usdjpy, us_10yr, jp_10yr, vix, rate_diff_bps,
      jpy_30d_chg, jpy_vol_30d, jgb_velocity
    """
    cfg = get_config()
    thresholds = cfg.macro_engine.thresholds
    df = japan_macro.copy()

    # --- Liquidity stress: VIX based ----------------------------------------
    # 0 at VIX <= 15, 1 at VIX >= crisis threshold (50)
    df["liquidity_stress"] = df["vix"].apply(
        lambda v: _normalize(v, 15.0, float(thresholds.vix_crisis))
    )

    # --- Rate pressure: rate diff narrowing + JGB spike ---------------------
    # When rate_diff_velocity is sharply negative, US-JP gap is closing → stress
    # When jp_10yr breaches stress level, JGB pressure mounts
    rate_diff_compression = (-df["rate_diff_velocity"]).clip(lower=0) / 50.0
    jgb_pressure = df["jp_10yr"].apply(
        lambda v: _normalize(v, 0.5, float(thresholds.jgb_10yr_crisis_pct))
    )
    df["rate_pressure"] = (0.5 * rate_diff_compression.clip(0, 1) + 0.5 * jgb_pressure).clip(0, 1)

    # --- Currency stress: JPY appreciation + realized vol -------------------
    appreciation = (-df["jpy_30d_chg"]).clip(lower=0)
    appr_norm = appreciation.apply(
        lambda v: _normalize(
            v, 0.0, abs(float(thresholds.jpy_appreciation_30d_crisis))
        )
    )
    vol_norm = df["jpy_vol_30d"].apply(lambda v: _normalize(v, 0.04, 0.18))
    df["currency_stress"] = (0.6 * appr_norm + 0.4 * vol_norm).clip(0, 1)

    # --- Risk appetite (inverse — high stress = low appetite) ---------------
    composite_stress = (
        df["liquidity_stress"] * 0.4
        + df["rate_pressure"] * 0.3
        + df["currency_stress"] * 0.3
    )
    df["risk_appetite"] = (1.0 - composite_stress).clip(0, 1)

    return df

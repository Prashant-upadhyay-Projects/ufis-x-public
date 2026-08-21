"""
THE decisive test for the UK port: does it see September 2022?

The LDI / mini-budget crisis is the UK's canonical fiscal-credibility break —
gilt yields spiked, sterling hit ~1.035, leveraged LDI funds were forced to sell
the asset they were hedging with, and the BoE intervened on 28 September. If the
UK profile cannot flag that fortnight, the port is decoration.

This is the UK equivalent of the Nikkei-2008 test that validated the Japan side.
No thresholds are tuned to make it pass; it either sees it or it does not.

    python tools/test_uk_ldi_2022.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.macro_engine.regime_classifier import classify_regime  # noqa: E402
from src.macro_engine.stress_indicators import compute_stress_indicators  # noqa: E402
from src.markets import get_profile  # noqa: E402
from src.markets.frame import build_macro_frame, percentile_thresholds  # noqa: E402

CRISIS_START, CRISIS_END = "2022-09-01", "2022-11-15"
MINI_BUDGET = "2022-09-23"
BOE_INTERVENTION = "2022-09-28"


class _Thresholds(dict):
    """Attribute access, so resolved levels drop into the existing classifier."""
    def __getattr__(self, item):
        try:
            return self[item]
        except KeyError as e:
            raise AttributeError(item) from e


def main() -> int:
    uk = get_profile("uk")
    print("=" * 92)
    print("  UK PORT — THE SEPTEMBER 2022 LDI TEST")
    print("=" * 92)

    # walk_forward: no full-sample duration fit, no back-fill — this is a
    # historical claim, so it must not see its own future.
    # strict: refuse synthetic data rather than fabricate it.
    df = build_macro_frame(uk, "2015-01-01", "2026-07-31",
                           walk_forward=True, strict=True)
    info = df.attrs.get("destale", {})
    print(f"\n  frame: {len(df)} rows {df.index.min().date()} -> {df.index.max().date()}")
    print(f"  long rate de-staling: {info.get('method')}"
          + (f" via {info.get('proxy')} (corr {info.get('corr')}, D={info.get('duration')})"
             if info.get("method") == "proxy_nowcast" else ""))

    # Resolve percentile thresholds on the trailing window, then map onto the
    # names the existing classifier reads.
    resolved = percentile_thresholds(df.loc[:CRISIS_END], uk)
    th = _Thresholds({
        "jgb_10yr_crisis_pct": resolved.get("long_rate_crisis", 4.0),
        "jgb_10yr_spike_pct": resolved.get("long_rate_spike", 3.0),
        "jpy_appreciation_30d": resolved.get("fx_stress_30d", -0.04),
        "jpy_appreciation_30d_crisis": resolved.get("fx_crisis_30d", -0.08),
        "vix_stress": resolved.get("vol_stress", 25.0),
        "vix_unwind": resolved.get("vol_unwind", 35.0),
        "vix_crisis": resolved.get("vol_crisis", 50.0),
    })
    print("\n  resolved UK thresholds (rolling percentiles, not fixed levels):")
    for k, v in th.items():
        print(f"    {k:34} {v:.4f}")

    # Pass the profile so the ladder AND the driver wording are the UK's, and so
    # the credibility ("Truss") test reads sterling in the right direction.
    classified = classify_regime(compute_stress_indicators(df.copy()), thresholds=th,
                                 profile=uk)
    window = classified.loc[CRISIS_START:CRISIS_END]

    print(f"\n  regime distribution across {CRISIS_START} -> {CRISIS_END}:")
    for regime, n in window["regime"].value_counts().items():
        print(f"    {regime:16} {n:3} days")

    severe = {"gilt_stress", "fiscal_crisis"}
    hit_days = int(window["regime"].isin(severe).sum())

    print("\n  key dates:")
    for label, date in [("mini-budget", MINI_BUDGET), ("BoE intervention", BOE_INTERVENTION)]:
        near = classified.loc[:date]
        if near.empty:
            continue
        row = near.iloc[-1]
        print(f"    {label:18} {date}  regime={row['regime']:14} "
              f"gilt={row['long_rate']:.2f}%  GBPUSD={row['fx']:.3f}  "
              f"fx30d={row['fx_30d_chg']:+.1%}")
        print(f"                       drivers: {str(row['regime_drivers'])[:150]}")

    # A control period: 2021 was calm, so the classifier should mostly say so.
    calm = classified.loc["2021-01-01":"2021-12-31"]
    calm_severe = float(calm["regime"].isin(severe).mean()) if len(calm) else float("nan")

    print("\n" + "-" * 92)
    print(f"  crisis window flagged severe on {hit_days}/{len(window)} days "
          f"({hit_days / max(len(window), 1):.0%})")
    print(f"  2021 control flagged severe on {calm_severe:.0%} of days "
          f"(should be low — a detector that always fires detects nothing)")

    detected = hit_days >= 10
    discriminates = calm_severe < 0.50
    print("\n" + "=" * 92)
    if detected and discriminates:
        print("  PASS — the UK profile sees September 2022 and stays quiet in calm 2021.")
    elif detected and not discriminates:
        print("  WEAK — it flags the crisis but also flags calm periods; not discriminating.")
    else:
        print("  FAIL — the UK profile does not detect its own canonical crisis.")
    print("=" * 92)
    return 0 if (detected and discriminates) else 1


if __name__ == "__main__":
    raise SystemExit(main())

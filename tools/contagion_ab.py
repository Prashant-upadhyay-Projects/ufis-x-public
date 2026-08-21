"""
The contagion A/B: does knowing Japan's regime improve UK crisis detection?

    ARM A   UK only              — the Stage 3 classifier
    ARM B   UK + Japan contagion — same, plus a one-step escalation when Japan
                                   is in carry_unwind or worse

Contagion can only ESCALATE, so Arm B is a superset of Arm A's severe days. It
therefore cannot improve recall without also risking precision, and the only
question that matters is the TRADE: does it catch crisis days Arm A missed, or
does it just flag more calm days?

GROUND TRUTH is the UK canon (src/markets/canon.py), restricted to events inside
the frame's history. These windows were written down as the market's reference
crises before this test existed; they are not chosen to make contagion look good.

    python tools/contagion_ab.py

Ships enabled ONLY if Arm B is better. A negative result is recorded and the
flag stays off — see docs/UK_PORT.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.macro_engine.regime_classifier import classify_regime          # noqa: E402
from src.macro_engine.stress_indicators import compute_stress_indicators  # noqa: E402
from src.markets import get_profile                                      # noqa: E402
from src.markets.contagion import CONTAGION_THRESHOLD, pressure_for      # noqa: E402
from src.markets.frame import build_macro_frame, percentile_thresholds   # noqa: E402
from src.markets.profile import CANONICAL_LADDER                         # noqa: E402
from src.utils.config import get_config                                  # noqa: E402

START, END = "2015-01-01", "2026-07-31"

# UK crisis windows that fall inside the frame's history. Dates bracket the
# acute phase of each episode, taken from the canon's own event dates.
CRISIS_WINDOWS: dict[str, tuple[str, str]] = {
    "Brexit referendum 2016": ("2016-06-24", "2016-08-31"),
    "COVID dash-for-cash 2020": ("2020-02-20", "2020-04-30"),
    "LDI / mini-budget 2022": ("2022-09-01", "2022-11-15"),
}

# Periods with no UK-specific crisis, used to price the false-positive cost.
CALM_WINDOWS: dict[str, tuple[str, str]] = {
    "2017 (calm)": ("2017-01-01", "2017-12-31"),
    "2019 (calm)": ("2019-01-01", "2019-12-31"),
    "2021 (calm)": ("2021-01-01", "2021-12-31"),
}

SEVERE = 2   # canonical severity: carry_unwind / fiscal_crisis and above


class _Thresholds(dict):
    def __getattr__(self, item):
        try:
            return self[item]
        except KeyError as e:
            raise AttributeError(item) from e


def _uk_thresholds(df, uk) -> _Thresholds:
    r = percentile_thresholds(df, uk)
    return _Thresholds({
        "jgb_10yr_crisis_pct": r.get("long_rate_crisis", 4.0),
        "jgb_10yr_spike_pct": r.get("long_rate_spike", 3.0),
        "jpy_appreciation_30d": r.get("fx_stress_30d", -0.04),
        "jpy_appreciation_30d_crisis": r.get("fx_crisis_30d", -0.08),
        "vix_stress": r.get("vol_stress", 25.0),
        "vix_unwind": r.get("vol_unwind", 35.0),
        "vix_crisis": r.get("vol_crisis", 50.0),
    })


def _severity(series: pd.Series) -> pd.Series:
    idx = {name: i for i, name in enumerate(CANONICAL_LADDER)}
    return series.map(lambda r: idx.get(str(r), 0)).astype(int)


def _mask(index: pd.DatetimeIndex, windows: dict) -> pd.Series:
    m = pd.Series(False, index=index)
    for lo, hi in windows.values():
        m |= (index >= lo) & (index <= hi)
    return m


def main() -> int:
    uk, jp = get_profile("uk"), get_profile("japan")
    print("=" * 92)
    print("  CONTAGION A/B — does Japan's regime improve UK crisis detection?")
    print("=" * 92)

    # --- Arm A: UK only ----------------------------------------------------
    uk_df = build_macro_frame(uk, START, END)
    uk_cls = classify_regime(compute_stress_indicators(uk_df.copy()),
                             thresholds=_uk_thresholds(uk_df, uk),
                             regime_ladder=CANONICAL_LADDER, profile=uk)
    arm_a = _severity(uk_cls["regime"])

    # --- The contagion source: Japan's own regime path ---------------------
    jp_df = build_macro_frame(jp, START, END)
    jp_info = jp_df.attrs.get("destale", {})
    jp_cls = classify_regime(compute_stress_indicators(jp_df.copy()),
                             thresholds=get_config().macro_engine.thresholds,
                             regime_ladder=CANONICAL_LADDER, profile=jp)
    jp_pressure = jp_cls["regime"].map(lambda r: pressure_for(str(r))).astype(float)

    # Align Japan onto the UK calendar. Forward-fill only — a UK day may only
    # ever see a Japan reading that already existed. `reindex(method="ffill")`
    # cannot pull a future value backwards, so there is no lookahead here.
    jp_on_uk = jp_pressure.reindex(arm_a.index, method="ffill").fillna(0.0)

    print(f"\n  UK frame   : {len(uk_df)} rows  {uk_df.index.min().date()} -> {uk_df.index.max().date()}")
    print(f"  Japan frame: {len(jp_df)} rows  de-staling={jp_info.get('method')}"
          + (f" via {jp_info.get('proxy')} (corr {jp_info.get('corr')})"
             if jp_info.get("method") == "proxy_nowcast" else ""))
    print(f"  Japan regime mix: "
          + ", ".join(f"{k} {v}" for k, v in jp_cls['regime'].value_counts().items()))
    fires = int((jp_on_uk >= CONTAGION_THRESHOLD).sum())
    print(f"  contagion pressure >= {CONTAGION_THRESHOLD} on {fires}/{len(jp_on_uk)} UK days "
          f"({fires / max(len(jp_on_uk), 1):.0%})")

    # --- Arm B: UK + contagion, one step above the NUMERICAL regime --------
    escalate = (jp_on_uk >= CONTAGION_THRESHOLD)
    ceiling = CANONICAL_LADDER.index("carry_unwind")
    arm_b = arm_a.copy()
    arm_b[escalate] = arm_a[escalate].add(1).clip(upper=ceiling)
    arm_b = arm_b.combine(arm_a, max)   # never de-escalate

    crisis = _mask(arm_a.index, CRISIS_WINDOWS)
    calm = _mask(arm_a.index, CALM_WINDOWS)

    print("\n" + "-" * 92)
    print(f"  {'window':30} {'days':>6} {'A severe':>10} {'B severe':>10} {'delta':>8}")
    print("-" * 92)
    for label, (lo, hi) in {**CRISIS_WINDOWS, **CALM_WINDOWS}.items():
        w = (arm_a.index >= lo) & (arm_a.index <= hi)
        n = int(w.sum())
        a = int((arm_a[w] >= SEVERE).sum())
        b = int((arm_b[w] >= SEVERE).sum())
        tag = "CRISIS" if label in CRISIS_WINDOWS else "calm  "
        print(f"  {tag} {label:23} {n:>6} {a:>10} {b:>10} {b - a:>+8}")

    a_hit = int((arm_a[crisis] >= SEVERE).sum())
    b_hit = int((arm_b[crisis] >= SEVERE).sum())
    a_fp = int((arm_a[calm] >= SEVERE).sum())
    b_fp = int((arm_b[calm] >= SEVERE).sum())
    n_crisis, n_calm = int(crisis.sum()), int(calm.sum())

    print("\n" + "=" * 92)
    print(f"  {'':22} {'ARM A (UK only)':>18} {'ARM B (+contagion)':>20}")
    print(f"  {'crisis recall':22} {a_hit}/{n_crisis} = {a_hit/max(n_crisis,1):>7.1%} "
          f"{b_hit}/{n_crisis} = {b_hit/max(n_crisis,1):>9.1%}")
    print(f"  {'calm false-positive':22} {a_fp}/{n_calm} = {a_fp/max(n_calm,1):>7.1%} "
          f"{b_fp}/{n_calm} = {b_fp/max(n_calm,1):>9.1%}")

    gained, cost = b_hit - a_hit, b_fp - a_fp
    print(f"\n  crisis days gained : {gained:+d}")
    print(f"  calm days cost     : {cost:+d}")
    if gained > 0:
        print(f"  exchange rate      : {cost / gained:.2f} false positives per crisis day gained")

    # --- Post-hoc sensitivity, reported as a diagnostic ONLY ---------------
    # The verdict is decided at CONTAGION_THRESHOLD, which was fixed before any
    # of this was measured (it is narrative_nudge's threshold). This sweep
    # exists to tell the next reader whether a negative result means "mis-tuned"
    # or "no information", and must never be used to pick a passing threshold.
    print("\n  post-hoc sensitivity (diagnostic — does NOT decide the verdict):")
    print(f"    {'threshold':>10} {'fires':>7} {'gained':>8} {'cost':>7} {'per-gain':>9}")
    for th in (0.30, CONTAGION_THRESHOLD, 0.80, 1.00):
        m = jp_on_uk >= th
        b = arm_a.copy()
        b[m] = arm_a[m].add(1).clip(upper=ceiling)
        b = b.combine(arm_a, max)
        g = int((b[crisis] >= SEVERE).sum()) - a_hit
        c = int((b[calm] >= SEVERE).sum()) - a_fp
        print(f"    {th:>10.2f} {int(m.sum()):>7} {g:>+8} {c:>+7} "
              f"{(f'{c / g:.2f}' if g else 'n/a'):>9}")

    # The decision rule, stated before the numbers were known: contagion must
    # add real crisis detection and must not cost more calm days than it gains.
    verdict = gained > 0 and cost <= gained
    print("\n" + "=" * 92)
    if verdict:
        print("  ENABLE — contagion improves UK crisis detection at acceptable cost.")
        print("  Set market.contagion_enabled: true in configs/config.yaml")
    elif gained == 0 and cost == 0:
        print("  NO EFFECT — contagion never changed a UK regime label. Leave it OFF.")
    else:
        print("  DO NOT ENABLE — contagion does not pay for itself. Leave it OFF.")
        print(f"  It gained {gained} crisis day(s) for {cost} additional false positive(s).")
    print("=" * 92)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""
Validate the sizing stack against claims it can actually be held to.

The testable claim here is NOT "this makes money" — the replication established
there is no reproducible edge, and a sizing layer cannot manufacture one. The
claims are about RISK, and each is falsifiable:

  C1  Volatility targeting delivers roughly the target volatility.
  C2  Regime scaling reduces gross exposure monotonically with stress.
  C3  The concentration haircut cuts gross when a book is secretly one bet,
      and leaves a genuinely diversified book alone.
  C4  Sizing never exceeds its own constraints.

    python tools/validate_sizing.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.portfolio.sizing import (  # noqa: E402
    MAX_GROSS_LEVERAGE, MAX_POSITION_WEIGHT, REGIME_GROSS_SCALAR,
    concentration_scalar, effective_bets, size_positions,
)

PASS, FAIL = "PASS", "FAIL"
results: list[tuple[str, str, str]] = []


def check(name: str, ok: bool, detail: str) -> None:
    results.append((name, PASS if ok else FAIL, detail))
    print(f"  [{PASS if ok else FAIL}] {name}: {detail}")


def synthetic_prices(n_assets: int, corr: float, vol: float = 0.20,
                     n_days: int = 400, seed: int = 42) -> pd.DataFrame:
    """Assets with a known pairwise correlation — so the expected answer is known."""
    rng = np.random.default_rng(seed)
    common = rng.standard_normal(n_days)
    out = {}
    for i in range(n_assets):
        idio = rng.standard_normal(n_days)
        r = (np.sqrt(corr) * common + np.sqrt(1 - corr) * idio) * (vol / np.sqrt(252))
        out[f"A{i}"] = 100 * np.exp(np.cumsum(r))
    idx = pd.bdate_range(end=pd.Timestamp.today(), periods=n_days)
    return pd.DataFrame(out, index=idx)


def signals_for(px: pd.DataFrame, direction: str = "LONG") -> list[dict]:
    return [{"ticker": t, "direction": direction, "conviction": 0.7} for t in px.columns]


# ---------------------------------------------------------------------------
print("\n=== C1: volatility targeting hits its target ===")
for target in (0.05, 0.10, 0.20):
    px = synthetic_prices(5, corr=0.3)
    # Isolate the vol mechanism from the other two levers.
    book = size_positions(signals_for(px), capital=1_000_000, regime="carry_on",
                          prices=px, target_vol=target)
    realised = book.expected_vol / (book.regime_scalar * book.concentration_scalar)
    err = abs(realised - target) / target
    check(f"target {target:.0%}", err < 0.20,
          f"pre-scalar vol {realised:.2%} vs target {target:.0%} (err {err:.1%})")

print("\n=== C2: regime scaling is monotone in stress ===")
px = synthetic_prices(5, corr=0.3)
grosses = {}
for regime in ("carry_on", "carry_stress", "carry_unwind", "fiscal_crisis"):
    b = size_positions(signals_for(px), 1_000_000, regime, prices=px)
    grosses[regime] = b.gross_weight
order = list(REGIME_GROSS_SCALAR)
mono = all(grosses[a] >= grosses[b] - 1e-9 for a, b in zip(order, order[1:]))
check("monotone de-risking", mono,
      " > ".join(f"{r}={grosses[r]:.3f}" for r in order))

print("\n=== C3: concentration haircut responds to real diversification ===")
diverse = synthetic_prices(5, corr=0.02, seed=7)
onebet = synthetic_prices(5, corr=0.97, seed=7)
bd = size_positions(signals_for(diverse), 1_000_000, "carry_on", prices=diverse)
bo = size_positions(signals_for(onebet), 1_000_000, "carry_on", prices=onebet)
check("diversified book barely haircut", bd.concentration_scalar > 0.85,
      f"{bd.effective_bets:.1f} effective bets of 5 -> scalar {bd.concentration_scalar:.2f}")
check("secretly-one-bet book cut hard", bo.concentration_scalar < 0.60,
      f"{bo.effective_bets:.1f} effective bets of 5 -> scalar {bo.concentration_scalar:.2f}")
check("haircut ordering correct", bd.concentration_scalar > bo.concentration_scalar,
      f"diversified {bd.concentration_scalar:.2f} > concentrated {bo.concentration_scalar:.2f}")

# The formula itself, independent of price data.
check("scalar formula: 5 independent bets", abs(concentration_scalar(5, 5.0) - 1.0) < 1e-9,
      f"sqrt(5/5) = {concentration_scalar(5, 5.0):.2f}")
check("scalar formula: 5 names, 1 real bet", abs(concentration_scalar(5, 1.0) - 0.447) < 0.01,
      f"sqrt(1/5) = {concentration_scalar(5, 1.0):.3f}")
check("effective_bets on identity matrix", abs(effective_bets(np.eye(4)) - 4.0) < 1e-6,
      f"{effective_bets(np.eye(4)):.2f} of 4 independent")
check("effective_bets on all-ones matrix", abs(effective_bets(np.ones((4, 4))) - 1.0) < 1e-6,
      f"{effective_bets(np.ones((4, 4))):.2f} — one bet, as expected")

print("\n=== C4: constraints are never breached ===")
px = synthetic_prices(3, corr=0.05, vol=0.04)     # low vol invites over-levering
b = size_positions(signals_for(px), 1_000_000, "carry_on", prices=px, target_vol=0.30)
maxw = max((abs(p.weight) for p in b.positions), default=0.0)
check("max position weight", maxw <= MAX_POSITION_WEIGHT + 1e-9,
      f"largest {maxw:.3f} <= cap {MAX_POSITION_WEIGHT}")
check("max gross leverage", b.gross_weight <= MAX_GROSS_LEVERAGE + 1e-9,
      f"gross {b.gross_weight:.3f} <= cap {MAX_GROSS_LEVERAGE}")

print("\n=== C5: degenerate inputs fail safe ===")
empty = size_positions([], 1_000_000, "carry_on")
check("no signals -> flat book", empty.gross_weight == 0 and not empty.positions,
      f"gross {empty.gross_weight}, {len(empty.positions)} positions")
nocap = size_positions(signals_for(px), 0.0, "carry_on", prices=px)
check("zero capital -> flat book", not nocap.positions, "no positions sized")

# ---------------------------------------------------------------------------
n_fail = sum(1 for _, s, _ in results if s == FAIL)
print("\n" + "=" * 70)
print(f"  {len(results) - n_fail}/{len(results)} checks passed")
if n_fail:
    print("  FAILURES:")
    for name, status, detail in results:
        if status == FAIL:
            print(f"    - {name}: {detail}")
print("=" * 70)
raise SystemExit(1 if n_fail else 0)

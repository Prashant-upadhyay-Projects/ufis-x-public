"""
Returns backtest (P-profit) — the commercial-profitability test.
=================================================================

Every other "backtest" in UFIS measures *predictive lift* (ROC/PR-AUC on credit
PD). None of them answers the question a desk actually asks: **if you had traded
the system's signal, would you have made money?** This module does exactly that.

THE SIGNAL
----------
The Two-Brain briefing instructs a defensive posture in the stress regimes — in
`carry_unwind` / `fiscal_crisis` it goes SHORT carry-funded risk (EEM) and favours
havens; in `carry_on` / `carry_stress` the risk pillars are dormant (i.e. long
risk). We test that exact instruction as a regime overlay on a tradeable risk
asset, against a naive buy-and-hold benchmark:

  buy_hold   always long the asset                 (the benchmark)
  de_risk    long in calm, FLAT (cash) in stress    (risk-off overlay)
  flip       long in calm, SHORT in stress          (the literal briefing signal)

METHODOLOGY (anti-lookahead, costed)
------------------------------------
- The historical regime path is produced by the real MacroEngine over its daily
  frame. Every regime feature is backward-looking (30d FX change, 21d velocity);
  no future information enters a day's classification.
- Execution lag: the position on day t uses the regime known at the *close of
  t-1* (`.shift(1)`). We never trade on information we could not have had.
- Transaction costs: `cost_bps` per unit of position change (turnover), charged
  on every rebalance.
- A warm-up burn-in is dropped so the strategy is not graded on the frame's
  forward-filled start.

HONEST CAVEATS
--------------
- The window is ~2 years (the MacroEngine frame), not a full cycle; results are
  indicative, not conclusive. It does, however, span the Aug-2024 yen-carry
  unwind — the canonical event this system exists to catch.
- The regime path depends on the macro inputs: real with a FRED key and live
  yfinance prices, synthetic otherwise. Run with a key and network for a real read.
- The regime->position map is a deliberate, simple rendering of the briefing's
  instruction, not an optimised strategy. This tests the *signal's* value, not a
  product. Costs, slippage, borrow for shorts, and capacity are first-order and
  only partially modelled (a flat per-turnover cost).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.ingestion.market_data import fetch_market_data
from src.macro_engine.engine import MacroEngine
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)

RISK_OFF_REGIMES = {"carry_unwind", "fiscal_crisis"}
TRADING_DAYS = 252


@dataclass
class StratResult:
    name: str
    total_return: float
    ann_return: float
    ann_vol: float
    sharpe: float
    max_drawdown: float
    hit_rate: float
    n_trades: int


def _metrics(name: str, rets: pd.Series, positions: pd.Series, rf: float) -> StratResult:
    rets = rets.dropna()
    if len(rets) < 5 or rets.std() == 0:
        return StratResult(name, float("nan"), float("nan"), float("nan"),
                           float("nan"), float("nan"), float("nan"), 0)
    curve = (1.0 + rets).cumprod()
    ann_return = float(curve.iloc[-1] ** (TRADING_DAYS / len(rets)) - 1.0)
    ann_vol = float(rets.std() * np.sqrt(TRADING_DAYS))
    sharpe = float((ann_return - rf) / ann_vol) if ann_vol > 0 else float("nan")
    max_dd = float((curve / curve.cummax() - 1.0).min())
    hit = float((rets > 0).mean())
    n_trades = int((positions.diff().abs() > 1e-9).sum())
    return StratResult(name, float(curve.iloc[-1] - 1.0), ann_return, ann_vol,
                       sharpe, max_dd, hit, n_trades)


def run_for_asset(asset: str, cost_bps: float = 5.0, rf: float = 0.04,
                  burn_in: int = 30, start: str | None = None,
                  end: str | None = None, short_borrow_bps: float = 50.0
                  ) -> tuple[list[StratResult], dict]:
    """Backtest the three regime strategies on one tradeable asset."""
    frame, _ = MacroEngine().run(start=start, end=end, persist=False)
    regime = frame["regime"].copy()
    regime.index = pd.to_datetime(frame.index)

    px = fetch_market_data([asset], start=start, end=end)[asset]["Close"].dropna()
    px.index = pd.to_datetime(px.index)

    df = pd.DataFrame({"px": px.astype(float)})
    df["regime"] = regime.reindex(df.index, method="ffill")
    df = df.dropna(subset=["regime"]).iloc[burn_in:]
    df["ret"] = df["px"].pct_change()

    risk_off = df["regime"].isin(RISK_OFF_REGIMES)
    # Positions, lagged one day for executable, no-lookahead trading.
    pos = {
        "buy_hold": pd.Series(1.0, index=df.index),
        "de_risk": pd.Series(np.where(risk_off, 0.0, 1.0), index=df.index).shift(1).fillna(0.0),
        "flip": pd.Series(np.where(risk_off, -1.0, 1.0), index=df.index).shift(1).fillna(0.0),
    }

    results = []
    for name, p in pos.items():
        turn_cost = p.diff().abs().fillna(p.abs()) * (cost_bps / 1e4)
        borrow = np.maximum(-p, 0.0) * (short_borrow_bps / 1e4 / TRADING_DAYS)
        net = p * df["ret"] - turn_cost - borrow
        results.append(_metrics(name, net, p, rf))

    meta = {
        "asset": asset,
        "window": f"{df.index.min().date()} -> {df.index.max().date()}",
        "n_days": len(df),
        "pct_risk_off": round(float(risk_off.iloc[burn_in:].mean()) * 100, 1)
        if len(risk_off) > burn_in else round(float(risk_off.mean()) * 100, 1),
        "regime_counts": df["regime"].value_counts().to_dict(),
    }
    return results, meta


def _print(results: list[StratResult], meta: dict) -> None:
    print("\n" + "=" * 78)
    print(f"  RETURNS BACKTEST — {meta['asset']}   ({meta['window']}, "
          f"{meta['n_days']} days, {meta['pct_risk_off']}% risk-off)")
    print("=" * 78)
    print(f"  {'strategy':<10}{'totRet':>9}{'annRet':>9}{'annVol':>9}"
          f"{'Sharpe':>9}{'maxDD':>9}{'hit%':>7}{'trades':>8}")
    for r in results:
        print(f"  {r.name:<10}{r.total_return:>8.1%}{r.ann_return:>8.1%}"
              f"{r.ann_vol:>8.1%}{r.sharpe:>9.2f}{r.max_drawdown:>8.1%}"
              f"{r.hit_rate:>7.1%}{r.n_trades:>8d}")


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(prog="ufis-returns-backtest")
    ap.add_argument("--assets", nargs="+", default=["EEM", "^N225", "SPY"],
                    help="tradeable risk assets (yfinance tickers)")
    ap.add_argument("--cost-bps", type=float, default=5.0)
    ap.add_argument("--short-borrow-bps", type=float, default=50.0,
                    help="annual borrow cost charged on short exposure")
    ap.add_argument("--start", default="2023-06-01",
                    help="window start (earlier = includes the Aug-2024 unwind with warm-up)")
    ap.add_argument("--end", default=None)
    args = ap.parse_args()

    print("\n###### UFIS RETURNS BACKTEST — regime overlay vs buy-and-hold ######")
    print("  Signal: de-risk / short in carry_unwind & fiscal_crisis; long otherwise.")
    print("  Anti-lookahead: position(t) uses regime(t-1). Costed per turnover.")
    for asset in args.assets:
        try:
            results, meta = run_for_asset(asset, cost_bps=args.cost_bps,
                                          start=args.start, end=args.end,
                                          short_borrow_bps=args.short_borrow_bps)
            _print(results, meta)
        except Exception as e:  # noqa: BLE001
            print(f"\n  {asset}: FAILED ({type(e).__name__}: {e})")
    print("\n" + "=" * 78)
    print("  READ: if de_risk/flip beat buy_hold on Sharpe & maxDD, the regime")
    print("        signal added risk-adjusted value over the window. Indicative only.")
    print("=" * 78)


if __name__ == "__main__":
    main()

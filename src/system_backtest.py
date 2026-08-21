"""
Full-system backtest — the whole stack, on real data, walk-forward.

Earlier backtests measured the raw regime signal as a naive equal-weight
overlay. This measures the SYSTEM as it now exists: regime classification ->
pillar activation -> risk-based sizing (vol target x regime scalar x
concentration haircut) -> costed execution, plus the portfolio overlay applied
to a representative book.

    python -m src.system_backtest --start 2007-01-01 --end 2026-07-31

ARMS
  buy_hold        own the risk asset, always                 (benchmark)
  ew_derisk       equal-weight, flat in stress regimes       (the old baseline)
  sized           vol-targeted + regime-scaled               (sizing only)
  sized_conc      + concentration haircut                    (the full system)
  book_unhedged   a representative multi-asset book          (client baseline)
  book_hedged     that book + the carry overlay              (the product)

DISCIPLINE
  * Positions lag signals by one day; nothing trades on same-day information.
  * Sizing at date t uses only trailing data up to t.
  * Costs charged per unit of turnover; shorts pay borrow.
  * The regime path comes from the real MacroEngine classifier.

STATED LIMITATIONS (read before quoting any number)
  1. NO NARRATIVE. Historical RSS/filings do not exist here, so pillar
     activation is driven by regime alone. The live system also uses narrative
     friction, so this understates (or at least alters) the live behaviour.
  2. THRESHOLD STALENESS. The scheduled monitor found the JGB thresholds firing
     on ~100% of recent days and the VIX thresholds on ~0%, so in the recent
     period the regime label leans on FX and rate-differential alone. Regime
     labels in the last stretch are less informative than earlier ones.
  3. Survivorship: today's tickers, back-tested historically.
  4. Costs are modelled, not incurred; no market impact or capacity limits.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from src.markets import get_profile
from src.markets.profile import CANONICAL_LADDER
from src.portfolio.sizing import (
    MAX_GROSS_LEVERAGE, MAX_POSITION_WEIGHT, MAX_VOL_SCALAR, REGIME_GROSS_SCALAR,
    concentration_scalar, effective_bets,
)
from src.utils.logging_setup import bootstrap_logging, get_logger

logger = get_logger(__name__)

TRADING_DAYS = 252

# Regimes are handled in CANONICAL form throughout this module (severity 0-3),
# whichever market is being tested — the sizing scalars and these sets are keyed
# that way. Display names appear only in the report.
STRESS_REGIMES = set(CANONICAL_LADDER[2:])          # carry_unwind, fiscal_crisis


def pillar_trades(profile) -> dict[int, list[tuple[str, int]]]:
    """Priceable expression of each pillar's view, from the profile.

    Pillars whose themes have no clean single ticker (Japan's robotics and
    eldercare) carry an empty trade list and are excluded rather than proxied
    badly — the same choice the live sizer makes.
    """
    return {p.id: list(p.trades) for p in profile.pillars if p.trades}


@dataclass
class ArmResult:
    name: str
    total_return: float = float("nan")
    ann_return: float = float("nan")
    ann_vol: float = float("nan")
    sharpe: float = float("nan")
    max_drawdown: float = float("nan")
    stress_drawdown: float = float("nan")
    hit_rate: float = float("nan")
    avg_gross: float = float("nan")
    turnover: float = float("nan")
    n_days: int = 0
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
def regime_path(profile, start: str, end: str) -> pd.Series:
    """Daily CANONICAL regime labels from the real classifier.

    Japan keeps its own `MacroEngine` path, so the validated 19.5-year result is
    reproduced exactly. Other markets go through the generic frame with
    WALK-FORWARD thresholds: a percentile threshold resolved on the whole frame
    would judge every historical day against its own future.
    """
    if profile.id == "japan":
        from src.macro_engine.engine import MacroEngine
        # walk_forward: the de-staling duration is fitted only on prints
        # preceding each anchor — this is a historical claim.
        frame, _ = MacroEngine().run(start=start, end=end, persist=False,
                                     walk_forward=True)
    else:
        from src.markets.frame import build_macro_frame, classify_walk_forward
        # walk_forward: no full-sample duration fit, no back-fill.
        # strict: refuse synthetic data — a backtest is a claimed measurement.
        frame = build_macro_frame(profile, start, end, walk_forward=True, strict=True)
        frame = classify_walk_forward(frame, profile)
    s = pd.Series(frame["regime"].to_numpy(), index=pd.to_datetime(frame.index))
    return s[~s.index.duplicated(keep="last")].sort_index()


def load_prices(tickers: list[str], start: str, end: str) -> pd.DataFrame:
    from src.ingestion.market_data import fetch_market_data
    data = fetch_market_data(sorted(set(tickers)), start=start, end=end)
    cols = {t: df["Close"] for t, df in data.items()
            if df is not None and "Close" in df.columns and not df["Close"].dropna().empty}
    px = pd.DataFrame(cols).sort_index()
    px.index = pd.to_datetime(px.index)
    return px.ffill()


def active_pillars(profile, regime: str, threshold: float = 0.45) -> list[int]:
    """Pillars whose activation clears the live threshold at this regime.

    Uses the same activation table as the live engine, resolved by ladder
    POSITION so a canonical label matches a profile-named activation key.
    Narrative boosts are absent — historical narrative does not exist
    (limitation 1).
    """
    return [p.id for p in profile.pillars
            if profile.conviction(p, regime) >= threshold]


# ---------------------------------------------------------------------------
def _metrics(name: str, net: pd.Series, weights: pd.DataFrame,
             regimes: pd.Series, notes: list[str] | None = None) -> ArmResult:
    net = net.dropna()
    res = ArmResult(name=name, n_days=len(net), notes=notes or [])
    if len(net) < 30 or net.std() == 0:
        return res
    curve = (1 + net).cumprod()
    res.total_return = float(curve.iloc[-1] - 1)
    res.ann_return = float(curve.iloc[-1] ** (TRADING_DAYS / len(net)) - 1)
    res.ann_vol = float(net.std() * np.sqrt(TRADING_DAYS))
    res.sharpe = float(res.ann_return / res.ann_vol) if res.ann_vol > 0 else float("nan")
    res.max_drawdown = float((curve / curve.cummax() - 1).min())
    res.hit_rate = float((net > 0).mean())

    stress_days = regimes.reindex(net.index).ffill().isin(STRESS_REGIMES)
    if stress_days.any():
        sc = (1 + net[stress_days]).cumprod()
        res.stress_drawdown = float((sc / sc.cummax() - 1).min())
    if weights is not None and not weights.empty:
        w = weights.reindex(net.index).ffill().fillna(0.0)
        res.avg_gross = float(w.abs().sum(axis=1).mean())
        res.turnover = float(w.diff().abs().sum(axis=1).mean())
    return res


def _run_weights(weights: pd.DataFrame, px: pd.DataFrame, cost_bps: float,
                 borrow_bps: float, lag: int = 1) -> pd.Series:
    w = weights.reindex(px.index).ffill().fillna(0.0).shift(lag).fillna(0.0)
    rets = px.pct_change().reindex(columns=w.columns).fillna(0.0)
    gross = (w * rets).sum(axis=1)
    turn = w.diff().abs().sum(axis=1).fillna(w.abs().sum(axis=1))
    borrow = np.maximum(-w, 0).sum(axis=1) * (borrow_bps / 1e4 / TRADING_DAYS)
    return gross - turn * (cost_bps / 1e4) - borrow


# ---------------------------------------------------------------------------
def build_weights(profile, px: pd.DataFrame, regimes: pd.Series, rebal_days: int,
                  target_vol: float, use_concentration: bool,
                  use_vol_target: bool) -> tuple[pd.DataFrame, list[float]]:
    """Walk-forward sized weights. Everything at date t uses data < t."""
    trades_by_pillar = pillar_trades(profile)
    rets = px.pct_change()
    dates = px.index[(px.index >= regimes.index.min())][::rebal_days]
    rows, eff_track = {}, []

    for t in dates:
        regime = regimes.reindex([t], method="ffill").iloc[0]
        if not isinstance(regime, str):
            continue
        trades: dict[str, int] = {}
        for pid in active_pillars(profile, regime):
            for ticker, side in trades_by_pillar.get(pid, []):
                trades[ticker] = side
        trades = {k: v for k, v in trades.items() if k in px.columns}
        if not trades:
            rows[t] = pd.Series(0.0, index=px.columns)
            continue

        hist = rets.loc[:t].iloc[:-1].tail(120)          # strictly trailing
        names = [k for k in trades if hist[k].dropna().shape[0] >= 40]
        if not names:
            rows[t] = pd.Series(0.0, index=px.columns)
            continue

        vols = {n: max(float(hist[n].std() * np.sqrt(TRADING_DAYS)), 0.02) for n in names}
        inv = {n: 1.0 / vols[n] for n in names}
        tot = sum(inv.values())
        base = {n: inv[n] / tot for n in names}
        signed = {n: base[n] * trades[n] for n in names}

        sub = hist[names].dropna()
        w_vec = np.array([signed[n] for n in names])
        if len(sub) >= 40 and len(names) > 1:
            cov = sub.cov().to_numpy() * TRADING_DAYS
            port_vol = float(np.sqrt(max(w_vec @ cov @ w_vec, 1e-12)))
            corr = sub.corr().to_numpy()
        else:
            port_vol = float(np.mean(list(vols.values())))
            corr = np.eye(len(names))

        vol_scalar = (float(np.clip(target_vol / max(port_vol, 1e-6), 0, MAX_VOL_SCALAR))
                      if use_vol_target else 1.0)
        reg_scalar = REGIME_GROSS_SCALAR.get(regime, 0.8)
        eff = effective_bets(corr) if len(names) > 1 else 1.0
        conc = concentration_scalar(len(names), eff) if use_concentration else 1.0
        eff_track.append(eff)

        w = {n: signed[n] * vol_scalar * reg_scalar * conc for n in names}
        for n in w:
            w[n] = float(np.clip(w[n], -MAX_POSITION_WEIGHT, MAX_POSITION_WEIGHT))
        g = sum(abs(v) for v in w.values())
        if g > MAX_GROSS_LEVERAGE:
            w = {n: v * MAX_GROSS_LEVERAGE / g for n, v in w.items()}
        rows[t] = pd.Series(w, index=px.columns).fillna(0.0)

    return (pd.DataFrame(rows).T if rows else pd.DataFrame(columns=px.columns)), eff_track


def build_book_weights(profile, px: pd.DataFrame, regimes: pd.Series,
                       rebal_days: int, hedged: bool) -> pd.DataFrame:
    """The representative book, optionally with the home-risk overlay applied."""
    hedge_factor = dict(profile.hedge_factor)
    book = {t: n for t, n in profile.default_book.items() if t in px.columns}
    gross = sum(abs(v) for v in book.values())
    base = {t: n / gross for t, n in book.items()}
    rets = px.pct_change()
    dates = px.index[(px.index >= regimes.index.min())][::rebal_days]
    rows = {}

    for t in dates:
        w = dict(base)
        if hedged:
            regime = regimes.reindex([t], method="ffill").iloc[0]
            frac = profile.hedge_fraction_for(regime) if isinstance(regime, str) else 0.0
            if frac > 0:
                hist = rets.loc[:t].iloc[:-1].tail(180)
                legs = [wt * hist[k] for k, wt in hedge_factor.items() if k in hist.columns]
                if legs:
                    factor = pd.concat(legs, axis=1).sum(axis=1)
                    bk = sum(base.get(c, 0) * hist[c] for c in base if c in hist.columns)
                    df = pd.concat([bk.rename("y"), factor.rename("x")], axis=1).dropna()
                    if len(df) >= 40:
                        xc = df["x"] - df["x"].mean()
                        denom = float(xc @ xc)
                        beta = float((xc @ (df["y"] - df["y"].mean())) / denom) if denom > 0 else 0.0
                        beta = float(np.clip(beta, -3, 3))
                        for k, wt in hedge_factor.items():
                            if k in px.columns:
                                w[k] = w.get(k, 0.0) - beta * frac * wt
        rows[t] = pd.Series(w, index=px.columns).fillna(0.0)
    return pd.DataFrame(rows).T if rows else pd.DataFrame(columns=px.columns)


# ---------------------------------------------------------------------------
def run(start: str, end: str, target_vol: float = 0.10, rebal_days: int = 5,
        cost_bps: float = 5.0, borrow_bps: float = 50.0,
        market: str = "japan") -> dict:
    profile = get_profile(market)
    risk_asset = profile.risk_asset
    tickers = sorted({t for trades in pillar_trades(profile).values() for t, _ in trades}
                     | set(profile.default_book) | {risk_asset}
                     | set(profile.hedge_factor))
    px = load_prices(tickers, start, end)
    regimes = regime_path(profile, start, end)
    px = px.loc[px.index >= regimes.index.min()]
    if px.empty or regimes.empty:
        raise RuntimeError("no overlapping price/regime data for that window")

    arms: list[ArmResult] = []

    bh = pd.DataFrame({risk_asset: 1.0}, index=px.index).reindex(columns=px.columns).fillna(0.0)
    arms.append(_metrics("buy_hold", _run_weights(bh, px, cost_bps, borrow_bps), bh, regimes))

    stress = regimes.reindex(px.index).ffill().isin(STRESS_REGIMES)
    ew = pd.DataFrame({risk_asset: np.where(stress, 0.0, 1.0)}, index=px.index)
    ew = ew.reindex(columns=px.columns).fillna(0.0)
    arms.append(_metrics("ew_derisk", _run_weights(ew, px, cost_bps, borrow_bps), ew, regimes))

    w_sized, _ = build_weights(profile, px, regimes, rebal_days, target_vol,
                               use_concentration=False, use_vol_target=True)
    arms.append(_metrics("sized", _run_weights(w_sized, px, cost_bps, borrow_bps),
                         w_sized, regimes))

    w_conc, eff = build_weights(profile, px, regimes, rebal_days, target_vol,
                                use_concentration=True, use_vol_target=True)
    arms.append(_metrics("sized_conc", _run_weights(w_conc, px, cost_bps, borrow_bps),
                         w_conc, regimes,
                         notes=[f"mean effective bets {np.mean(eff):.2f}" if eff else ""]))

    bu = build_book_weights(profile, px, regimes, rebal_days, hedged=False)
    arms.append(_metrics("book_unhedged", _run_weights(bu, px, cost_bps, borrow_bps),
                         bu, regimes))
    bh2 = build_book_weights(profile, px, regimes, rebal_days, hedged=True)
    arms.append(_metrics("book_hedged", _run_weights(bh2, px, cost_bps, borrow_bps),
                         bh2, regimes))

    counts = regimes.reindex(px.index).ffill().value_counts().to_dict()
    return {"market": profile.id,
            "risk_asset": risk_asset,
            "book": profile.default_book,
            "window": f"{px.index.min().date()} -> {px.index.max().date()}",
            "n_days": len(px), "target_vol": target_vol,
            "regime_days": {profile.to_display(k): int(v) for k, v in counts.items()},
            "mean_effective_bets": round(float(np.mean(eff)), 2) if eff else None,
            "arms": [asdict(a) for a in arms]}


# ---------------------------------------------------------------------------
def _report(res: dict) -> None:
    arms = {a["name"]: a for a in res["arms"]}

    def g(n, k):
        v = arms.get(n, {}).get(k, float("nan"))
        return v if isinstance(v, (int, float)) else float("nan")

    print("\n" + "=" * 92)
    print(f"  UFIS FULL-SYSTEM BACKTEST — {str(res.get('market', 'japan')).upper()}   "
          f"{res['window']}   ({res['n_days']} days)")
    print("=" * 92)
    print(f"  benchmark {res.get('risk_asset')}   book: "
          + ", ".join(f"{k} {v / 1e6:.1f}m" for k, v in (res.get("book") or {}).items()))
    print("  regime days: " + "  ".join(f"{k}={v}" for k, v in sorted(res["regime_days"].items())))

    print(f"\n  {'arm':<16}{'annRet':>9}{'annVol':>9}{'Sharpe':>9}{'maxDD':>9}"
          f"{'stressDD':>10}{'avgGross':>10}{'turnover':>10}")
    for a in res["arms"]:
        print(f"  {a['name']:<16}{a['ann_return']:>8.1%}{a['ann_vol']:>9.1%}"
              f"{a['sharpe']:>9.2f}{a['max_drawdown']:>9.1%}{a['stress_drawdown']:>10.1%}"
              f"{a['avg_gross']:>10.2f}{a['turnover']:>10.3f}")

    print("\n" + "-" * 92)
    print("  EXECUTIVE VIEW")
    print("-" * 92)
    dd_saved = g("book_unhedged", "max_drawdown") - g("book_hedged", "max_drawdown")
    ret_cost = g("book_hedged", "ann_return") - g("book_unhedged", "ann_return")
    print(f"  Hedging the book changed drawdown by {dd_saved:+.1%} "
          f"and annual return by {ret_cost:+.1%}")
    print(f"  Sharpe: unhedged {g('book_unhedged','sharpe'):.2f} -> "
          f"hedged {g('book_hedged','sharpe'):.2f}")
    print(f"  Risk control: sized arm realised {g('sized_conc','ann_vol'):.1%} vol "
          f"against a {res['target_vol']:.0%} target")
    if res.get("mean_effective_bets"):
        print(f"  Diversification: {res['mean_effective_bets']} effective bets on average")

    print("\n" + "-" * 92)
    print("  RISKS AND LIMITATIONS — read before quoting any number above")
    print("-" * 92)
    market = str(res.get("market", "japan"))
    common = [
        ["No narrative: pillar activation is regime-driven only; historical RSS/filings",
         "do not exist, so this is not the live system's exact behaviour."],
        ["Survivorship: today's tickers back-tested historically; absolute returns are",
         "flattered, relative comparisons survive."],
        ["Costs modelled (5bps turnover, 50bps borrow), not incurred: no market impact,",
         "no capacity limit, no financing beyond borrow."],
    ]
    if market == "japan":
        specific = [
            ["Threshold staleness: the JGB thresholds fire on ~100% of recent days and the",
             "VIX thresholds on ~0%, so recent regime labels lean on FX/rate-diff alone."],
            ["One market, one factor: this hedges Japan carry risk specifically, which is",
             "the only risk this system has replicated evidence about."],
            ["JGB de-staling in japan_macro.py is still the tail-only version, so this run",
             "reads month-stale JGB yields (UK_PORT.md 4.2). Not re-run after the fix."],
        ]
    else:
        specific = [
            ["Thresholds are rolling percentiles resolved WALK-FORWARD (each date sees only",
             "its own trailing window), so this does not inherit Japan's staleness."],
            ["The gilt proxy (IGLT.L) correlates -0.58 with the OECD series versus the JGB",
             "proxy's -0.91, so the UK long-rate dimension is measurably weaker."],
            ["Shorter history: gilt/FTSE-250 series start ~2015, so this window holds ONE",
             "major UK crisis (Sep-2022) plus COVID and Brexit — a far smaller sample than",
             "Japan's 19.5 years. Treat the crisis statistics as illustrative, not proven."],
            ["Japan contagion is OFF: the A/B did not earn it (tools/contagion_ab.py)."],
        ]
    for i, block in enumerate(common + specific, start=1):
        print(f"  {i}. {block[0]}")
        for cont in block[1:]:
            print(f"     {cont}")
    print("=" * 92)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ufis-system-backtest")
    ap.add_argument("--start", default="2007-01-01")
    ap.add_argument("--end", default=None)
    ap.add_argument("--target-vol", type=float, default=0.10)
    ap.add_argument("--cost-bps", type=float, default=5.0)
    ap.add_argument("--market", default="japan", help="MarketProfile to back-test")
    args = ap.parse_args(argv)

    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8")
            except Exception:
                pass
    bootstrap_logging()

    end = args.end or datetime.today().strftime("%Y-%m-%d")
    res = run(args.start, end, target_vol=args.target_vol, cost_bps=args.cost_bps,
              market=args.market)
    _report(res)

    out = (Path("artifacts") /
           f"system_backtest_{args.market}_{datetime.now():%Y%m%d_%H%M%S}.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    print(f"\nWritten to: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""
Portfolio overlay — hedging the book you actually hold.

Sizing (`sizing.py`) answers "how big should a fresh position be". The overlay
answers the question a fund actually asks: *given what I already own, how much
carry-unwind risk am I carrying, and what trade neutralises it?*

    book returns  ->  regress on the carry factor  ->  beta
        ->  hedge ratio = -beta x hedge_fraction(regime)
        ->  concrete hedge trades in notional

THE HOME-RISK FACTOR
--------------------
Each market defines its own factor via `MarketProfile.hedge_factor`, and the
overlay estimates a book's beta to whichever one is active.

  Japan  long carry-funded risk assets, short the yen (EEM + JPY=X). When the
         carry trade unwinds this factor falls hard, and a book with positive
         beta to it falls with it.
  UK     domestic equity + sterling (^FTMC + GBPUSD=X) — a UK book's *home*
         beta, the thing a boutique fund is actually long whether it means to
         be or not.

The factor is a *proxy*, not a traded instrument, and the regression is an
estimate over a trailing window: a beta of 0.8 means the book has historically
moved 0.8% for each 1% of the factor, not that it is guaranteed to.

WHAT THIS DOES NOT CLAIM
------------------------
The overlay reduces exposure. It does not promise profit — the returns backtest
found this signal defensive, not return-generating, and in a market that keeps
rising a hedge costs money. That is what a hedge is.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from src.utils.logging_setup import get_logger

logger = get_logger(__name__)

# Legs of the carry factor: long carry-funded risk, short yen strength.
# JPY=X is yen per dollar, so it FALLS when the yen strengthens — the direction
# that hurts a carry book — hence a positive weight alongside long EM risk.
CARRY_FACTOR_LEGS: dict[str, float] = {
    "EEM": 0.5,      # EM equities — carry-funded, unwinds first
    "JPY=X": 0.5,    # USD/JPY — falls when the yen bids
}

# How much of the estimated exposure to neutralise, by regime. Never 100%: a
# point estimate of beta does not deserve full confidence, and over-hedging on a
# noisy beta converts one risk into another.
REGIME_HEDGE_FRACTION: dict[str, float] = {
    "carry_on": 0.00,
    "carry_stress": 0.25,
    "carry_unwind": 0.60,
    "fiscal_crisis": 0.80,
}

# Instruments the hedge may actually be expressed in.
HEDGE_INSTRUMENTS: dict[str, str] = {
    "EEM": "short EM equities — the carry-funded leg",
    "JPY=X": "long yen (short USD/JPY) — the repatriation bid",
    "^FTMC": "short FTSE 250 — the UK domestic-risk leg",
    "GBPUSD=X": "short sterling — the credibility leg",
    "IGLT.L": "short gilts — the duration leg",
}

MIN_OBSERVATIONS = 40
MAX_ABS_BETA = 3.0


@dataclass
class HedgeTrade:
    ticker: str
    direction: str          # LONG | SHORT
    notional: float         # unsigned magnitude
    rationale: str = ""


@dataclass
class HedgeProposal:
    regime: str
    book_gross: float
    book_beta: float = float("nan")
    beta_r2: float = float("nan")
    beta_stderr: float = float("nan")
    hedge_fraction: float = 0.0
    hedge_notional: float = 0.0
    residual_beta: float = float("nan")
    trades: list[HedgeTrade] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        def r(x, n=4):
            return round(float(x), n) if np.isfinite(x) else None
        return {
            "regime": self.regime,
            "book_gross": round(self.book_gross, 2),
            "book_carry_beta": r(self.book_beta, 3),
            "beta_r2": r(self.beta_r2, 3),
            "beta_stderr": r(self.beta_stderr, 3),
            "hedge_fraction": self.hedge_fraction,
            "hedge_notional": round(self.hedge_notional, 2),
            "residual_beta_after_hedge": r(self.residual_beta, 3),
            "notes": self.notes,
            "trades": [{"ticker": t.ticker, "direction": t.direction,
                        "notional": round(t.notional, 2), "rationale": t.rationale}
                       for t in self.trades],
        }


# ---------------------------------------------------------------------------
def carry_factor_returns(lookback_days: int = 400,
                         legs: dict[str, float] | None = None) -> pd.Series:
    """Daily returns of the home-risk proxy (defaults to Japan's carry factor)."""
    from src.ingestion.market_data import fetch_market_data
    legs = legs or CARRY_FACTOR_LEGS
    end = pd.Timestamp.today()
    start = end - pd.Timedelta(days=lookback_days)
    data = fetch_market_data(list(legs), start=start.strftime("%Y-%m-%d"),
                             end=end.strftime("%Y-%m-%d"))
    cols = {t: df["Close"] for t, df in data.items()
            if df is not None and "Close" in df.columns}
    if not cols:
        return pd.Series(dtype=float)
    rets = pd.DataFrame(cols).pct_change().dropna(how="all")
    built = [w * rets[t] for t, w in legs.items() if t in rets.columns]
    return pd.concat(built, axis=1).sum(axis=1).dropna() if built else pd.Series(dtype=float)


def estimate_beta(book_returns: pd.Series, factor: pd.Series) -> tuple[float, float, float]:
    """OLS beta of the book on the carry factor. Returns (beta, r2, stderr)."""
    df = pd.concat([book_returns.rename("y"), factor.rename("x")], axis=1).dropna()
    if len(df) < MIN_OBSERVATIONS:
        return float("nan"), float("nan"), float("nan")
    x, y = df["x"].to_numpy(), df["y"].to_numpy()
    xc, yc = x - x.mean(), y - y.mean()
    denom = float(xc @ xc)
    if denom <= 0:
        return float("nan"), float("nan"), float("nan")
    beta = float(xc @ yc / denom)
    resid = yc - beta * xc
    ss_tot = float(yc @ yc)
    r2 = float(1.0 - (resid @ resid) / ss_tot) if ss_tot > 0 else float("nan")
    dof = max(len(df) - 2, 1)
    stderr = float(np.sqrt((resid @ resid) / dof / denom))
    return float(np.clip(beta, -MAX_ABS_BETA, MAX_ABS_BETA)), r2, stderr


# ---------------------------------------------------------------------------
def propose_overlay(book, regime: str, lookback_days: int = 400,
                    hedge_fraction: float | None = None,
                    profile=None) -> HedgeProposal:
    """Estimate the book's home-risk exposure and propose the neutralising trade.

    `profile` selects the factor and the by-regime hedge fraction. It defaults
    to Japan's, so every existing caller behaves exactly as before.
    """
    legs = dict(profile.hedge_factor) if profile is not None else CARRY_FACTOR_LEGS
    prop = HedgeProposal(regime=regime, book_gross=book.gross_notional)
    if prop.book_gross <= 0:
        prop.notes.append("empty book — nothing to hedge")
        return prop

    factor = carry_factor_returns(lookback_days, legs=legs)
    book_rets = book.returns(lookback_days)
    if factor.empty or book_rets.empty:
        prop.notes.append("insufficient price history — cannot estimate exposure; "
                          "no hedge proposed rather than a guessed one")
        return prop

    beta, r2, stderr = estimate_beta(book_rets, factor)
    prop.book_beta, prop.beta_r2, prop.beta_stderr = beta, r2, stderr
    if not np.isfinite(beta):
        prop.notes.append(f"beta not estimable from <{MIN_OBSERVATIONS} overlapping days")
        return prop

    if hedge_fraction is not None:
        frac = hedge_fraction
    elif profile is not None:
        frac = profile.hedge_fraction_for(regime)
    else:
        frac = REGIME_HEDGE_FRACTION.get(regime, 0.25)
    prop.hedge_fraction = frac
    if frac <= 0:
        prop.notes.append(f"{regime}: no hedge warranted at this regime")
        return prop

    # A beta indistinguishable from zero is not worth trading against.
    if np.isfinite(stderr) and stderr > 0 and abs(beta) < stderr:
        prop.notes.append(
            f"carry beta {beta:+.2f} is within one standard error ({stderr:.2f}) of zero — "
            f"exposure not reliably distinguishable from noise; hedge withheld")
        return prop

    prop.hedge_notional = abs(beta) * prop.book_gross * frac
    prop.residual_beta = beta * (1.0 - frac)

    # Express the hedge across the factor legs, opposite the book's exposure.
    side_long_factor = beta < 0            # negative beta = short the factor already
    for ticker, w in legs.items():
        direction = "LONG" if side_long_factor else "SHORT"
        prop.trades.append(HedgeTrade(
            ticker=ticker, direction=direction, notional=prop.hedge_notional * w,
            rationale=HEDGE_INSTRUMENTS.get(ticker, "")))

    prop.notes.append(
        f"book carry beta {beta:+.2f} (R^2 {r2:.2f}); hedging {frac:.0%} of it in "
        f"{regime} leaves residual beta {prop.residual_beta:+.2f}")
    if np.isfinite(r2) and r2 < 0.10:
        prop.notes.append(
            f"low R^2 ({r2:.2f}): the carry factor explains little of this book's "
            f"variance, so the hedge addresses a small share of its total risk")
    return prop

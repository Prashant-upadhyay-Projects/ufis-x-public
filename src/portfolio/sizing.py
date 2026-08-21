"""
Risk-based position sizing.

    raw weights (conviction)  ->  vol targeting  ->  regime scaling
        ->  concentration haircut  ->  constraints  ->  sized book

WHY NOT KELLY
-------------
Kelly and its variants size from an expected-edge estimate. The AlphaSphere
replication specifically failed to establish an edge out of sample
(dSharpe +0.595 -> +0.061), and the returns backtest found the regime signal to
be defensive rather than return-generating. Sizing off an edge we could not
reproduce would reintroduce precisely the claim the evidence rejected, wearing
the costume of rigour. Everything below is estimable *without* an edge.

THE THREE LEVERS, AND WHAT ENTITLES THEM
----------------------------------------
1. Volatility targeting — needs only a vol estimate, no edge. Sets base size.
2. Regime scaling — the validated defensive finding (Nikkei 2008: -35% -> -0.7%).
   Stress regimes cut GROSS exposure.
3. Concentration haircut — the replicated H4 finding (rho -0.39, -0.47). When
   the book has fewer independent bets than positions, its volatility is higher
   than the position count implies, so gross is cut to compensate.

For n equally-weighted positions of volatility s, portfolio vol is ~s/sqrt(n)
when independent and ~s when perfectly correlated. With N_eff independent bets
the realised vol is ~s/sqrt(N_eff), so sizing that assumed n independent bets
overshoots by sqrt(n/N_eff). The correction is therefore

    concentration_scalar = sqrt(N_eff / n)

which is 1.0 for a genuinely diversified book and 0.45 for five positions that
are secretly one bet.

Conviction tilts positions relative to one another; it never raises gross.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from src.utils.logging_setup import get_logger

logger = get_logger(__name__)

# Gross exposure permitted per regime — the defensive finding, made numeric.
REGIME_GROSS_SCALAR: dict[str, float] = {
    "carry_on": 1.00,
    "carry_stress": 0.80,
    "carry_unwind": 0.50,
    "fiscal_crisis": 0.30,
}

DEFAULT_TARGET_VOL = 0.10        # 10% annualised
MAX_POSITION_WEIGHT = 0.25       # no single name above a quarter of gross
MAX_GROSS_LEVERAGE = 1.50        # cap on sum(|w|)
MAX_VOL_SCALAR = 3.0             # never lever more than 3x on a low-vol read
MIN_VOL_ANNUAL = 0.02            # floor: avoids dividing by a near-zero vol


@dataclass
class SizedPosition:
    ticker: str
    direction: str               # LONG | SHORT
    weight: float                # signed, fraction of capital
    notional: float              # signed, base currency
    asset_vol: float             # annualised, used for the sizing
    conviction: float
    rationale: str = ""


@dataclass
class SizedBook:
    positions: list[SizedPosition] = field(default_factory=list)
    capital: float = 0.0
    target_vol: float = DEFAULT_TARGET_VOL
    regime: str = ""
    regime_scalar: float = 1.0
    concentration_scalar: float = 1.0
    effective_bets: float = float("nan")
    gross_weight: float = 0.0
    net_weight: float = 0.0
    expected_vol: float = float("nan")
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "capital": self.capital,
            "regime": self.regime,
            "target_vol": self.target_vol,
            "regime_scalar": self.regime_scalar,
            "concentration_scalar": round(self.concentration_scalar, 4),
            "effective_bets": (round(self.effective_bets, 2)
                               if np.isfinite(self.effective_bets) else None),
            "gross_weight": round(self.gross_weight, 4),
            "net_weight": round(self.net_weight, 4),
            "expected_vol": (round(self.expected_vol, 4)
                             if np.isfinite(self.expected_vol) else None),
            "notes": self.notes,
            "positions": [
                {"ticker": p.ticker, "direction": p.direction,
                 "weight": round(p.weight, 4), "notional": round(p.notional, 2),
                 "asset_vol": round(p.asset_vol, 4),
                 "conviction": round(p.conviction, 3), "rationale": p.rationale}
                for p in self.positions
            ],
        }


# ---------------------------------------------------------------------------
def annualised_vol(returns: pd.Series, window: int = 60) -> float:
    r = returns.dropna().tail(window)
    if len(r) < 20:
        return float("nan")
    return float(r.std() * np.sqrt(252))


def effective_bets(corr: np.ndarray) -> float:
    """Participation ratio of the correlation eigenvalues — the same measure the
    memory layer uses, so the risk lens and the sizer cannot disagree."""
    eig = np.linalg.eigvalsh(corr)
    eig = eig[eig > 1e-10]
    return float(eig.sum() ** 2 / np.sum(eig ** 2)) if eig.size else 1.0


def concentration_scalar(n_positions: int, eff_bets: float) -> float:
    """sqrt(N_eff / n): corrects gross for having fewer real bets than names."""
    if n_positions < 2 or not np.isfinite(eff_bets) or eff_bets <= 0:
        return 1.0
    return float(np.clip(np.sqrt(eff_bets / n_positions), 0.2, 1.0))


# ---------------------------------------------------------------------------
def size_positions(
    signals: list[dict],
    capital: float,
    regime: str,
    prices: pd.DataFrame | None = None,
    target_vol: float = DEFAULT_TARGET_VOL,
    vol_window: int = 60,
) -> SizedBook:
    """Turn directional signals into sized positions.

    `signals`: [{"ticker", "direction" (LONG/SHORT), "conviction"}, ...]
    `prices`:  close-price frame for those tickers; fetched if omitted.
    """
    book = SizedBook(capital=capital, target_vol=target_vol, regime=regime)
    signals = [s for s in signals if s.get("direction") in ("LONG", "SHORT")]
    if not signals or capital <= 0:
        book.notes.append("no directional signals — flat book")
        return book

    tickers = [s["ticker"] for s in signals]
    if prices is None:
        from src.ingestion.market_data import fetch_market_data
        end = pd.Timestamp.today()
        start = end - pd.Timedelta(days=400)
        data = fetch_market_data(tickers, start=start.strftime("%Y-%m-%d"),
                                 end=end.strftime("%Y-%m-%d"))
        prices = pd.DataFrame({t: df["Close"] for t, df in data.items()
                               if df is not None and "Close" in df.columns})

    rets = prices.pct_change().dropna(how="all")
    priceable = [t for t in tickers if t in rets.columns and rets[t].dropna().shape[0] >= 20]
    if not priceable:
        book.notes.append("no priceable instruments — cannot size; returning flat")
        return book
    if len(priceable) < len(tickers):
        book.notes.append(f"unpriceable, excluded: {sorted(set(tickers) - set(priceable))}")

    # --- 1. conviction -> relative weights (never sets gross) ---------------
    convictions = {s["ticker"]: max(float(s.get("conviction", 0.5)), 0.05)
                   for s in signals if s["ticker"] in priceable}
    total_conv = sum(convictions.values())
    rel = {t: c / total_conv for t, c in convictions.items()}

    # --- 2. volatility targeting -------------------------------------------
    vols = {t: max(annualised_vol(rets[t], vol_window), MIN_VOL_ANNUAL) for t in priceable}
    # Inverse-vol within the book, then a portfolio-level scalar to the target.
    inv = {t: rel[t] / vols[t] for t in priceable}
    inv_total = sum(inv.values())
    base_w = {t: v / inv_total for t, v in inv.items()}          # sums to 1.0

    signed = {t: (base_w[t] if next(s["direction"] for s in signals if s["ticker"] == t) == "LONG"
                  else -base_w[t]) for t in priceable}

    # Portfolio vol of the unit-gross book, then scale to hit the target.
    sub = rets[priceable].tail(max(vol_window, 60)).dropna()
    w_vec = np.array([signed[t] for t in priceable])
    if len(sub) >= 20:
        cov = sub.cov().to_numpy() * 252
        port_vol = float(np.sqrt(max(w_vec @ cov @ w_vec, 1e-12)))
        corr = sub.corr().to_numpy()
    else:
        port_vol = float(np.mean(list(vols.values())))
        corr = np.eye(len(priceable))
    wanted_scalar = target_vol / max(port_vol, 1e-6)
    vol_scalar = float(np.clip(wanted_scalar, 0.0, MAX_VOL_SCALAR))
    vol_capped = wanted_scalar > MAX_VOL_SCALAR

    # --- 3. regime scaling — the validated defensive finding ----------------
    reg_scalar = REGIME_GROSS_SCALAR.get(regime, 0.8)

    # --- 4. concentration haircut — the validated H4 finding ----------------
    eff = effective_bets(corr) if len(priceable) > 1 else 1.0
    conc_scalar = concentration_scalar(len(priceable), eff)

    total_scalar = vol_scalar * reg_scalar * conc_scalar
    weights = {t: signed[t] * total_scalar for t in priceable}

    # --- 5. constraints ------------------------------------------------------
    for t in list(weights):
        if abs(weights[t]) > MAX_POSITION_WEIGHT:
            weights[t] = float(np.sign(weights[t]) * MAX_POSITION_WEIGHT)
            book.notes.append(f"{t} capped at {MAX_POSITION_WEIGHT:.0%} of capital")
    gross = sum(abs(w) for w in weights.values())
    if gross > MAX_GROSS_LEVERAGE:
        k = MAX_GROSS_LEVERAGE / gross
        weights = {t: w * k for t, w in weights.items()}
        book.notes.append(f"gross scaled to the {MAX_GROSS_LEVERAGE:.2f}x leverage cap")

    # --- assemble ------------------------------------------------------------
    for s in signals:
        t = s["ticker"]
        if t not in weights:
            continue
        book.positions.append(SizedPosition(
            ticker=t, direction=s["direction"], weight=weights[t],
            notional=weights[t] * capital, asset_vol=vols[t],
            conviction=float(s.get("conviction", 0.5)),
            rationale=s.get("note", ""),
        ))

    final_w = np.array([weights[t] for t in priceable])
    book.regime_scalar = reg_scalar
    book.concentration_scalar = conc_scalar
    book.effective_bets = eff
    book.gross_weight = float(np.abs(final_w).sum())
    book.net_weight = float(final_w.sum())
    if len(sub) >= 20:
        book.expected_vol = float(np.sqrt(max(final_w @ (sub.cov().to_numpy() * 252) @ final_w, 0.0)))
    book.notes.insert(0, (
        f"vol_scalar {vol_scalar:.2f} x regime {reg_scalar:.2f} x concentration "
        f"{conc_scalar:.2f} ({eff:.1f} effective bets from {len(priceable)} positions)"
    ))

    # Say so when the book cannot reach its own target rather than quietly
    # under-risking. Under-shooting is the safe direction, but a silent miss is
    # still a miss the user should know about.
    if vol_capped:
        book.notes.append(
            f"target vol NOT reached: {wanted_scalar:.1f}x leverage would be needed but the "
            f"cap is {MAX_VOL_SCALAR:.1f}x — the instruments are too low-volatility for a "
            f"{target_vol:.0%} target at this gross"
        )
    if np.isfinite(book.expected_vol) and book.expected_vol < 0.5 * target_vol:
        book.notes.append(
            f"expected vol {book.expected_vol:.1%} is well under the {target_vol:.0%} target "
            f"— deliberate: regime and concentration scalars cut gross by design"
        )
    return book

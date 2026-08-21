"""
AlphaSphere coordinates for a regime episode.

Three confidence coordinates place an episode on the sphere; a fourth — the one
the experiment actually validated — measures hidden concentration.

WHY CONCENTRATION IS THE GEOMETRIC COORDINATE
---------------------------------------------
The pre-registered AlphaSphere study and its 2010-2018 replication agreed on
three findings and disagreed on one. Persistent non-sector structure replicated
(H2: 11.7x and 8.2x the null). Projection stability as a detector of hidden
concentration replicated and strengthened (H4: rho -0.39 then -0.47). The claim
that geometry generates return did not replicate (dSharpe +0.595 -> +0.061).

So geometry is admitted here strictly as a risk lens. `concentration_risk`
answers the question H4 validated: when the book looks diversified, is it
actually one bet wearing several hats? A carry_unwind briefing that says SHORT
EEM, LONG JPY, LONG gold and SHORT global risk is not four positions — it is one
risk-off position expressed four ways, and the memory should record that.

Method: the effective number of independent bets among the recommended
instruments, via the participation ratio of the correlation matrix eigenvalues:

    effective_bets = (sum of eigenvalues)^2 / sum(eigenvalues^2)

which equals n for n uncorrelated positions and 1 when they collapse onto a
single factor. Normalised to [0, 1], high means concentrated.
"""
from __future__ import annotations

import numpy as np

from src.utils.logging_setup import get_logger

logger = get_logger(__name__)

# Pillar instruments that are actually priceable. Pillars 4's themes (robotics,
# eldercare) have no clean single ticker and are excluded rather than proxied
# badly — an honest gap beats a fabricated series.
PILLAR_TICKERS: dict[int, list[str]] = {
    1: ["JPY=X", "EEM", "TLT"],
    2: ["8306.T"],
    3: ["7203.T", "6758.T"],
    5: ["GC=F", "SPY"],
}

# Fallback priors when prices are unavailable. Crisis regimes concentrate: in a
# genuine unwind, correlations converge toward one and apparent diversification
# evaporates. This is a documented prior, not a measurement, and is flagged as
# such in `concentration_basis`.
REGIME_CONCENTRATION_PRIOR = {
    "carry_on": 0.30,
    "carry_stress": 0.45,
    "carry_unwind": 0.70,
    "fiscal_crisis": 0.85,
}


def _clip01(x: float) -> float:
    return float(max(0.0, min(1.0, x)))


# ---------------------------------------------------------------------------
def correlational_confidence(active_pillars: int, total_pillars: int,
                             narrative_stability: float) -> float:
    """Longitude — breadth of independent agreement.

    Note this measures *agreement*, which is emphatically not the same as
    diversification; `concentration_risk` is what distinguishes them.
    """
    agree = active_pillars / max(total_pillars, 1)
    return _clip01(0.6 * agree + 0.4 * _clip01(narrative_stability))


def causal_confidence(corroboration: float, macro_stress: float,
                      regime_confidence: float) -> float:
    """Latitude — mechanistic strength: how much corroborates the reading."""
    return _clip01(0.4 * _clip01(corroboration)
                   + 0.3 * _clip01(macro_stress)
                   + 0.3 * _clip01(regime_confidence))


def conviction(max_pillar_conviction: float, vix: float | None) -> float:
    """Size — signal strength blended with a participation proxy."""
    participation = _clip01(((vix or 18.0) - 10.0) / 40.0)
    return _clip01(0.8 * _clip01(max_pillar_conviction) + 0.2 * participation)


# ---------------------------------------------------------------------------
def effective_bets(corr: np.ndarray) -> float:
    """Participation ratio of the correlation matrix eigenvalues."""
    eig = np.linalg.eigvalsh(corr)
    eig = eig[eig > 1e-10]
    if eig.size == 0:
        return 1.0
    return float(eig.sum() ** 2 / np.sum(eig ** 2))


def concentration_from_returns(returns) -> tuple[float, float]:
    """(concentration_risk, effective_bets) from a returns frame.

    concentration_risk = 1 - (effective_bets - 1) / (n - 1): zero when the
    positions are mutually independent, one when they are a single bet.
    """
    r = returns.dropna(axis=1, how="all").dropna()
    n = r.shape[1]
    if n < 2 or len(r) < 20:
        return float("nan"), float("nan")
    corr = r.corr().to_numpy()
    if not np.isfinite(corr).all():
        return float("nan"), float("nan")
    eb = effective_bets(corr)
    return _clip01(1.0 - (eb - 1.0) / (n - 1.0)), eb


def concentration_risk(active_pillar_ids: list[int], regime: str,
                       lookback_days: int = 90) -> tuple[float, float, str]:
    """The validated geometric coordinate: hidden concentration in the posture.

    Returns (concentration_risk, effective_bets, basis). Falls back to a regime
    prior — clearly labelled — when prices are unavailable, so the coordinate is
    always present but never silently fabricated.
    """
    tickers = sorted({t for pid in active_pillar_ids for t in PILLAR_TICKERS.get(pid, [])})
    if len(tickers) >= 2:
        try:
            import pandas as pd

            from src.ingestion.market_data import fetch_market_data
            end = pd.Timestamp.today()
            start = end - pd.Timedelta(days=int(lookback_days * 2.2))
            data = fetch_market_data(tickers, start=start.strftime("%Y-%m-%d"),
                                     end=end.strftime("%Y-%m-%d"))
            closes = pd.DataFrame({t: df["Close"] for t, df in data.items()
                                   if "Close" in df.columns})
            cr, eb = concentration_from_returns(closes.pct_change().tail(lookback_days))
            if np.isfinite(cr):
                return cr, eb, f"measured:{len(tickers)}_instruments"
        except Exception as e:  # noqa: BLE001 — never let the memory layer break a run
            logger.warning("concentration_risk: price path failed (%s) — using regime prior",
                           type(e).__name__)

    prior = REGIME_CONCENTRATION_PRIOR.get(regime, 0.5)
    return prior, float("nan"), "regime_prior"


# ---------------------------------------------------------------------------
def from_briefing(briefing, fusion_result=None) -> dict:
    """Compute every coordinate from a finished InvestmentBriefing."""
    pillars = list(getattr(briefing, "pillars", []) or [])
    active = [p for p in pillars if getattr(p, "active", False)]
    active_ids = [getattr(p, "id", 0) for p in active]

    ifl = {"friction": float(getattr(briefing, "friction", 0.0) or 0.0),
           "macro_stress": float(getattr(briefing, "macro_stress", 0.0) or 0.0)}
    stability = 1.0 - ifl["friction"]

    ms = getattr(fusion_result, "macro_state", None)
    regime_conf = float(getattr(ms, "confidence", 0.6) or 0.6)
    vix = getattr(ms, "vix", None)
    # Corroboration proxy: how many drivers the classifier actually recorded.
    drivers = str(getattr(ms, "narrative", "") or "")
    corroboration = _clip01(len([d for d in drivers.split(";") if d.strip()]) / 4.0)

    cr, eb, basis = concentration_risk(active_ids, getattr(briefing, "regime", "carry_on"))
    max_conv = max((float(getattr(p, "conviction", 0.0)) for p in pillars), default=0.0)

    return {
        "correlational_confidence": round(correlational_confidence(len(active), len(pillars) or 5, stability), 4),
        "causal_confidence": round(causal_confidence(corroboration, ifl["macro_stress"], regime_conf), 4),
        "conviction": round(conviction(max_conv, vix), 4),
        "concentration_risk": round(float(cr), 4),
        "effective_bets": round(float(eb), 3) if np.isfinite(eb) else float("nan"),
        "concentration_basis": basis,
        "ifl": {**ifl, "alignment": float(getattr(fusion_result, "institutional_alignment_index", 0.0) or 0.0)},
    }

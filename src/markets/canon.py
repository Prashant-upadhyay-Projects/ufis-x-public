"""
Crisis canon — the reference events each market is measured against.

**The curated canons are not published.** This module ships the structure and
two illustrative UK entries; see `src/financial_ai/case_layer.py` for the full
note on why assembling your own canon is the intended work rather than a gap.

The memory layer's `core` tier is seeded from these: the crises every later
episode is compared to and reconstructed from. They are the system's priors,
so what goes in here decides what it can recognise.

TWO CONVENTIONS THAT MATTER
---------------------------
1. `regime` is stored in the engine's CANONICAL severity names
   (carry_on / carry_stress / carry_unwind / fiscal_crisis), not a market's
   display ladder. `MacroState.regime` carries canonical names, and the memory
   store's `_regime_match` compares regimes as plain strings — so a UK case
   labelled "gilt_stress" would simply never match anything.
   `MarketProfile.to_display()` handles presentation.

2. `macro_features` keeps the legacy Japanese key names (`jpy_30d_change`,
   `jp_10yr`) because similarity scoring reads them positionally against
   `MacroState`. For the UK they mean: 30-day sterling move (negative =
   sterling falling), and the 10-year GILT yield. Ugly, but renaming them
   would ripple into the persisted memory store and the recall gate for no
   gain.

The feature vectors below are ILLUSTRATIVE round numbers, not researched
calibrations. Replace them before drawing any conclusion from a recall result.
"""
from __future__ import annotations

from src.financial_ai.case_layer import HISTORICAL_CASES, HistoricalCase

# The Japan canon — illustrative entries in the public build.
JAPAN_CANON: list[HistoricalCase] = HISTORICAL_CASES


# ---------------------------------------------------------------------------
# UK — anchored on September 2022, the market's defining fiscal-credibility break
# ---------------------------------------------------------------------------
UK_CANON: list[HistoricalCase] = [
    HistoricalCase(
        name="September 2022 LDI / Mini-Budget Gilt Crisis (illustrative)",
        year=2022,
        regime="fiscal_crisis",
        market="uk",
        asof="2022-09-28",
        summary=(
            "An unfunded mini-budget triggered a gilt rout. Leveraged LDI pension "
            "funds faced collateral calls that forced them to sell the very gilts "
            "they were hedging with, and the Bank of England intervened with "
            "emergency long-dated purchases. The anchor case for this market: a "
            "loss of fiscal credibility rather than an external shock. "
            "ILLUSTRATIVE ENTRY — the feature vector is a placeholder."
        ),
        macro_features={
            "jpy_30d_change": -0.11,
            "vix": 32.0,
            "jp_10yr": 4.1,
            "rate_pressure": 0.9,
        },
        outcomes=[
            "Long-dated gilt yields rose sharply over a handful of sessions",
            "The hedge became the risk — LDI funds were forced sellers of their own hedge",
            "PLACEHOLDER — replace with outcomes you have actually verified",
        ],
    ),
    HistoricalCase(
        name="UK Calm Reference (illustrative)",
        year=2015,
        regime="carry_on",
        market="uk",
        asof="2015-06-30",
        summary=(
            "A benign reference point: stable sterling, gilt yields around 2%, low "
            "volatility, no fiscal stress. This is what the absence of a signal "
            "should look like. ILLUSTRATIVE ENTRY."
        ),
        macro_features={
            "jpy_30d_change": 0.01,
            "vix": 14.0,
            "jp_10yr": 2.0,
            "rate_pressure": 0.2,
        },
        outcomes=[
            "Range-bound equities; low realised volatility",
            "PLACEHOLDER — replace with outcomes you have actually verified",
        ],
    ),
]


CANONS: dict[str, list[HistoricalCase]] = {"japan": JAPAN_CANON, "uk": UK_CANON}


def canon_for(market: str) -> list[HistoricalCase]:
    return CANONS.get(str(market).lower(), JAPAN_CANON)

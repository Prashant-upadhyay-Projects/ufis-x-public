"""
CRISIS CANON — STRUCTURE ONLY
=============================

**The curated canon is not published.** This module ships the `HistoricalCase`
structure and two illustrative entries so the memory layer runs end to end.
The private build's canon is larger, and each entry carries a researched event
summary, a calibrated macro feature vector, and a set of outcome notes drawn
from what actually happened. That research is the substance of the memory
layer's core tier and is withheld.

Why this is the right thing to build yourself
---------------------------------------------
The canon is the system's priors. What goes in here decides what the system
can recognise — and it is the least transferable part of the whole design.
A canon of Japanese carry unwinds will not help a UK credit desk, and a canon
assembled from events your book was never exposed to will produce confident,
useless analogues.

So this is not a gap left for convenience. Assembling your own canon is the
work, and doing it forces the questions worth answering: which events would
have hurt *this* book, what did the macro state actually look like on those
days, and what happened next. Two or three genuinely-researched cases beat
twenty imported ones.

How entries are used
--------------------
`RegimeMemory.seed_core()` turns each case into a permanent-tier
`MemoryEpisode`. Later episodes are scored against them for similarity, and
evicted episodes are reconstructed from them. They never decay with recency.

Two conventions that matter
---------------------------
1. `regime` uses the engine's CANONICAL severity names — `carry_on`,
   `carry_stress`, `carry_unwind`, `fiscal_crisis` — never a market's display
   ladder. Regimes are compared as plain strings, so a case labelled with a
   display name would silently never match anything.

2. `macro_features` keeps the original Japanese key names (`jpy_30d_change`,
   `jp_10yr`) across all markets, because similarity scoring reads them
   positionally. For a non-Japan market they mean: 30-day home-currency move
   (negative = currency falling) and the 10-year sovereign yield. Renaming
   them would ripple into the persisted memory store for no gain.

The feature vectors below are ILLUSTRATIVE round numbers, not researched
calibrations. Replace them before drawing any conclusion from a recall result.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class HistoricalCase:
    """One reference event in a market's crisis canon."""

    name: str
    year: int
    regime: str
    summary: str
    macro_features: dict[str, float]
    outcomes: list[str]
    # Which market's canon this belongs to, and the event's actual date.
    # `asof=None` derives `{year}-01-01`. Supplying real dates keeps episode
    # ids from colliding across markets — `MemoryEpisode.make_id` hashes
    # (regime, date), so two markets' 2008 cases would otherwise overwrite
    # one another in the store.
    market: str = "japan"
    asof: str | None = None


# ---------------------------------------------------------------------------
# Illustrative entries — replace with your own researched canon.
# ---------------------------------------------------------------------------
HISTORICAL_CASES: list[HistoricalCase] = [
    HistoricalCase(
        name="August 2024 Carry Trade Unwind (illustrative)",
        year=2024,
        regime="carry_unwind",
        market="japan",
        asof="2024-08-05",
        summary=(
            "A Bank of Japan rate rise coincided with weak US labour data. The yen "
            "appreciated sharply, yen-funded leveraged positions were unwound, and "
            "the Nikkei fell heavily in a single session. ILLUSTRATIVE ENTRY — the "
            "feature vector below is a placeholder, not a researched calibration."
        ),
        macro_features={
            "jpy_30d_change": 0.08,
            "vix": 38.0,
            "jp_10yr": 1.0,
            "rate_pressure": 0.8,
        },
        outcomes=[
            "Sharp single-session equity drawdown concentrated in leveraged positions",
            "Recovery over the following weeks rather than a sustained bear market",
            "PLACEHOLDER — replace with outcomes you have actually verified",
        ],
    ),
    HistoricalCase(
        name="Calm Reference (illustrative)",
        year=2019,
        regime="carry_on",
        market="japan",
        asof="2019-06-28",
        summary=(
            "A benign reference point: stable currency, low volatility, no funding "
            "stress. Every canon needs at least one of these — without a negative "
            "case the system has no picture of what the absence of a signal looks "
            "like, and will find crises everywhere. ILLUSTRATIVE ENTRY."
        ),
        macro_features={
            "jpy_30d_change": 0.00,
            "vix": 14.0,
            "jp_10yr": 0.0,
            "rate_pressure": 0.2,
        },
        outcomes=[
            "Range-bound equities, low realised volatility",
            "PLACEHOLDER — replace with outcomes you have actually verified",
        ],
    ),
]

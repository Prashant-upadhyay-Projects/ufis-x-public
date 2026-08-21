"""
LEXICONS — REFERENCE IMPLEMENTATION
===================================

**This is a reference lexicon set, not the calibrated one.**

The Information Friction Layer scores narrative material by measuring the
density of several term families in a document. The *structure* below — which
families exist, how they are registered, and how the engines consume them — is
the real design and is reproduced faithfully. The *contents* are a compact,
readable starter set chosen to make the engines demonstrably work on the
bundled fixtures.

The calibrated lexicons in the private build are substantially larger, were
tuned against a labelled corpus, and encode most of the iteration cost of this
layer. They are not published.

Building your own is the intended path, and is the part worth doing yourself:
your corpus, your sector, your register. A lexicon that works on Japanese
bank earnings calls will not transfer unchanged to UK asset-manager letters.
Notes on how to approach that are in `docs/DUAL_LANE_DESIGN.md`.

Conventions
-----------
- Entries are lowercase.
- Multi-word entries are matched as substrings against the raw lowercased
  text; single words are matched against the tokenised stream. See
  `text_utils.count_lexicon`.
- Every family is exported through `LEXICON_REGISTRY` so engines can be
  reconfigured without code changes.
"""

from __future__ import annotations

# --- Hedged, non-committal language ----------------------------------------
HEDGING = {
    "may", "might", "could", "possibly", "potentially", "believe",
    "we think", "appears", "seems", "somewhat", "relatively", "broadly",
    "prudent", "cautious", "monitoring", "watching", "in line with expectations",
    "to some extent", "generally",
}

# --- Explicit statements of not-knowing ------------------------------------
UNCERTAINTY = {
    "uncertainty", "uncertain", "unclear", "unpredictable", "volatility",
    "volatile", "risk", "risks", "concerns", "elevated", "challenging",
    "difficult", "headwinds", "pressure", "disruption", "instability",
}

# --- Assertive, committed language -----------------------------------------
CONFIDENCE = {
    "strong", "robust", "confident", "healthy", "well-positioned",
    "well positioned", "committed", "delivered", "delivering", "sustained",
    "leadership", "demonstrated", "solid", "resilient", "disciplined",
    "record", "momentum", "outperformed",
}

# --- Macroeconomic exposure ------------------------------------------------
MACRO_DEFENSIVE = {
    "macro", "macroeconomic", "inflation", "deflation", "recession",
    "rate", "rates", "interest rates", "hike", "tightening", "easing",
    "fiscal", "deficit", "currency", "fx", "exchange rate", "yield",
    "yields", "monetary", "policy", "central bank", "economy", "economic",
    "carry trade", "sovereign",
}

# --- Funding and balance-sheet stress --------------------------------------
REFINANCING = {
    "refinancing", "refinance", "maturity", "maturities", "covenant",
    "covenants", "leverage", "leveraged", "liquidity", "credit facility",
    "revolver", "rollover", "debt service", "amortisation", "amortization",
    "wall of maturities", "funding costs",
}

# --- Disorderly-market language (retail register) --------------------------
PANIC = {
    "panic", "meltdown", "contagion", "crash", "crashing", "collapse",
    "capitulation", "forced selling", "margin call", "margin calls",
    "blow up", "blown up", "vaporized", "torched", "crisis", "fire sale",
    "deleveraging", "sell everything", "buy puts",
}

# --- Withdrawal or suspension of forward guidance --------------------------
GUIDANCE_WITHDRAWAL = {
    "suspending", "suspend", "suspended", "withdraw", "withdrawing",
    "withdrawn", "reassess", "reassessing", "revisit", "revisiting",
    "no longer providing", "pausing", "paused", "not providing guidance",
    "under review",
}

# --- Verbal hesitation markers (phrases only) ------------------------------
HESITATION_PHRASES = {
    "hard to say", "too early to say", "difficult to predict",
    "remains to be seen", "we will have to see", "at this stage",
    "as things stand", "no clear visibility", "limited visibility",
}

# --- Defensive posturing ---------------------------------------------------
DEFENSIVE = {
    "defensive", "de-risk", "de-risking", "derisk", "hedging", "hedge",
    "protect", "protection", "downside", "conservative", "preserve",
    "capital preservation", "reduce exposure", "risk-off",
}

# --- Registry --------------------------------------------------------------
LEXICON_REGISTRY: dict[str, set[str]] = {
    "hedging": HEDGING,
    "uncertainty": UNCERTAINTY,
    "confidence": CONFIDENCE,
    "macro_defensive": MACRO_DEFENSIVE,
    "refinancing": REFINANCING,
    "panic": PANIC,
    "guidance_withdrawal": GUIDANCE_WITHDRAWAL,
    "hesitation": HESITATION_PHRASES,
    "defensive": DEFENSIVE,
}

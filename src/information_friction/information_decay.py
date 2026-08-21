"""
ENGINE 6 — INFORMATION DECAY (REFERENCE IMPLEMENTATION)
=======================================================

**Reference implementation.** Of the six engines this is the closest to the
private build, because it is mechanism rather than calibration: the scoring is
a product of four interpretable factors, and there is little here that tuning
would change. The source-quality priors below are illustrative.

What it measures
----------------
How much a retrieved document is still worth *now*. Relevance is not a
property of a document alone; it decays, and it decays for several
independent reasons at once:

    relevance = semantic_similarity
              x recency_weight        # exp(-lambda * age)
              x regime_alignment      # was the world like this when written?
              x source_quality        # who wrote it

Multiplying rather than averaging is deliberate. These are conjunctive
conditions: a beautifully-matched document from a regime that no longer
resembles today is not partially useful, it is misleading. Averaging would
let a high score on one factor rescue a near-zero on another, which is
exactly the failure this engine exists to prevent.

Why regime alignment matters most
---------------------------------
This is the engine that stops the system reasoning about a carry unwind using
commentary written during a calm carry. That was the original motivation:
retrieval that ignores regime will confidently retrieve the wrong precedent,
and a confident wrong precedent is worse than no precedent at all.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable

from .text_utils import utc_now

# Canonical severity ladder. Regime adjacency is distance along this ladder —
# `carry_stress` is closer to `carry_unwind` than `carry_on` is, so a document
# written one step away retains more of its relevance than one written three.
REGIME_LADDER: list[str] = [
    "carry_on",
    "carry_stress",
    "carry_unwind",
    "fiscal_crisis",
]


def _regime_match(doc_regime: str | None, current_regime: str | None) -> float:
    """Alignment between a document's regime and the current one, in [0, 1].

    An unknown regime on either side returns partial credit rather than zero:
    missing metadata is not evidence of misalignment, and zeroing it would
    silently discard every document that predates regime labelling.
    """
    if not doc_regime or not current_regime:
        return 0.6
    if doc_regime == current_regime:
        return 1.0
    try:
        distance = abs(
            REGIME_LADDER.index(doc_regime) - REGIME_LADDER.index(current_regime)
        )
    except ValueError:
        return 0.5
    return max(0.0, 1.0 - distance / (len(REGIME_LADDER) - 1))


@dataclass
class DocumentMetadata:
    """A retrievable document's metadata."""

    doc_id: str
    timestamp: datetime
    semantic_similarity: float = 1.0
    regime_when_written: str | None = None
    source: str = "unknown"
    historical_relevance: float = 1.0


@dataclass
class DecayedDocument:
    """A document scored for present-day relevance."""

    doc_id: str
    relevance_score: float
    recency_weight: float
    regime_alignment_score: float
    historical_relevance_score: float
    source_quality_score: float
    information_decay_factor: float


class InformationDecayEngine:
    """Engine 6 of the Information Friction Layer."""

    # Source-quality priors — tuned so that filings and central banks dominate
    # retail chatter, but retail still carries *some* weight, since listening
    # to noisy crowds is the whole point of the dual-lane design.
    #
    # Named outlets are reputation priors for LIVE documents whose publisher
    # is genuinely known. The generic tier keys (`wire_service`,
    # `social_forum`) carry the same weight and are used where no publisher is
    # verified — notably the synthetic fixture corpus, which must never be
    # labelled with a real outlet's name. See data/README.md.
    DEFAULT_SOURCE_QUALITY: dict[str, float] = {
        "sec_edgar": 1.00,
        "central_bank": 1.00,
        "earnings_call": 0.95,
        "analyst_report": 0.85,
        "reuters": 0.85,
        "ft": 0.85,
        "bloomberg": 0.85,
        "wire_service": 0.85,  # generic tier — unverified/synthetic wire copy
        "wsj": 0.80,
        "press_release": 0.75,
        "twitter": 0.40,
        "x": 0.40,
        "reddit": 0.35,
        "social_forum": 0.35,  # generic tier — unverified/synthetic forum copy
        "blog": 0.30,
        "unknown": 0.50,
    }

    def __init__(
        self,
        half_life_days: float = 180.0,
        source_quality_overrides: dict[str, float] | None = None,
    ) -> None:
        """`half_life_days` sets the recency curve — 180 means a document
        loses half its weight after six months. Override per domain: filings
        age slowly, forum posts age in days.
        """
        self.half_life_days = half_life_days
        self.lambda_ = math.log(2.0) / max(half_life_days, 1.0)
        self.source_quality = dict(self.DEFAULT_SOURCE_QUALITY)
        if source_quality_overrides:
            self.source_quality.update(source_quality_overrides)

    def score_document(
        self,
        doc: DocumentMetadata,
        current_regime: str | None,
        now: datetime | None = None,
    ) -> DecayedDocument:
        now = now or utc_now()
        age_days = max((now - doc.timestamp).total_seconds() / 86400.0, 0.0)

        recency = math.exp(-self.lambda_ * age_days)
        regime_align = _regime_match(doc.regime_when_written, current_regime)
        source_q = self.source_quality.get(doc.source.lower(), 0.5)
        hist_rel = max(0.0, min(1.0, doc.historical_relevance))

        decay_factor = recency * regime_align * source_q * hist_rel
        relevance = doc.semantic_similarity * decay_factor

        return DecayedDocument(
            doc_id=doc.doc_id,
            relevance_score=relevance,
            recency_weight=recency,
            regime_alignment_score=regime_align,
            historical_relevance_score=hist_rel,
            source_quality_score=source_q,
            information_decay_factor=decay_factor,
        )

    def rerank(
        self,
        docs: Iterable[DocumentMetadata],
        current_regime: str | None,
        now: datetime | None = None,
    ) -> list[DecayedDocument]:
        """Score and return documents sorted by relevance, descending."""
        scored = [self.score_document(d, current_regime, now=now) for d in docs]
        scored.sort(key=lambda d: d.relevance_score, reverse=True)
        return scored

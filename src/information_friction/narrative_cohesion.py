"""
ENGINE 3 — NARRATIVE COHESION (REFERENCE IMPLEMENTATION)
========================================================

**Reference implementation.** Interface and method are the real ones; the
weights are illustrative rather than calibrated. See `lexicons.py`.

What it measures
----------------
Whether documents published in the same window are telling the same story.
When commentary converges, the market has a shared interpretation. When it
fragments — the same events, incompatible readings — that disagreement is
itself information, and it typically precedes repricing.

Outputs
-------
- `narrative_cohesion_score`    — mean pairwise similarity across documents.
- `crowd_confusion_index`       — 1 − cohesion.
- `market_fragmentation_signal` — dispersion of pairwise similarity. High
                                  mean similarity with high variance means
                                  camps have formed, which reads differently
                                  from uniform mild disagreement.
- `panic_acceleration_score`    — panic-register density across the window.

Why bag-of-words cosine
-----------------------
An embedding model would capture paraphrase better. It would also make the
score uninspectable, add a model dependency to a per-document hot path, and
introduce a component whose drift nobody is monitoring. Cosine over token
counts is transparent, has no training-data provenance to defend, and is
sufficient for the question actually being asked: are these documents about
the same thing in the same terms. Swapping in embeddings is a deliberate
upgrade with real costs, not an obvious improvement — the interface here
supports it if you want it.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from statistics import pstdev

from .lexicons import PANIC
from .text_utils import count_lexicon, normalize_score, tokenize


@dataclass
class CohesionResult:
    """Output of the Narrative Cohesion Engine."""

    narrative_cohesion_score: float
    crowd_confusion_index: float
    panic_acceleration_score: float
    market_fragmentation_signal: float

    document_count: int = 0
    mean_similarity: float = 0.0
    similarity_stdev: float = 0.0
    panic_density_mean: float = 0.0


def _cosine(a: Counter, b: Counter) -> float:
    """Cosine similarity between two token-count vectors, in [0, 1]."""
    if not a or not b:
        return 0.0
    shared = set(a) & set(b)
    if not shared:
        return 0.0
    dot = sum(a[t] * b[t] for t in shared)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return normalize_score(dot / (na * nb))


class NarrativeCohesionEngine:
    """Engine 3 of the Information Friction Layer."""

    DENSITY_SCALE: float = 25.0
    NEUTRAL_COHESION: float = 0.5

    def __init__(self, density_scale: float | None = None) -> None:
        self.density_scale = density_scale or self.DENSITY_SCALE

    def score(self, documents) -> CohesionResult:
        """Score a set of same-window documents.

        Blank documents are discarded first. A single surviving document
        returns the neutral cohesion constant rather than 1.0: one document
        agrees with itself trivially, and reporting perfect cohesion would
        overstate what is known.
        """
        docs = [d for d in (documents or []) if d and d.strip()]

        if not docs:
            return CohesionResult(
                narrative_cohesion_score=self.NEUTRAL_COHESION,
                crowd_confusion_index=1.0 - self.NEUTRAL_COHESION,
                panic_acceleration_score=0.0,
                market_fragmentation_signal=0.0,
                document_count=0,
            )

        panic_densities = [count_lexicon(d, PANIC).density for d in docs]
        panic_mean = sum(panic_densities) / len(panic_densities)
        panic_score = normalize_score(panic_mean * self.density_scale)

        if len(docs) == 1:
            return CohesionResult(
                narrative_cohesion_score=self.NEUTRAL_COHESION,
                crowd_confusion_index=1.0 - self.NEUTRAL_COHESION,
                panic_acceleration_score=panic_score,
                market_fragmentation_signal=0.0,
                document_count=1,
                panic_density_mean=panic_mean,
            )

        vectors = [Counter(tokenize(d.lower())) for d in docs]
        sims = [
            _cosine(vectors[i], vectors[j])
            for i in range(len(vectors))
            for j in range(i + 1, len(vectors))
        ]

        mean_sim = sum(sims) / len(sims)
        stdev_sim = pstdev(sims) if len(sims) > 1 else 0.0

        cohesion = normalize_score(mean_sim)

        # Fragmentation is dispersion, not disagreement. Uniformly moderate
        # similarity is a market that mildly disagrees; bimodal similarity is
        # a market that has split into camps, which is the more dangerous
        # configuration and the one this is meant to surface.
        fragmentation = normalize_score(stdev_sim * 2.0)

        return CohesionResult(
            narrative_cohesion_score=cohesion,
            crowd_confusion_index=normalize_score(1.0 - cohesion),
            panic_acceleration_score=panic_score,
            market_fragmentation_signal=fragmentation,
            document_count=len(docs),
            mean_similarity=mean_sim,
            similarity_stdev=stdev_sim,
            panic_density_mean=panic_mean,
        )

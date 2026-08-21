"""
ENGINE 2 — EXECUTIVE CONFIDENCE (REFERENCE IMPLEMENTATION)
==========================================================

**Reference implementation.** The interface, the output contract and the
method are the real ones; the scoring weights are illustrative rather than
calibrated. See `lexicons.py` for the full note on what is and is not
published.

What it measures
----------------
How confident management sounds, and how stable that confidence is. A single
document in, four scores out:

- `executive_confidence_score` — assertive language net of hedged language.
- `guidance_stability_score`   — falls when guidance is suspended or reopened.
- `narrative_stability_score`  — falls with hesitation and uncertainty markers.
- `macro_exposure_score`       — how much of the text is about macro forces
                                 rather than the business itself.

Why density rather than sentiment
---------------------------------
An off-the-shelf sentiment model reports how a text *feels*. What matters
here is narrower and more mechanical: whether the speaker is committing to
claims or declining to. Lexicon density measures that directly, is cheap
enough to run per-document, and — the decisive property — is fully
inspectable. When a briefing says confidence fell, the matched terms are
attached to the result, so the claim can be checked rather than trusted.
`matched_hedging_terms` and `matched_confidence_terms` exist for exactly that.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .lexicons import (
    CONFIDENCE,
    GUIDANCE_WITHDRAWAL,
    HEDGING,
    HESITATION_PHRASES,
    MACRO_DEFENSIVE,
    UNCERTAINTY,
)
from .text_utils import count_lexicon, normalize_score, split_sentences


@dataclass
class ExecutiveConfidenceResult:
    """Output of the Executive Confidence Engine."""

    executive_confidence_score: float
    guidance_stability_score: float
    narrative_stability_score: float
    macro_exposure_score: float

    confidence_density: float = 0.0
    hedging_density: float = 0.0
    defensive_density: float = 0.0
    hesitation_density: float = 0.0
    refinancing_density: float = 0.0
    sentence_count: int = 0

    matched_hedging_terms: list[str] = field(default_factory=list)
    matched_confidence_terms: list[str] = field(default_factory=list)


class ExecutiveConfidenceEngine:
    """Engine 2 of the Information Friction Layer."""

    # Densities are small numbers — a document that is 4% confidence terms is
    # already emphatic. This scale maps that range onto [0, 1] before the
    # scores are combined, so a realistic document can reach the top of the
    # range without a handful of terms saturating it.
    DENSITY_SCALE: float = 25.0

    def __init__(self, density_scale: float | None = None) -> None:
        self.density_scale = density_scale or self.DENSITY_SCALE

    def _scaled(self, density: float) -> float:
        return normalize_score(density * self.density_scale)

    def score(self, text: str | None) -> ExecutiveConfidenceResult:
        """Score a single document.

        Empty input returns a neutral result rather than raising: a missing
        earnings call is an absence of evidence, not evidence of stress.
        """
        text = text or ""
        sentences = split_sentences(text)

        confidence = count_lexicon(text, CONFIDENCE)
        hedging = count_lexicon(text, HEDGING)
        uncertainty = count_lexicon(text, UNCERTAINTY)
        hesitation = count_lexicon(text, HESITATION_PHRASES)
        withdrawal = count_lexicon(text, GUIDANCE_WITHDRAWAL)
        macro = count_lexicon(text, MACRO_DEFENSIVE)

        if not sentences:
            return ExecutiveConfidenceResult(
                executive_confidence_score=0.5,
                guidance_stability_score=1.0,
                narrative_stability_score=1.0,
                macro_exposure_score=0.0,
                sentence_count=0,
            )

        conf_s = self._scaled(confidence.density)
        hedge_s = self._scaled(hedging.density)
        uncert_s = self._scaled(uncertainty.density)
        hesit_s = self._scaled(hesitation.density)
        macro_s = self._scaled(macro.density)

        # Confidence is assertion net of hedging, centred on 0.5 so that a
        # document with neither reads as neutral rather than as failure.
        exec_conf = normalize_score(0.5 + 0.5 * (conf_s - hedge_s))

        # Guidance stability is dominated by explicit withdrawal. One
        # "suspending guidance" outweighs any amount of reassuring language,
        # which is the asymmetry that matters in practice.
        guidance = normalize_score(1.0 - min(1.0, withdrawal.hits * 0.5))

        # Narrative stability degrades with hesitation and stated uncertainty.
        narrative = normalize_score(1.0 - 0.5 * (uncert_s + hesit_s))

        return ExecutiveConfidenceResult(
            executive_confidence_score=exec_conf,
            guidance_stability_score=guidance,
            narrative_stability_score=narrative,
            macro_exposure_score=macro_s,
            confidence_density=confidence.density,
            hedging_density=hedging.density,
            hesitation_density=hesitation.density,
            sentence_count=len(sentences),
            matched_hedging_terms=hedging.matched_terms,
            matched_confidence_terms=confidence.matched_terms,
        )

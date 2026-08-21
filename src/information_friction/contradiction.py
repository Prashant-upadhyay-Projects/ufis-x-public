"""
ENGINE 4 — CONTRADICTION (REFERENCE IMPLEMENTATION)
====================================================

**Reference implementation.** Interface and method are the real ones; the
weights are illustrative rather than calibrated. See `lexicons.py`.

What it measures
----------------
Disagreement *between source camps* — institutional filings, media coverage,
retail forums — rather than disagreement in general. Engine 3 asks whether
the window is cohesive; this asks who disagrees with whom.

The distinction matters because the camps are not interchangeable. When
institutional language stays measured while retail language turns to panic,
that gap is the signal, and it is the input the Adaptive Context Layer uses to
down-weight retail sentiment. A single blended corpus would average that gap
away and lose precisely the thing worth knowing.

Outputs
-------
- `narrative_divergence_score` — mean pairwise divergence across all camps.
- `institutional_retail_gap`   — divergence between those two camps
                                 specifically; the headline disagreement.
- `macro_conflict_score`       — widest gap in macro-term density.
- `uncertainty_spread_index`   — spread of uncertainty density across camps.

Metric
------
Jensen-Shannon divergence in base 2, which is symmetric and bounded in
[0, 1] — 0 for identical distributions, 1 for disjoint vocabularies. The
boundedness is what lets divergence be combined with the other friction
components without one term dominating the composite.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

from .lexicons import MACRO_DEFENSIVE, PANIC, UNCERTAINTY
from .text_utils import count_lexicon, normalize_score, tokenize

INSTITUTIONAL = "institutional"
RETAIL = "retail"


def _distribution(text: str) -> dict[str, float]:
    """Normalised token distribution for a text."""
    counts = Counter(tokenize(text.lower()))
    total = sum(counts.values())
    if not total:
        return {}
    return {t: c / total for t, c in counts.items()}


def _js_divergence(p: dict[str, float], q: dict[str, float]) -> float:
    """Jensen-Shannon divergence in base 2, bounded in [0, 1]."""
    if not p and not q:
        return 0.0
    if not p or not q:
        return 1.0

    vocab = set(p) | set(q)

    def _kl(a: dict[str, float], m: dict[str, float]) -> float:
        total = 0.0
        for t in vocab:
            pa = a.get(t, 0.0)
            pm = m.get(t, 0.0)
            if pa > 0.0 and pm > 0.0:
                total += pa * math.log2(pa / pm)
        return total

    m = {t: 0.5 * (p.get(t, 0.0) + q.get(t, 0.0)) for t in vocab}
    jsd = 0.5 * _kl(p, m) + 0.5 * _kl(q, m)
    return normalize_score(jsd)


@dataclass
class ContradictionResult:
    """Output of the Contradiction Engine."""

    narrative_divergence_score: float
    institutional_retail_gap: float
    macro_conflict_score: float
    uncertainty_spread_index: float

    camp_macro_density: dict[str, float] = field(default_factory=dict)
    camp_uncertainty_density: dict[str, float] = field(default_factory=dict)
    camp_panic_density: dict[str, float] = field(default_factory=dict)
    pairwise_divergence: dict[str, float] = field(default_factory=dict)


class ContradictionEngine:
    """Engine 4 of the Information Friction Layer."""

    def score(self, camp_documents) -> ContradictionResult:
        """Score divergence across source camps.

        Fewer than two camps returns zeros: contradiction is a relation
        between camps, and a single camp cannot contradict itself in any
        sense this engine is entitled to measure.
        """
        camps = {
            name: " ".join(d for d in docs if d)
            for name, docs in (camp_documents or {}).items()
            if docs
        }
        camps = {name: text for name, text in camps.items() if text.strip()}

        macro_density = {
            n: count_lexicon(t, MACRO_DEFENSIVE).density for n, t in camps.items()
        }
        uncertainty_density = {
            n: count_lexicon(t, UNCERTAINTY).density for n, t in camps.items()
        }
        panic_density = {
            n: count_lexicon(t, PANIC).density for n, t in camps.items()
        }

        if len(camps) < 2:
            return ContradictionResult(
                narrative_divergence_score=0.0,
                institutional_retail_gap=0.0,
                macro_conflict_score=0.0,
                uncertainty_spread_index=0.0,
                camp_macro_density=macro_density,
                camp_uncertainty_density=uncertainty_density,
                camp_panic_density=panic_density,
            )

        distributions = {n: _distribution(t) for n, t in camps.items()}
        names = sorted(distributions)

        pairwise: dict[str, float] = {}
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                a, b = names[i], names[j]
                pairwise[f"{a}|{b}"] = _js_divergence(
                    distributions[a], distributions[b]
                )

        divergence = sum(pairwise.values()) / len(pairwise)

        if INSTITUTIONAL in distributions and RETAIL in distributions:
            inst_retail = _js_divergence(
                distributions[INSTITUTIONAL], distributions[RETAIL]
            )
        else:
            # Without both camps present the headline gap is undefined; the
            # overall divergence is the honest stand-in.
            inst_retail = divergence

        macro_conflict = (
            max(macro_density.values()) - min(macro_density.values())
            if macro_density else 0.0
        )
        uncertainty_spread = (
            max(uncertainty_density.values()) - min(uncertainty_density.values())
            if uncertainty_density else 0.0
        )

        return ContradictionResult(
            narrative_divergence_score=normalize_score(divergence),
            institutional_retail_gap=normalize_score(inst_retail),
            macro_conflict_score=normalize_score(macro_conflict),
            uncertainty_spread_index=normalize_score(uncertainty_spread),
            camp_macro_density=macro_density,
            camp_uncertainty_density=uncertainty_density,
            camp_panic_density=panic_density,
            pairwise_divergence=pairwise,
        )

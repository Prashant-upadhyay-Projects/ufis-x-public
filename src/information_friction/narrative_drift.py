"""
ENGINE 1 — NARRATIVE DRIFT (REFERENCE IMPLEMENTATION)
=====================================================

**Reference implementation.** Interface and method are the real ones; the
weights are illustrative rather than calibrated. See `lexicons.py`.

What it measures
----------------
Not what a company says, but how what it says *changes* across successive
windows — consecutive quarters of earnings calls, say. A single confident
call tells you little. A confident call followed by a hedged one followed by
a suspended-guidance one is a trajectory, and the trajectory is the signal.

Outputs
-------
- `narrative_drift_score`         — mean vocabulary displacement between
                                    consecutive windows.
- `management_confidence_delta`   — signed change in confidence, first to
                                    last. Negative means deteriorating.
- `macro_fragility_signal`        — how far the story has moved toward macro
                                    causes and away from the business itself.
- `uncertainty_acceleration`      — rate of change of uncertainty language.
- `refinancing_alarm`             — funding-stress density in the latest window.

Every trajectory is returned alongside its headline so the movement can be
inspected rather than taken on trust.

Note on ordering
----------------
Windows are sorted by timestamp before scoring. Callers hand these in from
filesystem scans and API responses, and neither guarantees chronological
order; a drift engine that silently reported a reversed trajectory as
improvement would be worse than one that refused to run.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .lexicons import CONFIDENCE, MACRO_DEFENSIVE, REFINANCING, UNCERTAINTY
from .text_utils import count_lexicon, normalize_score, tokenize


@dataclass
class DriftWindow:
    """One time-slice of narrative material."""

    timestamp: datetime
    text: str
    label: str = ""


@dataclass
class NarrativeDriftResult:
    """Output of the Narrative Drift Engine."""

    narrative_drift_score: float
    management_confidence_delta: float
    macro_fragility_signal: float
    uncertainty_acceleration: float
    refinancing_alarm: float

    drift_trajectory: list[float] = field(default_factory=list)
    confidence_trajectory: list[float] = field(default_factory=list)
    uncertainty_trajectory: list[float] = field(default_factory=list)
    macro_trajectory: list[float] = field(default_factory=list)
    refinancing_trajectory: list[float] = field(default_factory=list)
    window_labels: list[str] = field(default_factory=list)


def _jaccard_distance(a: str, b: str) -> float:
    """Vocabulary displacement between two texts, in [0, 1].

    Jaccard distance over token sets. Deliberately crude: it responds to a
    change in *what is being talked about* rather than to phrasing, which is
    the level the drift signal operates at.
    """
    ta, tb = set(tokenize(a)), set(tokenize(b))
    if not ta and not tb:
        return 0.0
    union = ta | tb
    if not union:
        return 0.0
    return 1.0 - len(ta & tb) / len(union)


class NarrativeDriftEngine:
    """Engine 1 of the Information Friction Layer."""

    DENSITY_SCALE: float = 25.0

    def __init__(self, density_scale: float | None = None) -> None:
        self.density_scale = density_scale or self.DENSITY_SCALE

    def _scaled(self, density: float) -> float:
        return normalize_score(density * self.density_scale)

    def score(self, windows) -> NarrativeDriftResult:
        """Score a sequence of DriftWindows.

        Fewer than two windows yields a zeroed result — drift is a property of
        a sequence, and reporting a number for a single observation would be
        inventing one.
        """
        ordered = sorted(list(windows), key=lambda w: w.timestamp)

        confidence_traj: list[float] = []
        uncertainty_traj: list[float] = []
        macro_traj: list[float] = []
        refi_traj: list[float] = []
        labels: list[str] = []

        for w in ordered:
            confidence_traj.append(self._scaled(count_lexicon(w.text, CONFIDENCE).density))
            uncertainty_traj.append(self._scaled(count_lexicon(w.text, UNCERTAINTY).density))
            macro_traj.append(self._scaled(count_lexicon(w.text, MACRO_DEFENSIVE).density))
            refi_traj.append(self._scaled(count_lexicon(w.text, REFINANCING).density))
            labels.append(w.label)

        if len(ordered) < 2:
            return NarrativeDriftResult(
                narrative_drift_score=0.0,
                management_confidence_delta=0.0,
                macro_fragility_signal=macro_traj[0] if macro_traj else 0.0,
                uncertainty_acceleration=0.0,
                refinancing_alarm=refi_traj[0] if refi_traj else 0.0,
                confidence_trajectory=confidence_traj,
                uncertainty_trajectory=uncertainty_traj,
                macro_trajectory=macro_traj,
                refinancing_trajectory=refi_traj,
                window_labels=labels,
            )

        drift_traj = [
            _jaccard_distance(ordered[i].text, ordered[i + 1].text)
            for i in range(len(ordered) - 1)
        ]

        drift = sum(drift_traj) / len(drift_traj)
        confidence_delta = confidence_traj[-1] - confidence_traj[0]

        # Uncertainty acceleration is a per-step rate, not a total, so that a
        # sharp two-quarter deterioration is not diluted by a long calm history.
        uncertainty_accel = (
            uncertainty_traj[-1] - uncertainty_traj[0]
        ) / max(len(ordered) - 1, 1)

        # Fragility weights the latest window most: where the story has ended
        # up matters more than where it has been.
        macro_fragility = normalize_score(
            0.7 * macro_traj[-1] + 0.3 * (sum(macro_traj) / len(macro_traj))
        )

        return NarrativeDriftResult(
            narrative_drift_score=normalize_score(drift),
            management_confidence_delta=confidence_delta,
            macro_fragility_signal=macro_fragility,
            uncertainty_acceleration=uncertainty_accel,
            refinancing_alarm=normalize_score(refi_traj[-1]),
            drift_trajectory=drift_traj,
            confidence_trajectory=confidence_traj,
            uncertainty_trajectory=uncertainty_traj,
            macro_trajectory=macro_traj,
            refinancing_trajectory=refi_traj,
            window_labels=labels,
        )

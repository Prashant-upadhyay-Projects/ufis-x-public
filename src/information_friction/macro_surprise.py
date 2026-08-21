"""
ENGINE 5 — MACRO SURPRISE (REFERENCE IMPLEMENTATION)
====================================================

**Reference implementation.** Interface and method are the real ones; the
weights are illustrative rather than calibrated. See `lexicons.py`.

What it measures
----------------
The only engine in the layer that reads numbers rather than text. It scores
how far macro releases and yield prints landed from what was expected, in
units of their own recent volatility.

Standardising by `rolling_std` is the whole point. A 20bp CPI miss is
unremarkable in a volatile inflation regime and a genuine shock in a placid
one; the absolute miss is not comparable across regimes, and the z-score is.
This is also what keeps the engine usable across markets — Japan and the UK
have very different natural scales, and neither needs a bespoke threshold.

Outputs
-------
- `macro_surprise_score`      — mean absolute surprise across all releases.
- `policy_shock_probability`  — surprise restricted to *policy* releases.
- `revision_stress_score`     — magnitude of revisions to prior prints.
- `yield_dislocation_signal`  — surprise across yield observations.

Why policy is separated
-----------------------
A central bank missing consensus is categorically different from a data
print missing consensus: it changes the reaction function itself rather than
the inputs to it. Blending the two would let a noisy CPI series mask a policy
surprise, so `is_policy` releases are scored on their own track.

Squashing
---------
Z-scores are unbounded and the composite indices require [0, 1]. A saturating
transform is used rather than a hard clip so that a 6-sigma print still ranks
above a 4-sigma one instead of both pinning at 1.0 — the ordering survives
even where the scale compresses.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass
class MacroRelease:
    """A macroeconomic data release with its consensus expectation."""

    name: str
    actual: float
    consensus: float
    rolling_std: float = 0.0
    is_policy: bool = False
    revision: float = 0.0


@dataclass
class YieldObservation:
    """An observed yield against its expected level."""

    tenor: str
    observed: float
    expected: float
    rolling_std: float = 0.0


@dataclass
class MacroSurpriseResult:
    """Output of the Macro Surprise Engine."""

    macro_surprise_score: float
    policy_shock_probability: float
    revision_stress_score: float
    yield_dislocation_signal: float

    per_release_z: dict[str, float] = field(default_factory=dict)
    per_yield_z: dict[str, float] = field(default_factory=dict)
    release_count: int = 0
    policy_release_count: int = 0


def _z(actual: float, expected: float, rolling_std: float,
       default_std: float = 1.0) -> float:
    """Absolute surprise in units of the series' own recent volatility.

    A zero or missing `rolling_std` falls back to a unit scale rather than
    dividing by zero. That makes the score a raw absolute miss for series
    with no volatility history — degraded, but defined, and it does not
    silently drop the release from the average.
    """
    std = rolling_std if rolling_std and rolling_std > 0.0 else default_std
    return abs(actual - expected) / std


def _squash(z: float, scale: float = 2.0) -> float:
    """Map an unbounded z-score into [0, 1), saturating smoothly.

    1 - exp(-z/scale): 0 -> 0.00, 1 -> 0.39, 2 -> 0.63, 4 -> 0.86, 6 -> 0.95.
    Strictly monotonic, so ordering between large surprises survives even
    where the scale compresses, and a genuine multi-sigma print reaches the
    top of the range instead of stalling mid-scale. `scale` sets how many
    standard deviations count as a full surprise; 2.0 is a reasonable default
    and is the kind of parameter worth fitting to your own release history.
    """
    if z <= 0.0:
        return 0.0
    return 1.0 - math.exp(-z / scale)


class MacroSurpriseEngine:
    """Engine 5 of the Information Friction Layer."""

    SQUASH_SCALE: float = 2.0
    REVISION_SCALE: float = 0.5

    def __init__(self, squash_scale: float | None = None) -> None:
        self.squash_scale = squash_scale or self.SQUASH_SCALE

    def score(self, releases=(), yields=()) -> MacroSurpriseResult:
        """Score a bundle of releases and yield observations.

        Empty input returns zeros throughout: no releases is an absence of
        evidence about surprise, not evidence of calm.
        """
        releases = list(releases or [])
        yields = list(yields or [])

        per_release_z = {
            r.name: _z(r.actual, r.consensus, r.rolling_std) for r in releases
        }
        per_yield_z = {
            y.tenor: _z(y.observed, y.expected, y.rolling_std) for y in yields
        }

        if releases:
            surprise = sum(
                _squash(z, self.squash_scale) for z in per_release_z.values()
            ) / len(per_release_z)
        else:
            surprise = 0.0

        policy = [r for r in releases if r.is_policy]
        if policy:
            policy_shock = sum(
                _squash(_z(r.actual, r.consensus, r.rolling_std), self.squash_scale)
                for r in policy
            ) / len(policy)
        else:
            policy_shock = 0.0

        if releases:
            revision_stress = sum(
                _squash(abs(r.revision) / self.REVISION_SCALE, self.squash_scale)
                for r in releases
            ) / len(releases)
        else:
            revision_stress = 0.0

        if yields:
            dislocation = sum(
                _squash(z, self.squash_scale) for z in per_yield_z.values()
            ) / len(per_yield_z)
        else:
            dislocation = 0.0

        return MacroSurpriseResult(
            macro_surprise_score=surprise,
            policy_shock_probability=policy_shock,
            revision_stress_score=revision_stress,
            yield_dislocation_signal=dislocation,
            per_release_z=per_release_z,
            per_yield_z=per_yield_z,
            release_count=len(releases),
            policy_release_count=len(policy),
        )

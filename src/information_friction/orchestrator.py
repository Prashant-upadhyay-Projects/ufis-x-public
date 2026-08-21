"""
DUAL-LANE ORCHESTRATOR
======================

Fuses the six IFL engines into one composite `IFLState` object that
downstream consumers (Adaptive Context Layer, Retail Banking, Investment
Management, RAG retrieval) read from.

This is the operational center of the dual-lane architecture. It accepts:

- structured macro releases / yield observations
- unstructured narrative material grouped by source-camp and time-window
- a snapshot of the current macro_state (from v4's macro engine)
- retrievable documents to re-rank for RAG

...and emits a single dictionary-shaped state that other modules consume.

The orchestrator is intentionally stateless — every call returns a fresh
`IFLState`. Persistence is the caller's concern.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Iterable, Mapping, Sequence

from .contradiction import ContradictionEngine, ContradictionResult
from .executive_confidence import (
    ExecutiveConfidenceEngine,
    ExecutiveConfidenceResult,
)
from .information_decay import (
    DecayedDocument,
    DocumentMetadata,
    InformationDecayEngine,
)
from .macro_surprise import (
    MacroRelease,
    MacroSurpriseEngine,
    MacroSurpriseResult,
    YieldObservation,
)
from .narrative_cohesion import CohesionResult, NarrativeCohesionEngine
from .narrative_drift import (
    DriftWindow,
    NarrativeDriftEngine,
    NarrativeDriftResult,
)
from .text_utils import utc_now


# ----------------------------------------------------------------------------
# Composite output
# ----------------------------------------------------------------------------


@dataclass
class IFLState:
    """The composite Information Friction Layer state."""

    timestamp: datetime
    current_regime: str | None

    drift: NarrativeDriftResult | None = None
    executive: ExecutiveConfidenceResult | None = None
    cohesion: CohesionResult | None = None
    contradiction: ContradictionResult | None = None
    surprise: MacroSurpriseResult | None = None
    decayed_documents: list[DecayedDocument] = field(default_factory=list)

    # Composite / aggregate signals — easy headline numbers for dashboards.
    information_friction_index: float = 0.0     # [0, 1] — overall friction
    narrative_stability_index: float = 0.0      # [0, 1] — 1 - friction-ish
    institutional_alignment_index: float = 0.0  # [0, 1] — how aligned camps are
    macro_stress_index: float = 0.0             # [0, 1] — pure macro friction

    def to_dict(self) -> dict:
        """Serialise to a plain dict (datetime → isoformat)."""
        d = asdict(self)
        d["timestamp"] = self.timestamp.isoformat()
        # asdict serialises nested dataclasses already; drop None branches.
        return {k: v for k, v in d.items() if v is not None and v != []}


# ----------------------------------------------------------------------------
# Orchestrator
# ----------------------------------------------------------------------------


class DualLaneOrchestrator:
    """Top-level coordinator for the Information Friction Layer.

    Usage
    -----
    >>> orch = DualLaneOrchestrator()
    >>> state = orch.compute(
    ...     macro_state={"macro_regime": "carry_stress"},
    ...     releases=[...],
    ...     yields=[...],
    ...     drift_windows=[...],
    ...     primary_document="...latest earnings call...",
    ...     camp_documents={"institutional": [...], "retail": [...]},
    ...     same_window_documents=[...],
    ... )
    >>> state.information_friction_index
    0.62
    """

    def __init__(
        self,
        drift_engine: NarrativeDriftEngine | None = None,
        exec_engine: ExecutiveConfidenceEngine | None = None,
        cohesion_engine: NarrativeCohesionEngine | None = None,
        contradiction_engine: ContradictionEngine | None = None,
        surprise_engine: MacroSurpriseEngine | None = None,
        decay_engine: InformationDecayEngine | None = None,
    ) -> None:
        self.drift_engine = drift_engine or NarrativeDriftEngine()
        self.exec_engine = exec_engine or ExecutiveConfidenceEngine()
        self.cohesion_engine = cohesion_engine or NarrativeCohesionEngine()
        self.contradiction_engine = contradiction_engine or ContradictionEngine()
        self.surprise_engine = surprise_engine or MacroSurpriseEngine()
        self.decay_engine = decay_engine or InformationDecayEngine()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def compute(
        self,
        *,
        macro_state: Mapping[str, object] | None = None,
        releases: Iterable[MacroRelease] = (),
        yields: Iterable[YieldObservation] = (),
        drift_windows: Sequence[DriftWindow] = (),
        primary_document: str | None = None,
        camp_documents: Mapping[str, Sequence[str]] | None = None,
        same_window_documents: Sequence[str] = (),
        retrievable_documents: Sequence[DocumentMetadata] = (),
        now: datetime | None = None,
    ) -> IFLState:
        """Compute the full IFLState from a bundle of inputs.

        Every input is optional — engines that receive empty inputs are
        skipped, and their slots stay None in the returned state.
        """
        now = now or utc_now()
        current_regime = (
            str(macro_state.get("macro_regime")) if macro_state and macro_state.get("macro_regime") else None
        )

        # Materialise iterables once — they may be generators we cannot re-consume.
        releases_list = list(releases)
        yields_list = list(yields)
        retrievable_list = list(retrievable_documents)

        drift = self.drift_engine.score(drift_windows) if len(drift_windows) >= 2 else None
        executive = self.exec_engine.score(primary_document) if primary_document else None
        cohesion = (
            self.cohesion_engine.score(same_window_documents)
            if len(same_window_documents) >= 2 else None
        )
        contradiction = (
            self.contradiction_engine.score(camp_documents)
            if camp_documents and len(camp_documents) >= 2 else None
        )
        surprise = (
            self.surprise_engine.score(releases=releases_list, yields=yields_list)
            if (releases_list or yields_list) else None
        )
        decayed = (
            self.decay_engine.rerank(retrievable_list, current_regime, now=now)
            if retrievable_list else []
        )

        state = IFLState(
            timestamp=now,
            current_regime=current_regime,
            drift=drift,
            executive=executive,
            cohesion=cohesion,
            contradiction=contradiction,
            surprise=surprise,
            decayed_documents=decayed,
        )

        self._compute_composite_indices(state)
        return state

    # ------------------------------------------------------------------
    # Composite index logic
    # ------------------------------------------------------------------

    @staticmethod
    def _compute_composite_indices(state: IFLState) -> None:
        """Populate the four headline composite indices on `state`."""
        components: list[float] = []

        if state.drift is not None:
            components.append(state.drift.narrative_drift_score)
            components.append(state.drift.macro_fragility_signal)
            # uncertainty acceleration may be negative; clamp to [0, 1]
            components.append(max(0.0, min(1.0, state.drift.uncertainty_acceleration * 10.0)))
            components.append(state.drift.refinancing_alarm)

        if state.executive is not None:
            # invert confidence — low confidence == friction
            components.append(1.0 - state.executive.executive_confidence_score)
            components.append(1.0 - state.executive.guidance_stability_score)
            components.append(1.0 - state.executive.narrative_stability_score)
            components.append(state.executive.macro_exposure_score)

        if state.cohesion is not None:
            components.append(state.cohesion.crowd_confusion_index)
            components.append(state.cohesion.market_fragmentation_signal)
            components.append(state.cohesion.panic_acceleration_score)

        if state.contradiction is not None:
            components.append(state.contradiction.narrative_divergence_score)
            components.append(state.contradiction.institutional_retail_gap)
            components.append(state.contradiction.macro_conflict_score)
            components.append(state.contradiction.uncertainty_spread_index)

        macro_components: list[float] = []
        if state.surprise is not None:
            macro_components.extend(
                [
                    state.surprise.macro_surprise_score,
                    state.surprise.policy_shock_probability,
                    state.surprise.revision_stress_score,
                    state.surprise.yield_dislocation_signal,
                ]
            )

        if components:
            state.information_friction_index = float(sum(components) / len(components))
            state.narrative_stability_index = 1.0 - state.information_friction_index
        else:
            state.information_friction_index = 0.0
            state.narrative_stability_index = 1.0

        if state.contradiction is not None:
            state.institutional_alignment_index = 1.0 - state.contradiction.narrative_divergence_score
        else:
            state.institutional_alignment_index = 1.0

        if macro_components:
            state.macro_stress_index = float(sum(macro_components) / len(macro_components))
        else:
            state.macro_stress_index = 0.0

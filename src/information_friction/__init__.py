"""
UFIS-X Information Friction Layer (IFL)
=======================================

Public API for the dual-lane intelligence subsystem. Import what you need:

    from src.information_friction import (
        DualLaneOrchestrator, IFLState,
        DriftWindow, MacroRelease, YieldObservation, DocumentMetadata,
    )

See `docs/DUAL_LANE_DESIGN.md` for the architectural rationale.
"""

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
from .orchestrator import DualLaneOrchestrator, IFLState

__all__ = [
    # engines
    "NarrativeDriftEngine",
    "ExecutiveConfidenceEngine",
    "NarrativeCohesionEngine",
    "ContradictionEngine",
    "MacroSurpriseEngine",
    "InformationDecayEngine",
    # orchestrator + composite state
    "DualLaneOrchestrator",
    "IFLState",
    # data classes (inputs)
    "DriftWindow",
    "MacroRelease",
    "YieldObservation",
    "DocumentMetadata",
    # data classes (outputs)
    "NarrativeDriftResult",
    "ExecutiveConfidenceResult",
    "CohesionResult",
    "ContradictionResult",
    "MacroSurpriseResult",
    "DecayedDocument",
]

"""Integration tests for the Dual-Lane Orchestrator and ACL."""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.acl import AdaptiveContextLayer
from src.information_friction import (
    DocumentMetadata,
    DriftWindow,
    DualLaneOrchestrator,
    MacroRelease,
    YieldObservation,
)


# ---------------------------------------------------------------------------
# Calm regime fixture
# ---------------------------------------------------------------------------


def _calm_inputs():
    return dict(
        macro_state={"macro_regime": "carry_on"},
        releases=[MacroRelease(name="CPI", actual=3.0, consensus=3.0, rolling_std=0.2)],
        yields=[
            YieldObservation(tenor="10Y", observed=4.0, expected=4.0, rolling_std=0.1)
        ],
        drift_windows=[
            DriftWindow(
                timestamp=datetime(2024, 1, 1),
                text="Strong growth, healthy margins, robust execution.",
                label="Q1",
            ),
            DriftWindow(
                timestamp=datetime(2024, 4, 1),
                text="Strong growth continued, healthy margins, robust execution.",
                label="Q2",
            ),
        ],
        primary_document=(
            "We delivered strong growth, robust margins, and confident execution. "
            "Our balance sheet remains healthy and well-positioned."
        ),
        camp_documents={
            "institutional": ["Stable conditions, healthy balance sheet."],
            "media": ["Stable conditions, healthy balance sheet."],
            "retail": ["Stable conditions, healthy balance sheet."],
        },
        same_window_documents=[
            "Stable markets and healthy conditions.",
            "Stable markets and healthy conditions.",
        ],
        retrievable_documents=[
            DocumentMetadata(
                doc_id="recent_sec",
                timestamp=datetime(2024, 10, 1),
                semantic_similarity=0.9,
                regime_when_written="carry_on",
                source="sec_edgar",
            )
        ],
        now=datetime(2024, 10, 31),
    )


# ---------------------------------------------------------------------------
# Stressed regime fixture
# ---------------------------------------------------------------------------


def _stressed_inputs():
    return dict(
        macro_state={"macro_regime": "carry_unwind"},
        releases=[
            MacroRelease(
                name="CPI", actual=5.0, consensus=3.0, rolling_std=0.2
            ),
            MacroRelease(
                name="BoJ",
                actual=0.75,
                consensus=0.0,
                rolling_std=0.1,
                is_policy=True,
                revision=0.0,
            ),
        ],
        yields=[
            YieldObservation(
                tenor="JP 10Y", observed=1.5, expected=0.9, rolling_std=0.1
            )
        ],
        drift_windows=[
            DriftWindow(
                timestamp=datetime(2024, 1, 1),
                text="Strong growth, healthy margins, robust execution, confident outlook.",
                label="Q1",
            ),
            DriftWindow(
                timestamp=datetime(2024, 10, 1),
                text="Suspending guidance amid uncertainty, currency volatility, "
                     "and refinancing concerns. It is hard to say when conditions "
                     "will stabilize. We may need to reassess.",
                label="Q3",
            ),
        ],
        primary_document=(
            "We are suspending guidance due to elevated macro uncertainty, "
            "currency volatility, and refinancing concerns. It is hard to say "
            "when conditions will stabilize. We may need to reassess hedging."
        ),
        camp_documents={
            "institutional": [
                "We are monitoring credit conditions; liquidity is adequate; "
                "refinancing pipeline is being managed."
            ],
            "media": [
                "Carry trade unwinds; credit spreads widen; refinancing concerns mount."
            ],
            "retail": [
                "Panic everywhere, margin calls, meltdown coming, buy puts, sell everything!"
            ],
        },
        same_window_documents=[
            "Healthy markets and confident outlook for the year ahead.",
            "Panic selling and forced deleveraging in carry trade unwind.",
            "Stable balance sheet positioning, prudent liquidity management.",
        ],
        retrievable_documents=[
            DocumentMetadata(
                doc_id="aligned",
                timestamp=datetime(2024, 10, 1),
                semantic_similarity=0.9,
                regime_when_written="carry_unwind",
                source="sec_edgar",
            ),
            DocumentMetadata(
                doc_id="stale_calm",
                timestamp=datetime(2023, 1, 1),
                semantic_similarity=0.9,
                regime_when_written="carry_on",
                source="reddit",
            ),
        ],
        now=datetime(2024, 10, 31),
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_orchestrator_runs_all_engines_when_inputs_present():
    orch = DualLaneOrchestrator()
    state = orch.compute(**_stressed_inputs())
    assert state.drift is not None
    assert state.executive is not None
    assert state.cohesion is not None
    assert state.contradiction is not None
    assert state.surprise is not None
    assert len(state.decayed_documents) == 2


def test_orchestrator_skips_engines_with_missing_inputs():
    orch = DualLaneOrchestrator()
    state = orch.compute(macro_state={"macro_regime": "carry_on"})
    assert state.drift is None
    assert state.executive is None
    assert state.cohesion is None
    assert state.contradiction is None
    assert state.surprise is None
    assert state.decayed_documents == []
    assert state.information_friction_index == 0.0
    assert state.narrative_stability_index == 1.0


def test_friction_higher_under_stressed_regime_than_calm():
    orch = DualLaneOrchestrator()
    calm = orch.compute(**_calm_inputs())
    stressed = orch.compute(**_stressed_inputs())
    assert stressed.information_friction_index > calm.information_friction_index
    assert stressed.macro_stress_index > calm.macro_stress_index
    assert stressed.institutional_alignment_index < calm.institutional_alignment_index


def test_acl_tightens_thresholds_under_stress():
    orch = DualLaneOrchestrator()
    acl = AdaptiveContextLayer()
    calm = orch.compute(**_calm_inputs())
    stressed = orch.compute(**_stressed_inputs())
    calm_adj = acl.derive({"macro_regime": "carry_on"}, calm)
    stress_adj = acl.derive({"macro_regime": "carry_unwind"}, stressed)
    assert stress_adj.threshold_tightening > calm_adj.threshold_tightening
    assert stress_adj.retail_signal_weight <= calm_adj.retail_signal_weight
    assert stress_adj.confidence_multiplier <= calm_adj.confidence_multiplier


def test_macro_alert_fires_on_stress():
    orch = DualLaneOrchestrator()
    acl = AdaptiveContextLayer()
    state = orch.compute(**_stressed_inputs())
    adj = acl.derive({"macro_regime": "carry_unwind"}, state)
    assert adj.macro_surprise_alert is True


def test_state_serialises_to_dict():
    orch = DualLaneOrchestrator()
    state = orch.compute(**_stressed_inputs())
    d = state.to_dict()
    assert "timestamp" in d
    assert "current_regime" in d
    assert d["current_regime"] == "carry_unwind"


def test_aligned_document_outranks_stale_misaligned_one():
    orch = DualLaneOrchestrator()
    state = orch.compute(**_stressed_inputs())
    top = state.decayed_documents[0]
    assert top.doc_id == "aligned"


if __name__ == "__main__":
    test_orchestrator_runs_all_engines_when_inputs_present()
    test_orchestrator_skips_engines_with_missing_inputs()
    test_friction_higher_under_stressed_regime_than_calm()
    test_acl_tightens_thresholds_under_stress()
    test_macro_alert_fires_on_stress()
    test_state_serialises_to_dict()
    test_aligned_document_outranks_stale_misaligned_one()
    print("All orchestrator + ACL tests passed.")

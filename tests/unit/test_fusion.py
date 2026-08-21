"""
Tests for the Two-Brain fusion contract (P3).

Locks the central API: (MacroState, IFLState) -> ACLAdjustments -> Decision, plus
the representation bridge and the narrative-aware regime nudge.
"""
from datetime import datetime

from src.fusion import (
    banking_decision,
    fuse,
    macro_state_to_dict,
    narrative_nudge,
)
from src.information_friction import IFLState
from src.utils.schemas import MacroState

TS = datetime(2024, 8, 5)


def _macro(regime="carry_on", risk_appetite=0.85, vol="calm") -> MacroState:
    return MacroState(
        timestamp=TS,
        regime=regime,
        volatility_state=vol,
        confidence=0.8,
        risk_appetite=risk_appetite,
    )


def _ifl(friction: float, alignment: float, macro_stress: float = 0.0) -> IFLState:
    return IFLState(
        timestamp=TS,
        current_regime=None,
        information_friction_index=friction,
        institutional_alignment_index=alignment,
        macro_stress_index=macro_stress,
    )


# -- representation bridge --------------------------------------------------
def test_macro_state_to_dict_maps_regime_key():
    d = macro_state_to_dict(_macro(regime="carry_unwind"))
    assert d["macro_regime"] == "carry_unwind"
    assert 0.0 <= d["carry_stress_score"] <= 1.0


# -- narrative-aware nudge --------------------------------------------------
def test_nudge_escalates_calm_regime_under_high_pressure():
    out, notes = narrative_nudge({"macro_regime": "carry_on"}, _ifl(0.674, 0.081))
    assert out["macro_regime"] == "carry_stress"
    assert "nudge" in notes[0].lower()


def test_nudge_ceiling_does_not_escalate_when_already_elevated():
    out, _ = narrative_nudge({"macro_regime": "carry_unwind"}, _ifl(0.674, 0.081))
    assert out["macro_regime"] == "carry_unwind"


def test_nudge_skipped_when_narrative_is_benign():
    out, _ = narrative_nudge({"macro_regime": "carry_on"}, _ifl(0.0, 1.0))
    assert out["macro_regime"] == "carry_on"


# -- full fusion: narrative materially changes the decision -----------------
def test_high_friction_tightens_and_flips_a_borderline_decision():
    benign = fuse(_macro("carry_on"), _ifl(0.0, 1.0))
    stressed = fuse(_macro("carry_on"), _ifl(0.674, 0.081, macro_stress=0.80))

    # Narrative pulls the regime up and tightens thresholds.
    assert benign.fused_regime == "carry_on"
    assert stressed.fused_regime == "carry_stress"
    assert stressed.adjustments.threshold_tightening > benign.adjustments.threshold_tightening

    # The same borderline borrower flips APPROVE -> REVIEW because of narrative.
    assert benign.decisions[0.28] == "APPROVE"
    assert stressed.decisions[0.28] == "REVIEW"


def test_macro_surprise_alert_propagates():
    stressed = fuse(_macro("carry_on"), _ifl(0.674, 0.081, macro_stress=0.80))
    assert stressed.adjustments.macro_surprise_alert is True


def test_banking_decision_monotonic_in_pd():
    adj = fuse(_macro("carry_on"), _ifl(0.0, 1.0)).adjustments
    assert banking_decision(0.10, adj) == "APPROVE"
    assert banking_decision(0.45, adj) == "REVIEW"
    assert banking_decision(0.90, adj) == "REJECT"

"""Unit tests for the Adaptive Context Layer."""
from __future__ import annotations

import pytest


def test_mode_registry_all_modes_have_profiles():
    from src.acl.mode_registry import MODE_REGISTRY
    assert {"retail_banking", "investment_management",
            "private_equity", "investment_banking"} == set(MODE_REGISTRY.keys())
    for profile in MODE_REGISTRY.values():
        assert profile.base_thresholds


def test_threshold_engine_carry_on_no_change():
    from src.acl.threshold_engine import ThresholdEngine
    eng = ThresholdEngine()
    base = eng.resolve("retail_banking", "carry_on")
    assert base["approve"] == 0.30
    assert base["review"] == 0.60


def test_threshold_engine_fiscal_crisis_tightens_banking():
    from src.acl.threshold_engine import ThresholdEngine
    eng = ThresholdEngine()
    crisis = eng.resolve("retail_banking", "fiscal_crisis")
    # 15% tightening: 0.30 → 0.255, 0.60 → 0.51
    assert crisis["approve"] < 0.30
    assert crisis["review"] < 0.60
    assert abs(crisis["approve"] - 0.255) < 1e-6


def test_threshold_engine_fiscal_crisis_raises_pe_deepdive():
    from src.acl.threshold_engine import ThresholdEngine
    eng = ThresholdEngine()
    crisis = eng.resolve("private_equity", "fiscal_crisis")
    # PE tightening RAISES deep_dive threshold (harder to greenlight)
    assert crisis["deep_dive"] > 0.75


def test_context_router_routes_all_modes(macro_state_carry_unwind):
    from src.acl.context_router import ContextRouter
    router = ContextRouter()
    routes = router.routes_for_all_modes(macro_state_carry_unwind)
    assert len(routes) == 4
    for mode, ctx in routes.items():
        assert ctx.macro_regime == "carry_unwind"
        assert ctx.threshold_tightening == 0.10


def test_macro_translator_narrative_includes_regime(macro_state_fiscal_crisis):
    from src.acl.macro_translator import MacroTranslator
    t = MacroTranslator()
    text = t.narrative(macro_state_fiscal_crisis)
    assert "crisis" in text.lower() or "fiscal" in text.lower()
    impl = t.implications(macro_state_fiscal_crisis)
    assert len(impl) > 0


def test_acl_visible_adaptation(macro_state_carry_on, macro_state_fiscal_crisis):
    """Same mode under different regimes MUST produce different thresholds."""
    from src.acl.context_router import ContextRouter
    router = ContextRouter()
    ctx_calm = router.route("retail_banking", macro_state_carry_on)
    ctx_crisis = router.route("retail_banking", macro_state_fiscal_crisis)
    assert ctx_calm.resolved_thresholds != ctx_crisis.resolved_thresholds
    assert ctx_crisis.resolved_thresholds["approve"] < ctx_calm.resolved_thresholds["approve"]

"""
Tests for the thesis A/B harness (P6) — System A (structured-only) vs
System B (structured + IFL): divergence, attribution, and direction.
"""
import pytest

from src.thesis_ab import SEVERITY, run_all


@pytest.fixture(scope="module")
def results():
    return run_all()


def test_stressed_scenario_b_is_tighter(results):
    s1 = results[0]
    assert s1.tightening_B > s1.tightening_A
    assert s1.n_flips >= 1


def test_calm_scenario_nudges_regime_and_flips(results):
    # The headline early-warning test: numbers say carry_on, narrative says danger.
    s2 = results[1]
    assert s2.regime_A == "carry_on"
    assert s2.regime_B == "carry_stress"
    assert s2.n_flips >= 1


def test_system_b_is_never_looser_than_a(results):
    # Narrative friction can only tighten (raise severity), never loosen.
    for r in results:
        for pd, a, b, _flipped in r.rows:
            assert SEVERITY[b] >= SEVERITY[a], f"{r.scenario} PD={pd}: B looser than A"


def test_every_diverging_scenario_has_attribution(results):
    for r in results:
        if r.n_flips:
            assert r.attribution, f"{r.scenario}: flips without attribution"

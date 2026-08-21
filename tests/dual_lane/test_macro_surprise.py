"""Tests for the Macro Surprise Engine (Engine 5)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.information_friction import (
    MacroRelease,
    MacroSurpriseEngine,
    YieldObservation,
)


def test_no_inputs_returns_zeros():
    engine = MacroSurpriseEngine()
    result = engine.score(releases=[], yields=[])
    assert result.macro_surprise_score == 0.0
    assert result.policy_shock_probability == 0.0
    assert result.revision_stress_score == 0.0
    assert result.yield_dislocation_signal == 0.0


def test_large_consensus_miss_drives_surprise_score():
    engine = MacroSurpriseEngine()
    on_consensus = MacroRelease(
        name="CPI", actual=3.0, consensus=3.0, rolling_std=0.2
    )
    big_miss = MacroRelease(
        name="CPI", actual=4.5, consensus=3.0, rolling_std=0.2
    )
    assert engine.score(releases=[big_miss]).macro_surprise_score > engine.score(
        releases=[on_consensus]
    ).macro_surprise_score


def test_policy_shock_only_uses_policy_releases():
    engine = MacroSurpriseEngine()
    non_policy = [MacroRelease(name="CPI", actual=5.0, consensus=3.0, rolling_std=0.2)]
    policy = [
        MacroRelease(
            name="BoJ", actual=0.5, consensus=0.0, rolling_std=0.1, is_policy=True
        )
    ]
    assert engine.score(releases=non_policy).policy_shock_probability == 0.0
    assert engine.score(releases=policy).policy_shock_probability > 0.5


def test_revision_stress_scales_with_magnitude():
    engine = MacroSurpriseEngine()
    small_rev = [MacroRelease(name="GDP", actual=2, consensus=2, revision=0.05)]
    big_rev = [MacroRelease(name="GDP", actual=2, consensus=2, revision=0.6)]
    assert engine.score(releases=big_rev).revision_stress_score > engine.score(
        releases=small_rev
    ).revision_stress_score


def test_yield_dislocation_signal_rises_with_zscore():
    engine = MacroSurpriseEngine()
    small = [YieldObservation(tenor="10Y", observed=4.1, expected=4.0, rolling_std=0.1)]
    big = [YieldObservation(tenor="10Y", observed=4.8, expected=4.0, rolling_std=0.1)]
    assert engine.score(yields=big).yield_dislocation_signal > engine.score(
        yields=small
    ).yield_dislocation_signal


def test_all_outputs_in_unit_interval():
    engine = MacroSurpriseEngine()
    result = engine.score(
        releases=[
            MacroRelease(
                name="CPI",
                actual=10.0,
                consensus=3.0,
                rolling_std=0.5,
                is_policy=True,
                revision=2.0,
            )
        ],
        yields=[
            YieldObservation(
                tenor="10Y", observed=10.0, expected=4.0, rolling_std=0.5
            )
        ],
    )
    for v in (
        result.macro_surprise_score,
        result.policy_shock_probability,
        result.revision_stress_score,
        result.yield_dislocation_signal,
    ):
        assert 0.0 <= v <= 1.0


if __name__ == "__main__":
    test_no_inputs_returns_zeros()
    test_large_consensus_miss_drives_surprise_score()
    test_policy_shock_only_uses_policy_releases()
    test_revision_stress_scales_with_magnitude()
    test_yield_dislocation_signal_rises_with_zscore()
    test_all_outputs_in_unit_interval()
    print("All macro_surprise tests passed.")

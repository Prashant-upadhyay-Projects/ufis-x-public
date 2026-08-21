"""Tests for the Narrative Drift Engine (Engine 1)."""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.information_friction import DriftWindow, NarrativeDriftEngine


def _windows() -> list[DriftWindow]:
    return [
        DriftWindow(
            timestamp=datetime(2024, 1, 1),
            text="We delivered strong growth, robust margins, and confident execution. "
                 "Our balance sheet is healthy and we are well-positioned.",
            label="Q1",
        ),
        DriftWindow(
            timestamp=datetime(2024, 4, 1),
            text="Results were in line with expectations. We are watching the macro "
                 "environment carefully and may revise our outlook.",
            label="Q2",
        ),
        DriftWindow(
            timestamp=datetime(2024, 7, 1),
            text="We are suspending guidance due to macro uncertainty, currency "
                 "volatility, and refinancing concerns around 2026 maturities.",
            label="Q3",
        ),
    ]


def test_single_window_returns_zero_drift():
    engine = NarrativeDriftEngine()
    result = engine.score([_windows()[0]])
    assert result.narrative_drift_score == 0.0
    assert result.management_confidence_delta == 0.0


def test_drift_is_positive_across_quarters():
    engine = NarrativeDriftEngine()
    result = engine.score(_windows())
    assert result.narrative_drift_score > 0.0
    assert len(result.drift_trajectory) == 2


def test_confidence_falls_quarter_over_quarter():
    engine = NarrativeDriftEngine()
    result = engine.score(_windows())
    # Q1 should have higher confidence density than Q3.
    assert result.confidence_trajectory[0] > result.confidence_trajectory[-1]
    # Management confidence delta is signed; in this corpus it should be negative.
    assert result.management_confidence_delta <= 0.0


def test_uncertainty_acceleration_rises():
    engine = NarrativeDriftEngine()
    result = engine.score(_windows())
    # Uncertainty density should be higher at end than at start.
    assert result.uncertainty_trajectory[-1] >= result.uncertainty_trajectory[0]


def test_macro_fragility_signal_in_unit_interval():
    engine = NarrativeDriftEngine()
    result = engine.score(_windows())
    assert 0.0 <= result.macro_fragility_signal <= 1.0
    assert 0.0 <= result.refinancing_alarm <= 1.0


def test_unsorted_windows_are_handled():
    engine = NarrativeDriftEngine()
    windows = _windows()
    reversed_windows = list(reversed(windows))
    # Score should match regardless of input order.
    forward = engine.score(windows).drift_trajectory
    reversed_traj = engine.score(reversed_windows).drift_trajectory
    assert forward == reversed_traj


if __name__ == "__main__":
    test_single_window_returns_zero_drift()
    test_drift_is_positive_across_quarters()
    test_confidence_falls_quarter_over_quarter()
    test_uncertainty_acceleration_rises()
    test_macro_fragility_signal_in_unit_interval()
    test_unsorted_windows_are_handled()
    print("All narrative_drift tests passed.")

"""
Tests for the backtest instrument (P6b). The defining property: it must detect
lift when macro/narrative truly drive defaults (coupled), and find ~none when
they don't (null control). Deterministic (fixed seed).
"""
from src.backtest import run_backtest


def _by_arm(results):
    return {r.arm: r for r in results}


def test_coupled_shows_positive_macro_and_narrative_lift():
    r = _by_arm(run_backtest("coupled"))
    assert r["B_+macro"].prauc_overall > r["A_borrower"].prauc_overall          # macro helps
    assert r["C_+macro+narrative"].prauc_overall > r["B_+macro"].prauc_overall  # narrative adds more


def test_null_control_shows_negligible_lift():
    r = _by_arm(run_backtest("null"))
    macro_lift = r["B_+macro"].prauc_overall - r["A_borrower"].prauc_overall
    narr_lift = r["C_+macro+narrative"].prauc_overall - r["B_+macro"].prauc_overall
    assert abs(macro_lift) < 0.01     # integrity: no manufactured signal
    assert abs(narr_lift) < 0.01

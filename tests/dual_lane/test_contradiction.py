"""Tests for the Contradiction Engine (Engine 4)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.information_friction import ContradictionEngine


def test_aligned_camps_have_low_divergence():
    engine = ContradictionEngine()
    text = "Carry trade unwinds disrupting credit and currency markets globally."
    result = engine.score(
        {"institutional": [text], "media": [text], "retail": [text]}
    )
    assert result.narrative_divergence_score < 0.2
    assert result.institutional_retail_gap < 0.2


def test_divergent_camps_produce_high_divergence():
    engine = ContradictionEngine()
    institutional = [
        "We are monitoring credit conditions and remain prudent. Liquidity is adequate. "
        "Refinancing pipeline is being managed in line with covenant frameworks."
    ]
    retail = [
        "Carry trade is going to blow up everything. Margin calls everywhere. "
        "This is 2008 again but worse. Buy puts. Total meltdown coming."
    ]
    result = engine.score({"institutional": institutional, "retail": retail})
    assert result.narrative_divergence_score > 0.5
    assert result.institutional_retail_gap > 0.5


def test_single_camp_returns_zero_divergence():
    engine = ContradictionEngine()
    result = engine.score({"media": ["some text"]})
    assert result.narrative_divergence_score == 0.0


def test_pairwise_divergence_keys_present():
    engine = ContradictionEngine()
    result = engine.score(
        {
            "institutional": ["balance sheet is healthy and well positioned"],
            "media": ["central bank holds rates steady amid mixed data"],
            "retail": ["panic selling everything is crashing"],
        }
    )
    assert len(result.pairwise_divergence) == 3
    # All values should be in [0, 1] (squared JS divergence in base-2).
    for v in result.pairwise_divergence.values():
        assert 0.0 <= v <= 1.0


def test_macro_conflict_increases_with_density_gap():
    engine = ContradictionEngine()
    result = engine.score(
        {
            "institutional": [
                "inflation recession rate hike tightening macro fiscal deficit"
            ] * 5,
            "retail": ["dogs cats sunshine pizza beach holiday"],
        }
    )
    assert result.macro_conflict_score > 0.5


if __name__ == "__main__":
    test_aligned_camps_have_low_divergence()
    test_divergent_camps_produce_high_divergence()
    test_single_camp_returns_zero_divergence()
    test_pairwise_divergence_keys_present()
    test_macro_conflict_increases_with_density_gap()
    print("All contradiction tests passed.")

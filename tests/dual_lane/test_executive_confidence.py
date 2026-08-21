"""Tests for the Executive Confidence Engine (Engine 2)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.information_friction import ExecutiveConfidenceEngine


CONFIDENT_CALL = (
    "We delivered strong growth, robust margins, and confident execution. "
    "Our balance sheet remains healthy and well-positioned. We are committed "
    "to delivering sustained value and remain confident in our outlook. "
    "We have demonstrated leadership across all key markets."
)

STRESSED_CALL = (
    "Results were challenging and we believe it would be prudent to take a "
    "more cautious posture. We are suspending guidance given the elevated "
    "uncertainty around interest rates and currency volatility. We may need "
    "to reassess our hedging strategy, and we are revisiting our capital "
    "return framework. It is hard to say when conditions will stabilize."
)


def test_confident_call_scores_higher_than_stressed():
    engine = ExecutiveConfidenceEngine()
    conf = engine.score(CONFIDENT_CALL)
    stress = engine.score(STRESSED_CALL)
    assert conf.executive_confidence_score > stress.executive_confidence_score


def test_stressed_call_triggers_guidance_withdrawal():
    engine = ExecutiveConfidenceEngine()
    result = engine.score(STRESSED_CALL)
    # "suspending" and "reassess" are guidance-withdrawal markers.
    assert result.guidance_stability_score < 1.0


def test_all_scores_in_unit_interval():
    engine = ExecutiveConfidenceEngine()
    for text in (CONFIDENT_CALL, STRESSED_CALL):
        r = engine.score(text)
        assert 0.0 <= r.executive_confidence_score <= 1.0
        assert 0.0 <= r.guidance_stability_score <= 1.0
        assert 0.0 <= r.narrative_stability_score <= 1.0
        assert 0.0 <= r.macro_exposure_score <= 1.0


def test_empty_text_returns_neutral():
    engine = ExecutiveConfidenceEngine()
    r = engine.score("")
    assert 0.0 <= r.executive_confidence_score <= 1.0
    assert r.sentence_count == 0


def test_matched_terms_are_exposed():
    engine = ExecutiveConfidenceEngine()
    r = engine.score(STRESSED_CALL)
    # Some hedging term should have been matched.
    assert len(r.matched_hedging_terms) > 0


if __name__ == "__main__":
    test_confident_call_scores_higher_than_stressed()
    test_stressed_call_triggers_guidance_withdrawal()
    test_all_scores_in_unit_interval()
    test_empty_text_returns_neutral()
    test_matched_terms_are_exposed()
    print("All executive_confidence tests passed.")

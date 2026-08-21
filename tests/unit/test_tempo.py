"""
Tests for the Tempo Layer (P4) — stakes×time classification, the cheap-first
cascade, escalation, the anytime/relevance skips, and the mindful-ask.
"""
from src.tempo import DecisionRequest, classify, run


# -- classification ---------------------------------------------------------
def test_classify_fast_on_tight_time():
    t = classify(DecisionRequest("trade", stakes_gbp=100, time_budget_ms=150))
    assert t.name == "FAST"
    assert not t.run_narrative and not t.allow_expensive


def test_classify_deep_on_high_stakes_and_time():
    t = classify(DecisionRequest("deal", stakes_gbp=100_000_000, time_budget_ms=60_000))
    assert t.name == "DEEP"
    assert t.run_narrative and t.allow_expensive


def test_classify_standard_otherwise():
    t = classify(DecisionRequest("credit", stakes_gbp=50_000, time_budget_ms=2000))
    assert t.name == "STANDARD"
    assert t.run_narrative and not t.allow_expensive


# -- cascade behavior -------------------------------------------------------
def test_fast_runs_cheap_lanes_only():
    td = run(DecisionRequest("trade", stakes_gbp=100, time_budget_ms=150, pd_score=0.28))
    assert td.plan.ran == ["numerical_regime", "macro_surprise"]
    assert any(s["lane"] == "narrative_friction" for s in td.plan.skipped)
    assert td.fusion.information_friction_index == 0.0   # narrative engines off
    assert td.plan.asks == []                            # tiny stakes → no flag


def test_deep_runs_all_lanes():
    td = run(DecisionRequest("deal", stakes_gbp=100_000_000, time_budget_ms=60_000, pd_score=0.28))
    assert "narrative_friction" in td.plan.ran
    assert "finbert_llm_deepen" in td.plan.ran


def test_standard_escalates_on_borderline_high_stakes():
    td = run(DecisionRequest("credit", stakes_gbp=300_000, time_budget_ms=2000, pd_score=0.28))
    assert td.plan.escalated is True
    assert "finbert_llm_deepen" in td.plan.ran


def test_standard_does_not_escalate_when_decision_is_clear():
    td = run(DecisionRequest("credit", stakes_gbp=300_000, time_budget_ms=2000, pd_score=0.05))
    assert td.plan.escalated is False
    assert any(s["lane"] == "finbert_llm_deepen" for s in td.plan.skipped)


# -- mindful-ask ------------------------------------------------------------
def test_mindful_ask_fires_for_high_stakes_fast_path():
    td = run(DecisionRequest("deal_urgent", stakes_gbp=100_000_000, time_budget_ms=150, pd_score=0.28))
    assert td.plan.tier == "FAST"
    assert td.plan.asks  # £100M on numbers-only must be surfaced, not silent

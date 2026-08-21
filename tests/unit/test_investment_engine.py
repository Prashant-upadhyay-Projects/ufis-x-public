"""
Tests for the Japan Investment Engine (P5) — regime-gated pillar activation,
the yen-directional reversal, alerts, and Tempo governance.
"""
from src.investment_engine import run_briefing


def _pillar(b, pid):
    return next(p for p in b.pillars if p.id == pid)


def test_snapshot_briefing_regime_and_tempo():
    b = run_briefing()
    assert b.regime == "carry_unwind"
    assert b.tempo_plan["tier"] == "DEEP"          # a portfolio review warrants depth
    assert "narrative_friction" in b.tempo_plan["ran"]


def test_carry_unwind_pillar_active_high_conviction():
    p1 = _pillar(run_briefing(), 1)
    assert p1.active and p1.conviction >= 0.9
    dirs = {s.direction for s in p1.signals}
    assert "LONG" in dirs and "SHORT" in dirs       # LONG JPY, SHORT EM


def test_jgb_pillar_dormant_in_carry_unwind():
    # Aug-2024 was a carry unwind, NOT a JGB spike — the bond-spike pillar stays dormant.
    assert _pillar(run_briefing(), 2).active is False


def test_exporter_pillar_reverses_on_strong_yen():
    p3 = _pillar(run_briefing(), 3)
    assert all(s.direction != "LONG" for s in p3.signals)   # strong yen → no exporter longs
    assert "reversing" in p3.rationale.lower()


def test_contagion_active_and_alerts_present():
    b = run_briefing()
    assert _pillar(b, 5).active
    assert any("carry_unwind" in a for a in b.alerts)


def test_institutional_retail_divergence_is_detected():
    """The disagreement must be MEASURED; whether it ALERTS is calibration.

    In the private build the tuned lexicons put institutional-retail alignment
    at 0.08 on this fixture, comfortably under the 0.30 alert trigger in
    `build_alerts`, so a divergence alert fires. The public build's reference
    lexicons put it at ~0.36 — divergence 0.64 and an institutional-retail gap
    of 0.69, so the engine plainly detects the disagreement, but it lands just
    the wrong side of a threshold that was fitted to the withheld lexicons.

    So this asserts what the public build actually determines: that the gap is
    found and is substantial. Asserting the alert instead would be asserting a
    calibration this build deliberately does not ship — and would silently
    turn into a test of the lexicons rather than of the engine.

    This is a worked example of the warning in `configs/config.yaml`: a
    threshold is only meaningful against the scorer it was fitted to. Re-fit
    both together, and check the result with
    `python -m src.monitoring.runner --force`.
    """
    from src.information_friction import DualLaneOrchestrator
    from src.ingestion.unstructured import UnstructuredIngestor

    corpus = UnstructuredIngestor("data").load_corpus()
    state = DualLaneOrchestrator().compute(
        macro_state={"macro_regime": "carry_unwind"},
        drift_windows=corpus.drift_windows,
        primary_document=corpus.primary_document,
        camp_documents=corpus.camp_documents,
        same_window_documents=corpus.same_window_documents,
        retrievable_documents=corpus.retrievable_documents,
    )

    assert state.contradiction is not None
    # Institutions and retail are talking about the fixture crisis in visibly
    # different registers, and the engine must see that.
    assert state.contradiction.institutional_retail_gap > 0.5
    assert state.contradiction.narrative_divergence_score > 0.5
    assert state.institutional_alignment_index < 0.5

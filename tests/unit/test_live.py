"""
Offline test of the live-UFIS assembly (P8). The two network feeds and the live
Numerical Brain are stubbed, so this validates the wiring without hitting the
network (the real feeds are exercised by `python -m src.live`).
"""
from datetime import datetime

from src import live
from src import live_feeds as lf
from src import numerical_brain as nb
from src.information_friction import DocumentMetadata, DriftWindow, MacroRelease, YieldObservation
from src.ingestion.unstructured import UnstructuredCorpus


def _fake_structured():
    return (
        [MacroRelease(name="Japan 10Y Yield (%)", actual=2.5, consensus=1.7,
                      rolling_std=0.2, is_policy=False, revision=0.0)],
        [YieldObservation(tenor="Japan 10Y Yield (%)", observed=2.5, expected=1.7, rolling_std=0.2)],
    )


def _fake_corpus():
    ts = datetime(2026, 5, 1)
    return UnstructuredCorpus(
        drift_windows=[DriftWindow(timestamp=ts, text="BoJ yields hitting new highs; policy dilemma deepens.", label="i0")],
        camp_documents={
            "institutional": ["BoJ yields hitting new highs; policy dilemma deepens."],
            "media": ["Japan yield-curve pressure threatens global carry trades."],
        },
        same_window_documents=["BoJ yields hitting new highs.", "Japan yield-curve pressure threatens carry trades."],
        retrievable_documents=[DocumentMetadata(doc_id="i0", timestamp=ts, semantic_similarity=1.0,
                                                regime_when_written=None, source="institutional", historical_relevance=1.0)],
        primary_document="BoJ yields hitting new highs; policy dilemma deepens.",
    )


def test_run_live_assembles_briefing_offline(monkeypatch):
    monkeypatch.setattr(lf, "live_structured", _fake_structured)
    monkeypatch.setattr(lf, "live_corpus", _fake_corpus)
    monkeypatch.setattr(nb, "build_macro_state", lambda mode="live": nb.from_snapshot())  # offline regime

    briefing, fr, releases, corpus = live.run_live()

    assert briefing.regime in ("carry_on", "carry_stress", "carry_unwind", "fiscal_crisis")
    assert len(briefing.pillars) == 5
    assert "macro_surprise" in briefing.tempo_plan["ran"]      # live releases present
    assert "narrative_friction" in briefing.tempo_plan["ran"]  # live corpus present

"""Tests for the Information Decay Engine (Engine 6)."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.information_friction import DocumentMetadata, InformationDecayEngine


def _doc(
    doc_id: str,
    age_days: int,
    regime: str | None,
    source: str,
    similarity: float = 1.0,
) -> DocumentMetadata:
    now = datetime(2024, 10, 31)
    return DocumentMetadata(
        doc_id=doc_id,
        timestamp=now - timedelta(days=age_days),
        semantic_similarity=similarity,
        regime_when_written=regime,
        source=source,
    )


def test_recent_document_outranks_old_one_same_regime():
    engine = InformationDecayEngine(half_life_days=180)
    now = datetime(2024, 10, 31)
    recent = _doc("recent", 10, "carry_unwind", "sec_edgar")
    old = _doc("old", 720, "carry_unwind", "sec_edgar")
    ranked = engine.rerank([recent, old], current_regime="carry_unwind", now=now)
    assert ranked[0].doc_id == "recent"


def test_regime_aligned_doc_outranks_misaligned_doc_same_recency():
    engine = InformationDecayEngine(half_life_days=180)
    now = datetime(2024, 10, 31)
    aligned = _doc("aligned", 10, "carry_unwind", "sec_edgar")
    misaligned = _doc("misaligned", 10, "carry_on", "sec_edgar")
    ranked = engine.rerank(
        [misaligned, aligned], current_regime="carry_unwind", now=now
    )
    assert ranked[0].doc_id == "aligned"


def test_high_quality_source_outranks_low_quality_source():
    engine = InformationDecayEngine(half_life_days=180)
    now = datetime(2024, 10, 31)
    sec = _doc("sec", 10, "carry_on", "sec_edgar")
    reddit = _doc("reddit", 10, "carry_on", "reddit")
    ranked = engine.rerank([reddit, sec], current_regime="carry_on", now=now)
    assert ranked[0].doc_id == "sec"


def test_score_components_in_unit_interval():
    engine = InformationDecayEngine()
    doc = _doc("d", 60, "carry_stress", "reuters")
    scored = engine.score_document(doc, current_regime="carry_stress")
    assert 0.0 <= scored.recency_weight <= 1.0
    assert 0.0 <= scored.regime_alignment_score <= 1.0
    assert 0.0 <= scored.source_quality_score <= 1.0
    assert 0.0 <= scored.information_decay_factor <= 1.0


def test_unknown_source_falls_back_to_neutral_weight():
    engine = InformationDecayEngine()
    doc = _doc("d", 10, "carry_stress", "no_such_source")
    scored = engine.score_document(doc, current_regime="carry_stress")
    # Unknown source falls back to 0.5 source quality by default.
    assert scored.source_quality_score == 0.5


def test_half_life_controls_decay():
    fast = InformationDecayEngine(half_life_days=30)
    slow = InformationDecayEngine(half_life_days=720)
    now = datetime(2024, 10, 31)
    doc = _doc("d", 90, "carry_stress", "reuters")
    assert (
        fast.score_document(doc, "carry_stress", now=now).recency_weight
        < slow.score_document(doc, "carry_stress", now=now).recency_weight
    )


if __name__ == "__main__":
    test_recent_document_outranks_old_one_same_regime()
    test_regime_aligned_doc_outranks_misaligned_doc_same_recency()
    test_high_quality_source_outranks_low_quality_source()
    test_score_components_in_unit_interval()
    test_unknown_source_falls_back_to_neutral_weight()
    test_half_life_controls_decay()
    print("All information_decay tests passed.")

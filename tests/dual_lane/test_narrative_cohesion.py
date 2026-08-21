"""Tests for the Narrative Cohesion Engine (Engine 3)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.information_friction import NarrativeCohesionEngine


def test_identical_documents_are_perfectly_cohesive():
    engine = NarrativeCohesionEngine()
    doc = (
        "The yen weakened against the dollar today as the carry trade "
        "remained well supported by stable rates."
    )
    result = engine.score([doc, doc, doc])
    assert result.narrative_cohesion_score > 0.95
    assert result.crowd_confusion_index < 0.05


def test_divergent_documents_are_fragmented():
    engine = NarrativeCohesionEngine()
    docs = [
        "Robust earnings growth and healthy margins continue to support markets.",
        "Disorderly carry unwind threatens forced selling and credit collapse.",
        "Bitcoin mooning, weather is sunny, dogs are nice.",
    ]
    result = engine.score(docs)
    assert result.narrative_cohesion_score < 0.5
    assert result.crowd_confusion_index > 0.5


def test_panic_lexicon_is_detected():
    engine = NarrativeCohesionEngine()
    docs = [
        "Panic in the markets — meltdown across credit, contagion accelerating.",
        "Margin calls trigger forced selling and capitulation across leveraged funds.",
    ]
    result = engine.score(docs)
    assert result.panic_acceleration_score > 0.0


def test_single_doc_returns_neutral():
    engine = NarrativeCohesionEngine()
    result = engine.score(["only one document"])
    assert result.document_count == 1
    # Neutral fallback for cohesion when there's nothing to compare against.
    assert result.narrative_cohesion_score == 0.5


def test_empty_docs_return_neutral():
    engine = NarrativeCohesionEngine()
    result = engine.score(["", "  ", ""])
    assert result.document_count == 0


if __name__ == "__main__":
    test_identical_documents_are_perfectly_cohesive()
    test_divergent_documents_are_fragmented()
    test_panic_lexicon_is_detected()
    test_single_doc_returns_neutral()
    test_empty_docs_return_neutral()
    print("All narrative_cohesion tests passed.")

"""
Narrative Brain — the unstructured lane's IFLState producer.
============================================================

The Narrative half of the Two-Brain OS. It reads a text corpus (earnings
calls, filings, news, social) — plus, optionally, the structured macro
releases/yields — and runs all six Information Friction Layer engines into a
single ``IFLState``:

  Engine 1  Narrative Drift        how the institutional story is changing
  Engine 2  Executive Confidence   hedging vs conviction in the latest call
  Engine 3  Narrative Cohesion     agreement vs fragmentation across voices
  Engine 4  Contradiction          institutional vs media vs retail divergence
  Engine 5  Macro Surprise         actual-vs-consensus (structured bridge)
  Engine 6  Information Decay       regime-aware RAG re-ranking

Its output (IFLState) is the second of the two inputs the ACL fuses — the first
being the Numerical Brain's MacroState. One producer here means P3 fuses one
well-defined object, and P4's Tempo Layer can treat each engine as a gateable
step with a known cost.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Iterable

from src.information_friction import (
    DualLaneOrchestrator,
    IFLState,
    MacroRelease,
    YieldObservation,
)
from src.ingestion import UnstructuredIngestor
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)

DATA_DIR = Path("data")


def build_ifl_state(
    data_dir: str | Path = DATA_DIR,
    *,
    macro_state: dict | None = None,
    releases: Iterable[MacroRelease] = (),
    yields: Iterable[YieldObservation] = (),
    include_narrative: bool = True,
    asof_window_days: int = 14,
    now: datetime | None = None,
    corpus=None,
) -> IFLState:
    """Load the corpus and run the IFL engines into one IFLState.

    ``macro_state``/``releases``/``yields`` are optional structured inputs:
    pass them (e.g. from the Numerical Brain / snapshot) to light up the
    Macro-Surprise engine and regime-aware decay.

    ``include_narrative`` (default True) controls the TEXT engines. Set it False
    for a cheap, numbers-only read (the Tempo Layer's FAST tier): the corpus is
    not even loaded, and drift/confidence/cohesion/contradiction stay None.
    """
    text_inputs: dict = {}
    if include_narrative:
        if corpus is None:
            corpus = UnstructuredIngestor(Path(data_dir)).load_corpus(
                asof_window_days=asof_window_days
            )
        text_inputs = dict(
            drift_windows=corpus.drift_windows,
            primary_document=corpus.primary_document,
            camp_documents=corpus.camp_documents,
            same_window_documents=corpus.same_window_documents,
            retrievable_documents=corpus.retrievable_documents,
        )
    return DualLaneOrchestrator().compute(
        macro_state=macro_state,
        releases=releases,
        yields=yields,
        now=now,
        **text_inputs,
    )


if __name__ == "__main__":
    # Demo on the bundled corpus, as-of the Oct-2024 carry-unwind window.
    state = build_ifl_state(
        macro_state={"macro_regime": "carry_unwind"},
        now=datetime(2024, 10, 31),
    )
    print("\n=== Narrative Brain — IFLState (sample corpus, as-of 2024-10-31) ===")
    print(f"  current_regime              : {state.current_regime}")
    if state.drift:
        print(f"  narrative_drift_score       : {state.drift.narrative_drift_score:.3f}")
    if state.executive:
        print(f"  executive_confidence_score  : {state.executive.executive_confidence_score:.3f}")
    if state.cohesion:
        print(f"  narrative_cohesion_score    : {state.cohesion.narrative_cohesion_score:.3f}")
        print(f"  crowd_confusion_index       : {state.cohesion.crowd_confusion_index:.3f}")
    if state.contradiction:
        print(f"  narrative_divergence_score  : {state.contradiction.narrative_divergence_score:.3f}")
        print(f"  institutional_retail_gap    : {state.contradiction.institutional_retail_gap:.3f}")
    print("  --- composite ---")
    print(f"  information_friction_index  : {state.information_friction_index:.3f}")
    print(f"  narrative_stability_index   : {state.narrative_stability_index:.3f}")
    print(f"  institutional_alignment_idx : {state.institutional_alignment_index:.3f}")
    print(f"  decayed docs (reranked)     : {len(state.decayed_documents)}")

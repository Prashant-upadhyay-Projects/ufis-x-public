"""
Live UFIS (P8) — the whole system, end-to-end, on real data.
============================================================

    Numerical Brain (live FRED+yfinance regime)
  + Macro-Surprise   (live FRED releases, actual vs trailing-mean)
  + Narrative Brain  (free-RSS corpus: media / institutional / retail)
        ─► ACL fuse ─► 5-pillar Japan investment briefing

A DEEP portfolio review, so every lane runs. Degrades gracefully: any feed that
fails (rate-limit, blocked) is simply absent and its engine no-ops.

    python -m src.live      (needs FRED_API_KEY in the environment)
"""
from __future__ import annotations

from src.utils.helpers import utc_now

from datetime import datetime

from src import fusion, investment_engine, live_feeds, numerical_brain
from src.fusion import macro_state_to_dict
from src.information_friction import DualLaneOrchestrator
from src.investment_engine import InvestmentBriefing
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)


def run_live():
    """Assemble the whole system on live data and return (briefing, fusion, releases, corpus)."""
    macro = numerical_brain.build_macro_state("live")                # real regime
    releases, yields = live_feeds.live_structured()                  # real FRED releases
    corpus = live_feeds.live_corpus()                                # real RSS narrative

    ifl = DualLaneOrchestrator().compute(
        macro_state=macro_state_to_dict(macro),
        releases=releases, yields=yields,
        drift_windows=corpus.drift_windows,
        primary_document=corpus.primary_document,
        camp_documents=corpus.camp_documents,
        same_window_documents=corpus.same_window_documents,
        retrievable_documents=corpus.retrievable_documents,
        now=utc_now(),
    )
    fr = fusion.fuse(macro, ifl)
    pillars = [investment_engine.evaluate_pillar(p, fr) for p in investment_engine.PILLARS]

    ran = ["numerical_regime"]
    if releases or yields:
        ran.append("macro_surprise")
    if corpus.camp_documents:
        ran.append("narrative_friction")
    n_docs = sum(len(v) for v in corpus.camp_documents.values())

    briefing = InvestmentBriefing(
        asof=datetime.now().isoformat(timespec="seconds"),
        regime=fr.fused_regime,
        friction=round(fr.information_friction_index, 3),
        macro_stress=round(fr.macro_stress_index, 3),
        pillars=pillars,
        alerts=investment_engine.build_alerts(fr, pillars),
        tempo_plan={
            "tier": "DEEP (live portfolio review)",
            "ran": ran,
            "source": f"LIVE — FRED ({len(releases)} releases / {len(yields)} yields) "
                      f"+ free-RSS narrative ({n_docs} docs)",
        },
    )
    return briefing, fr, releases, corpus


if __name__ == "__main__":
    briefing, fr, releases, corpus = run_live()
    investment_engine._print(briefing)
    import os
    macro_src = ("live FRED + Yahoo Finance" if os.environ.get("FRED_API_KEY")
                 else "synthetic rates/VIX (no FRED key) + yfinance FX")
    print("\n  DATA PROVENANCE:")
    print(f"    regime / macro  : {macro_src}")
    print(f"    macro-surprise  : {len(releases)} live FRED releases "
          f"(macro_stress {fr.macro_stress_index:.2f})")
    print(f"    narrative       : free RSS — { {k: len(v) for k, v in corpus.camp_documents.items()} } "
          f"(friction {fr.information_friction_index:.2f})")
    for camp in ("institutional", "media"):
        docs = corpus.camp_documents.get(camp, [])
        if docs:
            print(f"      [{camp}] {docs[0][:120]}")

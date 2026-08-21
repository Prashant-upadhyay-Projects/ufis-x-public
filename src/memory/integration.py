"""
Fold the memory layer into a live briefing.

Two operations, both fail-safe: a memory fault must never take down a briefing.
The system is allowed to forget; it is not allowed to crash because it forgot.

    recall_context()  -> analogue lines to surface as alerts, plus the raw hits
    record_episode()  -> write the current run into memory for future recall
"""
from __future__ import annotations

from datetime import datetime

from src.memory.coordinates import from_briefing
from src.memory.episode import MemoryEpisode
from src.memory.store import RegimeMemory
from src.memory.tiering import consolidate
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)

CONCENTRATION_ALERT = 0.65   # above this, the "diversified" book is one bet


def _macro_dict(fusion_result) -> dict:
    ms = getattr(fusion_result, "macro_state", None)
    if ms is None:
        return {}
    return {"jpy_30d_change": getattr(ms, "jpy_30d_change", None),
            "vix": getattr(ms, "vix", None),
            "jp_10yr": getattr(ms, "jgb_10yr_yield", None),
            "rate_pressure": getattr(ms, "rate_pressure", None),
            "regime": getattr(ms, "regime", None),
            "jgb_10yr_yield": getattr(ms, "jgb_10yr_yield", None)}


def recall_context(fusion_result, regime: str, memory: RegimeMemory | None = None,
                   k: int = 2, market: str = "japan",
                   asof: str | None = None) -> tuple[list[str], list[dict]]:
    """Alert lines describing what happened last time the world looked like this.

    `asof` is the date being analysed (defaults to today). Episodes recorded
    on that same date are excluded: they are this run's own reflection, not a
    precedent, and they would otherwise take the top-k slots at match ~1.00.
    """
    try:
        memory = memory or RegimeMemory()
        # Seeding is idempotent, so this also backfills a market whose canon was
        # added after the store already existed.
        if not memory.episodes:
            memory.seed_core()
        if market != "japan":
            memory.seed_core(market)
        asof = asof or datetime.now().isoformat(timespec="seconds")
        hits = memory.recall(_macro_dict(fusion_result), regime, k=k, market=market,
                             exclude_asof_date=asof[:10])
        lines, raw = [], []
        for ep, score, parts in hits:
            label = (ep.compressed_summary or ep.summary_text())
            head = label.split(".")[0][:90]
            lines.append(f"Analogue: {head} (match {score:.2f})"
                         + (f" — last time: {ep.outcome.get('note', '')[:110]}" if ep.outcome else ""))
            raw.append({"episode_id": ep.episode_id, "regime": ep.regime,
                        "asof": ep.asof, "score": round(score, 4), **parts})
        return lines, raw
    except Exception as e:  # noqa: BLE001
        logger.warning("memory recall skipped (%s)", type(e).__name__)
        return [], []


def concentration_alert(coords: dict) -> list[str]:
    """The validated geometric warning: agreement is not diversification.

    This is the one thing the AlphaSphere programme established across two
    independent eras (H4, replicated and strengthened), so it is the one thing
    the geometry is allowed to say out loud.
    """
    cr = coords.get("concentration_risk")
    if cr is None or cr != cr:            # NaN-safe
        return []
    if cr < CONCENTRATION_ALERT:
        return []
    eb = coords.get("effective_bets")
    detail = f"{eb:.1f} effective bets" if eb == eb else coords.get("concentration_basis", "")
    return [f"[RISK] Hidden concentration {cr:.2f} — the active signals are close to "
            f"one bet ({detail}); treat the book as less diversified than it looks."]


def record_episode(briefing, fusion_result, memory: RegimeMemory | None = None,
                   coords: dict | None = None, persist: bool = True,
                   market: str = "japan") -> MemoryEpisode | None:
    """Write this run into memory. Outcome is left empty — it is not knowable yet."""
    try:
        memory = memory or RegimeMemory()
        if not memory.episodes:
            memory.seed_core()
        coords = coords if coords is not None else from_briefing(briefing, fusion_result)
        asof = getattr(briefing, "asof", datetime.now().isoformat(timespec="seconds"))
        regime = getattr(briefing, "regime", "carry_on")
        # The briefing reports in the market's own vocabulary, but episodes are
        # stored canonically: `_regime_match` scores against REGIME_ADJACENCY,
        # which only knows the canonical names. Storing "gilt_stress" would
        # score 0 against everything and quietly disable UK recall.
        if market != "japan":
            from src.markets import get_profile
            regime = get_profile(market).to_canonical(regime)
        active = [p for p in getattr(briefing, "pillars", []) if getattr(p, "active", False)]

        ep = MemoryEpisode(
            episode_id=MemoryEpisode.make_id(f"{market}|{regime}" if market != "japan" else regime,
                                             asof),
            asof=asof,
            regime=regime,
            market=market,
            macro=_macro_dict(fusion_result),
            ifl=coords.get("ifl", {}),
            posture="; ".join(a.name for a in active) or "no active pillars",
            active_pillars=[a.name for a in active],
            signals=[{"direction": s.direction, "instrument": s.instrument}
                     for a in active for s in getattr(a, "signals", [])
                     if s.direction in ("LONG", "SHORT")],
            correlational_confidence=coords.get("correlational_confidence", 0.0),
            causal_confidence=coords.get("causal_confidence", 0.0),
            conviction=coords.get("conviction", 0.0),
            concentration_risk=coords.get("concentration_risk", 0.0),
            effective_bets=coords.get("effective_bets", float("nan")),
            concentration_basis=coords.get("concentration_basis", "unknown"),
            tier="outer",
        )
        memory.write(ep)
        # Self-heals stores written before make_id became date-stable.
        memory.dedupe_by_day()
        consolidate(memory)
        if persist:
            memory.persist()
        _audit_episode(ep)
        return ep
    except Exception as e:  # noqa: BLE001
        logger.warning("memory write skipped (%s: %s)", type(e).__name__, e)
        return None


def _audit_episode(ep: MemoryEpisode) -> None:
    """Record the episode write in the governance audit log (fail-safe)."""
    try:
        from src.governance.audit_log import AuditLogger
        AuditLogger().log(
            module="memory",
            action="write_episode",
            inputs={"regime": ep.regime, "asof": ep.asof,
                    "active_pillars": ep.active_pillars},
            outputs={"episode_id": ep.episode_id, "tier": ep.tier,
                     "concentration_risk": ep.concentration_risk,
                     "effective_bets": ep.effective_bets,
                     "concentration_basis": ep.concentration_basis},
            macro_regime=ep.regime,
            macro_confidence=ep.causal_confidence,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("episode audit skipped (%s)", type(e).__name__)

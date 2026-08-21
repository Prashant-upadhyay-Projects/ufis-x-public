"""
Permanence tiers — the shells of the memory sphere.

The organising idea, in the user's own framing: some knowledge cannot be
allowed to fade because everything else stands on it (you do not get to forget
addition), while other knowledge is worth shedding precisely because it can be
re-derived cheaply from what remains (you can forget calculus and relearn it,
because arithmetic never left).

    core   permanent foundations — the crisis canon. Never evicted, never decays.
    mid    consolidated episodes — earned their place through repeated use.
    outer  recent or situational — decays, and is evicted to recipe + summary.

Movement inward is earned by usefulness (how often an episode is actually
recalled, and whether its outcome is known); movement outward is the default
drift of anything that stops being used.
"""
from __future__ import annotations

from datetime import datetime

from src.memory.episode import MemoryEpisode
from src.memory.store import RegimeMemory
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)

PROMOTE_TO_MID = 3       # recalls needed for an outer episode to consolidate
DEMOTE_AFTER_DAYS = 540  # an un-recalled mid episode drifts back outward
EVICT_AFTER_DAYS = 720   # an un-recalled outer episode collapses to its recipe


def permanence_score(ep: MemoryEpisode, now: datetime | None = None) -> float:
    """How much this episode has earned its place, in [0, 1].

    Three ingredients: how often it proves useful, whether its consequences are
    actually known, and whether it is a foundation others were rebuilt from.
    """
    if ep.tier == "core":
        return 1.0
    now = now or datetime.now()
    use = min(ep.recall_count / 6.0, 1.0)
    known = 0.25 if ep.outcome else 0.0
    try:
        age = max((now - datetime.fromisoformat(ep.asof)).days, 0)
    except (TypeError, ValueError):
        age = 0
    freshness = max(0.0, 1.0 - age / 1095.0)
    return float(min(1.0, 0.55 * use + known + 0.20 * freshness))


def consolidate(memory: RegimeMemory, now: datetime | None = None) -> dict:
    """Run the lifecycle: promote what proves useful, evict what does not.

    Core is untouchable — that is the whole point of a permanent tier.
    """
    now = now or datetime.now()
    promoted, demoted, evicted = [], [], []

    for ep in memory.episodes.values():
        if ep.tier == "core":
            continue
        try:
            idle_days = ((now - datetime.fromisoformat(ep.last_recalled)).days
                         if ep.last_recalled else
                         (now - datetime.fromisoformat(ep.asof)).days)
        except (TypeError, ValueError):
            idle_days = 0

        if ep.tier == "outer" and ep.recall_count >= PROMOTE_TO_MID:
            ep.tier = "mid"
            promoted.append(ep.episode_id)
        elif ep.tier == "mid" and idle_days > DEMOTE_AFTER_DAYS and ep.recall_count < PROMOTE_TO_MID:
            ep.tier = "outer"
            demoted.append(ep.episode_id)
        elif ep.tier == "outer" and idle_days > EVICT_AFTER_DAYS and not ep.evicted:
            # Keep the connectors (the recipe) and the summary; drop the bulk.
            if not ep.connectors:
                ep.connectors = memory._foundations_for(ep)
            ep.compress()
            evicted.append(ep.episode_id)

    result = {"promoted": promoted, "demoted": demoted, "evicted": evicted,
              "n_promoted": len(promoted), "n_demoted": len(demoted),
              "n_evicted": len(evicted)}
    if any(result[k] for k in ("promoted", "demoted", "evicted")):
        logger.info("memory consolidate: +%d promoted, %d demoted, %d evicted",
                    len(promoted), len(demoted), len(evicted))
    return result

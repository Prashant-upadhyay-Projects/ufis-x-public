"""
RegimeMemory — write, recall, consolidate, evict, reconstruct.

Composed from parts UFIS already had rather than built fresh:
  * `HISTORICAL_CASES` / `CaseLayer` (financial_ai) — the curated crisis canon,
    which becomes the permanent `core` tier.
  * `InformationDecayEngine` + `REGIME_ADJACENCY` (information_friction) — the
    regime-aware recall weighting, already tuned and tested.
  * `FinancialMemory` (rag) — persistence conventions.

Recall ranks by  macro similarity  x  regime adjacency  x  recency  x  outcome,
with one deliberate asymmetry: **core episodes do not decay**. That is the
permanence tier made operational — 2008 does not become less relevant to a
carry unwind because it happened long ago, whereas last quarter's routine
briefing does.
"""
from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

import numpy as np

from src.information_friction.information_decay import _regime_match
from src.memory.episode import MemoryEpisode
from src.utils.config import resolve_path
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)

STORE_PATH = resolve_path("data/embeddings") / "regime_memory.json"
HALF_LIFE_DAYS = 365.0

# Feature weights mirror CaseLayer._similarity: JPY moves are small numbers and
# VIX is a large one, so each dimension is scaled before distance is taken.
_SIM_FEATURES = ("jpy_30d_change", "vix", "jp_10yr", "rate_pressure")
_SIM_WEIGHTS = np.array([20.0, 1.0 / 20.0, 1.0, 1.0])


def _macro_vector(macro: dict) -> np.ndarray:
    """Pull the comparison vector out of either a case's features or a live snapshot."""
    def g(*names, default=0.0):
        for n in names:
            if macro.get(n) is not None:
                return float(macro[n])
        return default
    return np.array([
        g("jpy_30d_change", "jpy_30d_chg"),
        g("vix", default=18.0),
        g("jp_10yr", "jgb_10yr_yield", default=0.5),
        g("rate_pressure", default=0.5),
    ], dtype=float)


def macro_similarity(a: dict, b: dict) -> float:
    """1 / (1 + weighted distance) — same shape as the v4 case matcher."""
    d = (_macro_vector(a) - _macro_vector(b)) * _SIM_WEIGHTS
    return float(1.0 / (1.0 + np.linalg.norm(d)))


class RegimeMemory:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else STORE_PATH
        self.episodes: dict[str, MemoryEpisode] = {}
        self._load()

    # ------------------------------------------------------------------
    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.episodes = {e["episode_id"]: MemoryEpisode.from_dict(e)
                             for e in raw.get("episodes", [])}
        except Exception as e:  # noqa: BLE001
            logger.warning("RegimeMemory: could not load store (%s) — starting empty", e)

    def persist(self) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"updated": datetime.now().isoformat(timespec="seconds"),
                   "n_episodes": len(self.episodes),
                   "episodes": [e.to_dict() for e in self.episodes.values()]}
        self.path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        return self.path

    # ------------------------------------------------------------------
    def seed_core(self, market: str | None = None) -> int:
        """Pin the curated historical crises as the permanent foundation tier.

        `market` selects which canon to seed; the default keeps Japan's, so the
        existing store and the recall gate are unaffected. Canons can coexist —
        UK cases carry real event dates, so their episode ids never collide with
        Japan's year-dated ones.
        """
        if market is None:
            from src.financial_ai.case_layer import HISTORICAL_CASES
            cases = HISTORICAL_CASES
        else:
            from src.markets.canon import canon_for
            cases = canon_for(market)
        added = 0
        for case in cases:
            ep = MemoryEpisode.from_case(case, tier="core")
            if ep.episode_id not in self.episodes:
                self.episodes[ep.episode_id] = ep
                added += 1
        if added:
            logger.info("RegimeMemory: seeded %d core episodes", added)
        return added

    def write(self, episode: MemoryEpisode) -> MemoryEpisode:
        """Record a new episode. Live episodes start in the outermost tier and
        earn their way inward through use (see tiering.consolidate)."""
        if not episode.connectors:
            episode.connectors = self._foundations_for(episode)
        self.episodes[episode.episode_id] = episode
        return episode

    def dedupe_by_day(self) -> int:
        """Collapse non-core episodes sharing a market, regime and calendar day.

        `MemoryEpisode.make_id` is now date-stable, so repeat runs overwrite
        rather than accumulate. Stores written before that fix still hold runs
        of near-identical same-day episodes, each scoring ~1.00 against a
        current state that looks just like them and crowding real analogues out
        of the top-k. This retires the older copies, keeping the most recent
        observation of each day (it carries the latest state) and preserving
        its accumulated recall statistics.

        Core (canon) episodes are never touched. Returns the number removed.
        """
        groups: dict[tuple[str, str, str], list[MemoryEpisode]] = {}
        for ep in self.episodes.values():
            if ep.tier == "core":
                continue
            key = (getattr(ep, "market", "japan"), ep.regime, str(ep.asof)[:10])
            groups.setdefault(key, []).append(ep)

        removed = 0
        for eps in groups.values():
            if len(eps) < 2:
                continue
            eps.sort(key=lambda e: str(e.asof))
            keep, drop = eps[-1], eps[:-1]
            # Recall history belongs to the day, not to the invocation.
            keep.recall_count = max(e.recall_count for e in eps)
            for ep in drop:
                del self.episodes[ep.episode_id]
                removed += 1
        if removed:
            logger.info("RegimeMemory: retired %d duplicate same-day episodes", removed)
        return removed

    def _foundations_for(self, ep: MemoryEpisode, k: int = 2) -> list[str]:
        """The core episodes this one most resembles — its reconstruction recipe."""
        cores = [e for e in self.episodes.values() if e.tier == "core"]
        if not cores:
            return []
        scored = sorted(cores, key=lambda c: -(macro_similarity(ep.macro, c.macro)
                                               * _regime_match(c.regime, ep.regime)))
        return [c.episode_id for c in scored[:k]]

    # ------------------------------------------------------------------
    def _recency(self, ep: MemoryEpisode, now: datetime) -> float:
        """Core memories are permanent; everything else fades."""
        if ep.tier == "core":
            return 1.0
        try:
            age = max((now - datetime.fromisoformat(ep.asof)).days, 0)
        except (TypeError, ValueError):
            return 0.5
        return math.exp(-math.log(2.0) / HALF_LIFE_DAYS * age)

    def recall(self, macro: dict, regime: str, k: int = 3,
               now: datetime | None = None, exclude: str | None = None,
               market: str | None = None,
               exclude_asof_date: str | None = None,
               ) -> list[tuple[MemoryEpisode, float, dict]]:
        """Return the k most relevant past episodes, with score breakdowns.

        score = macro similarity x regime adjacency x recency x outcome bonus

        `market` restricts recall to one market's episodes. Without it a UK
        briefing is answered with Japanese analogues, which is worse than no
        analogue: it is a confident answer to a question about another country.

        `exclude_asof_date` (YYYY-MM-DD) drops episodes recorded on the day
        being analysed. An episode of today is not an analogue *for* today —
        it is the same state reflected back at match ~1.00, and it occupies a
        top-k slot that a real historical analogue should hold.
        """
        now = now or datetime.now()
        ranked = []
        for ep in self.episodes.values():
            if exclude and ep.episode_id == exclude:
                continue
            if exclude_asof_date and str(ep.asof)[:10] == exclude_asof_date:
                continue
            if market and getattr(ep, "market", "japan") != market:
                continue
            sim = macro_similarity(macro, ep.macro)
            align = _regime_match(ep.regime, regime)
            rec = self._recency(ep, now)
            # An episode whose outcome is known is worth more than a bare state.
            bonus = 1.15 if ep.outcome else 1.0
            score = sim * align * rec * bonus
            ranked.append((ep, score, {"similarity": round(sim, 4),
                                       "regime_alignment": round(align, 3),
                                       "recency": round(rec, 3),
                                       "outcome_known": bool(ep.outcome)}))
        ranked.sort(key=lambda t: -t[1])
        top = ranked[:k]
        for ep, _, _ in top:
            ep.recall_count += 1
            ep.last_recalled = now.isoformat(timespec="seconds")
        return top

    # ------------------------------------------------------------------
    def reconstruct(self, episode_id: str) -> str:
        """Rebuild a usable account of an evicted episode from its recipe.

        The full detail is gone; the connectors to its foundations are not. This
        is the calculus-from-arithmetic move: re-derive rather than retain.
        """
        ep = self.episodes.get(episode_id)
        if ep is None:
            return f"[no episode {episode_id}]"
        parts = [ep.compressed_summary or ep.summary_text()]
        for cid in ep.connectors:
            found = self.episodes.get(cid)
            if found:
                parts.append(f"Reconstructed via {found.regime} foundation: "
                             f"{(found.compressed_summary or found.summary_text())[:220]}")
        return "\n".join(parts)

    def stats(self) -> dict:
        by_tier: dict[str, int] = {}
        for e in self.episodes.values():
            by_tier[e.tier] = by_tier.get(e.tier, 0) + 1
        return {"n_episodes": len(self.episodes),
                "by_tier": by_tier,
                "n_evicted": sum(1 for e in self.episodes.values() if e.evicted),
                "n_with_outcome": sum(1 for e in self.episodes.values() if e.outcome)}

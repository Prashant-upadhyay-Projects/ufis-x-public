"""
The unit of memory: a regime episode.

An episode binds three things that are usually kept apart — what the world
looked like, what the system decided, and what actually happened. Only when all
three live in one record can the system learn from its own history rather than
merely logging it.

Geometric fields follow the AlphaSphere coordinate scheme:
    longitude  correlational_confidence   breadth of independent agreement
    latitude   causal_confidence          mechanistic corroboration
    size       conviction                 signal strength x participation
    RISK       concentration_risk         hidden concentration (validated, H4)
    shell      tier                       permanence: core / mid / outer
"""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

TIERS = ("core", "mid", "outer")


@dataclass
class MemoryEpisode:
    episode_id: str
    asof: str
    regime: str
    # Which market this episode belongs to. Defaults to japan so every already
    # persisted episode — all of which were Japan runs — loads correctly.
    market: str = "japan"

    # --- world snapshot -----------------------------------------------------
    macro: dict[str, Any] = field(default_factory=dict)
    ifl: dict[str, float] = field(default_factory=dict)

    # --- the decision taken -------------------------------------------------
    posture: str = ""
    active_pillars: list[str] = field(default_factory=list)
    signals: list[dict] = field(default_factory=list)

    # --- geometric coordinates ---------------------------------------------
    correlational_confidence: float = 0.0
    causal_confidence: float = 0.0
    conviction: float = 0.0
    concentration_risk: float = 0.0      # the validated geometric contribution
    effective_bets: float = 0.0
    concentration_basis: str = "unknown"  # how it was computed (provenance)

    # --- memory lifecycle ---------------------------------------------------
    tier: str = "outer"
    recall_count: int = 0
    last_recalled: str | None = None
    connectors: list[str] = field(default_factory=list)   # the reconstruction recipe
    compressed_summary: str | None = None
    evicted: bool = False

    # --- what actually happened (filled later) ------------------------------
    outcome: dict[str, Any] | None = None

    # ------------------------------------------------------------------
    @staticmethod
    def make_id(regime: str, asof: str) -> str:
        """Identity of an episode: one market-regime observation on one DAY.

        The hash is taken over the calendar date, not the full timestamp.
        An episode records what the world looked like on a given day; running
        the briefing three times that afternoon is the same observation seen
        three times, not three pieces of evidence. Hashing a second-resolution
        asof minted a fresh episode per invocation, and because every one of
        them carried the current macro state they all scored ~1.00 against
        today and pushed the genuine crisis analogues out of the top-k.

        Date-stable ids make the repeat write idempotent: it overwrites the
        day's episode with the latest state instead of accumulating near
        duplicates. Canon episodes already carry date-only asof values, so
        their ids are unchanged by this.
        """
        day = asof[:10]
        h = hashlib.sha1(f"{regime}|{day}".encode()).hexdigest()[:8]
        return f"ep_{day.replace('-', '')}_{regime}_{h}"

    def summary_text(self) -> str:
        """The text that gets embedded for semantic recall, and that survives
        eviction as the compressed record."""
        if self.compressed_summary:
            return self.compressed_summary
        parts = [f"{self.regime} regime as of {self.asof[:10]}.",
                 f"Posture: {self.posture}." if self.posture else "",
                 f"Active pillars: {', '.join(self.active_pillars)}." if self.active_pillars else "",
                 f"Friction {self.ifl.get('friction', 0):.2f}, "
                 f"macro stress {self.ifl.get('macro_stress', 0):.2f}.",
                 f"Concentration risk {self.concentration_risk:.2f} "
                 f"({self.effective_bets:.1f} effective bets).",
                 ]
        if self.outcome:
            parts.append(f"Outcome: {self.outcome.get('note', '')}")
        return " ".join(p for p in parts if p)

    def compress(self) -> None:
        """Collapse to the recipe + summary. Keeps the connectors — the pointer
        back to the foundations this episode can be rebuilt from — and discards
        the bulky detail. Forget the theorem, keep the axioms."""
        self.compressed_summary = self.summary_text()
        self.signals = []
        self.macro = {k: self.macro[k] for k in ("regime", "vix", "jgb_10yr_yield")
                      if k in self.macro}
        self.evicted = True

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "MemoryEpisode":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})

    @classmethod
    def from_case(cls, case, tier: str = "core") -> "MemoryEpisode":
        """Build a permanent-tier episode from a v4 curated HistoricalCase.

        These are the foundations: the crises every later episode is measured
        against. They are pinned to `core` and never evicted.
        """
        asof = getattr(case, "asof", None) or f"{case.year}-01-01"
        if len(asof) == 10:
            asof = f"{asof}T00:00:00"
        ep = cls(
            episode_id=cls.make_id(case.regime, asof),
            asof=asof,
            regime=case.regime,
            macro=dict(case.macro_features),
            posture=case.summary,
            tier=tier,
            market=getattr(case, "market", "japan"),
        )
        ep.compressed_summary = (
            f"{case.name} ({case.year}) — {case.regime}. {case.summary} "
            f"Outcomes: {'; '.join(case.outcomes)}"
        )
        ep.outcome = {"note": "; ".join(case.outcomes), "source": "curated_case"}
        return ep


def new_episode_id(regime: str, when: datetime | None = None) -> str:
    return MemoryEpisode.make_id(regime, (when or datetime.now()).isoformat(timespec="seconds"))

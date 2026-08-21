"""
Tempo Layer — the executive function of the Two-Brain OS  (v6 capstone).
========================================================================

Wraps the whole fusion pipeline and decides, per decision, *how much to think*:
which lanes fire, how deep, and how fast — scaled to the STAKES and the
TIME-SENSITIVITY of the request.

    request(stakes × time) ─► classify TIER ─► run lanes CHEAP-first within budget
        ─► escalate to the expensive tier only if it pays off
        ─► anytime cutoff (best-so-far) ─► mindful-ask on consequential skips
        ─► log the execution plan (ran / skipped / why / budget)

Tiered-cascade-first (per the locked decision): lane costs are an explicit model
here, and the recorded plan is exactly the data a later Value-of-Information
upgrade would learn its value/cost estimates from.

Lanes (the unit of work the Tempo decides to run or skip):
  numerical_regime   TIER 0  ~free   Numerical Brain → MacroState (always)
  macro_surprise     TIER 0  ~free   structured actual-vs-consensus (if releases)
  narrative_friction TIER 1  cheap   the 4 IFL text engines + decay (STANDARD+)
  finbert_llm_deepen TIER 2  costly   FinBERT / LLM deepening (DEEP or escalation)

NOTE: finbert_llm_deepen's *execution* is a deferred hook — those engines aren't
wired into the fusion yet (that's later). The Tempo *decision* to run/skip it is
real and is what this layer is about.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime

from src import fusion, narrative_brain, numerical_brain
from src.fusion import FusionResult, macro_state_to_dict
from src.markets import get_profile
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Lane costs — MEASURED, and split by what actually drives them.
#
# The original model was a single compute-flavoured number per lane, and
# profiling (2026-07-31, `tools/profile_run.py`) showed it wrong by up to
# 1,440x on the live path:
#
#     lane                modelled   measured(live)   error
#     numerical_regime        2 ms         1,130 ms    565x
#     macro_surprise          2 ms         2,881 ms  1,440x
#     narrative_friction     25 ms            26 ms     ok
#
# The diagnosis was not miscalibration but category error: it modelled
# COMPUTATION while live lane cost is dominated by NETWORK I/O. That inverted
# the cost hierarchy — Tempo treated the two network-bound lanes as "~free"
# TIER 0 and gated the cheapest step in the system as its expensive tier.
#
# So cost is now modelled as compute + I/O, where I/O depends on the data mode
# and whether the on-disk cache is warm. Numbers below are measured; see
# docs/PERFORMANCE.md.
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class LaneCost:
    compute_ms: float      # CPU work — stable across modes
    io_cold_ms: float      # network fetch, cache miss
    io_warm_ms: float = 0.0   # cache hit
    cacheable: bool = True    # False = goes to the network on EVERY live call

    def estimate(self, mode: str, warm: bool) -> float:
        """Expected cost for this lane under the given data mode/cache state.

        Snapshot mode reads from disk, so it pays compute plus the warm figure
        and never the network. In live mode an uncacheable lane always pays the
        cold cost — a warm parquet cache does nothing for a feed that never
        consults it.
        """
        if mode != "live":
            return self.compute_ms + self.io_warm_ms
        if not self.cacheable:
            return self.compute_ms + self.io_cold_ms
        return self.compute_ms + (self.io_warm_ms if warm else self.io_cold_ms)


# Which lanes actually consult the on-disk cache matters as much as the numbers.
# `numerical_regime` goes through fetch_fred_series / fetch_market_data, which
# cache to parquet. `macro_surprise` (live_feeds.live_structured) calls the FRED
# API directly and `narrative_friction` pulls RSS — neither caches, so both pay
# full network cost on every live run. Treating them as cacheable made a 150 ms
# budget look feasible while the run actually cost 3.5 s.
LANE_COSTS: dict[str, LaneCost] = {
    "numerical_regime":   LaneCost(compute_ms=30.0, io_cold_ms=1130.0, io_warm_ms=5.0,
                                   cacheable=True),
    "macro_surprise":     LaneCost(compute_ms=0.5, io_cold_ms=2880.0, cacheable=False),
    "narrative_friction": LaneCost(compute_ms=160.0, io_cold_ms=1320.0, cacheable=False),
    # Deferred execution hook: the cascade's DECISION to run it is real, the
    # execution is not wired. Cost is what it would cost, flagged as an estimate.
    "finbert_llm_deepen": LaneCost(compute_ms=400.0, io_cold_ms=0.0),
}

#: Deprecated. Retained so existing imports keep working; prefer LANE_COSTS.
LANE_COST_MS: dict[str, float] = {k: v.compute_ms for k, v in LANE_COSTS.items()}


def estimate_lane_ms(lane: str, mode: str = "live", warm: bool = False) -> float:
    cost = LANE_COSTS.get(lane)
    return cost.estimate(mode, warm) if cost else 0.0


def _cache_is_warm(mode: str, max_age_hours: float = 12.0) -> bool:
    """Whether the on-disk price cache is fresh enough to avoid the network.

    A warm cache turns a ~2.9 s lane into a sub-millisecond one, so treating
    cold and warm as the same cost is most of what made the old model wrong.
    """
    if mode != "live":
        return True
    try:
        from src.utils.config import resolve_path
        cache = resolve_path("data/raw")
        newest = max((p.stat().st_mtime for p in cache.rglob("*.parquet")), default=None)
        if newest is None:
            return False
        return (time.time() - newest) < max_age_hours * 3600
    except Exception:  # noqa: BLE001 — cost estimation must never break a run
        return False


BORDERLINE = 0.05            # within 5% of a decision threshold = "near the boundary"
NARRATIVE_STAKES_FLOOR = 100_000      # below this, skipping narrative needs no flag
ESCALATE_STAKES_FLOOR = 250_000       # min stakes to escalate to the expensive tier


# ---------------------------------------------------------------------------
@dataclass
class DecisionRequest:
    kind: str                 # "retail_options_trade" | "credit" | "pe_deal" | ...
    stakes_gbp: float         # notional / materiality
    time_budget_ms: float     # latency budget; small = urgent
    pd_score: float | None = None   # the decision score, if applicable
    mode: str = "snapshot"          # Numerical Brain mode
    now: datetime | None = None
    market: str = "japan"           # which MarketProfile to decide for


@dataclass
class Tier:
    name: str                 # FAST | STANDARD | DEEP
    run_narrative: bool
    allow_expensive: bool


def classify(req: DecisionRequest) -> Tier:
    """Map stakes × time-sensitivity onto an execution tier."""
    if req.time_budget_ms <= 250:
        # Urgent: a slightly-worse-but-timely answer beats the optimal-but-late one.
        return Tier("FAST", run_narrative=False, allow_expensive=False)
    if req.stakes_gbp >= 1_000_000 and req.time_budget_ms >= 3000:
        return Tier("DEEP", run_narrative=True, allow_expensive=True)
    return Tier("STANDARD", run_narrative=True, allow_expensive=False)


@dataclass
class TempoPlan:
    tier: str
    budget_ms: float
    mode: str = "live"
    warm_cache: bool = False
    ran: list[str] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)   # {"lane", "reason"}
    spent_ms: float = 0.0                                # ESTIMATED, for gating
    measured_ms: dict[str, float] = field(default_factory=dict)
    estimated_ms: dict[str, float] = field(default_factory=dict)
    escalated: bool = False
    feasible: bool = True
    asks: list[str] = field(default_factory=list)        # mindful flags / questions

    @property
    def budget_left(self) -> float:
        return self.budget_ms - self.spent_ms

    def estimate(self, lane: str) -> float:
        return estimate_lane_ms(lane, self.mode, self.warm_cache)

    def _run(self, lane: str) -> None:
        """Book a lane against the budget using its estimate. Gating decisions
        must use estimates — the actual cost is only known afterwards."""
        est = self.estimate(lane)
        self.ran.append(lane)
        self.estimated_ms[lane] = round(est, 1)
        self.spent_ms += est

    def _record(self, lane: str, actual_ms: float) -> None:
        """Record what the lane really cost. This is the data a Value-of-
        Information layer would learn from, and the reason the model can no
        longer drift silently away from reality."""
        self.measured_ms[lane] = round(actual_ms, 1)

    def _skip(self, lane: str, reason: str) -> None:
        self.skipped.append({"lane": lane, "reason": reason})

    @property
    def measured_total_ms(self) -> float:
        return sum(self.measured_ms.values())

    def to_dict(self) -> dict:
        total = self.measured_total_ms
        drift = (round(total / self.spent_ms, 2)
                 if self.spent_ms > 0 and total > 0 else None)
        return {
            "tier": self.tier,
            "mode": self.mode,
            "warm_cache": self.warm_cache,
            "budget_ms": self.budget_ms,
            "spent_ms": round(self.spent_ms, 1),          # estimated
            "measured_ms_total": round(total, 1),
            "estimate_vs_measured_ratio": drift,
            "per_lane_estimated_ms": self.estimated_ms,
            "per_lane_measured_ms": self.measured_ms,
            "ran": self.ran,
            "skipped": self.skipped,
            "escalated": self.escalated,
            "budget_feasible": self.feasible,
            "asks": self.asks,
        }


@dataclass
class TempoDecision:
    request: DecisionRequest
    plan: TempoPlan
    fusion: FusionResult
    action: str | None

    def to_dict(self) -> dict:
        return {
            "kind": self.request.kind,
            "stakes_gbp": self.request.stakes_gbp,
            "time_budget_ms": self.request.time_budget_ms,
            "fused_regime": self.fusion.fused_regime,
            "action": self.action,
            "tempo_plan": self.plan.to_dict(),
        }


# ---------------------------------------------------------------------------
def run(req: DecisionRequest) -> TempoDecision:
    """Execute a decision under Tempo governance."""
    tier = classify(req)
    warm = _cache_is_warm(req.mode)
    plan = TempoPlan(tier=tier.name, budget_ms=req.time_budget_ms,
                     mode=req.mode, warm_cache=warm)

    # ---- Lane 1: numerical regime (TIER 0, always) ----
    plan._run("numerical_regime")
    t0 = time.perf_counter()
    macro_state = numerical_brain.build_macro_state(req.mode, market=req.market)
    plan._record("numerical_regime", (time.perf_counter() - t0) * 1000.0)

    # Structured inputs + clock depend on mode: live pulls real FRED feeds (empty
    # without a key); snapshot replays the bundled Aug-2024 episode at its own clock.
    t0 = time.perf_counter()
    if req.mode == "live":
        from src import live_feeds
        releases, yields = live_feeds.live_structured()
        asof = req.now or datetime.now()
    else:
        releases, yields = fusion._load_snapshot_structured()
        asof = req.now or datetime(2024, 10, 31)
    structured_ms = (time.perf_counter() - t0) * 1000.0

    # ---- Lane 2: macro surprise (TIER 0, if structured releases exist) ----
    if releases or yields:
        plan._run("macro_surprise")
        plan._record("macro_surprise", structured_ms)
    else:
        plan._skip("macro_surprise", "no structured releases available")

    # ---- Feasibility ----
    # Checked against the TIER-0 lanes actually booked, not a predicted floor:
    # those lanes are unconditional, so if they alone exceed the budget then no
    # gating decision downstream can rescue it. Saying so is more useful than
    # silently overrunning by seconds — which is precisely what the old
    # compute-only model did (it estimated 4ms for lanes costing ~4,000ms).
    if plan.spent_ms > plan.budget_ms:
        plan.feasible = False
        plan.asks.append(
            f"Budget {plan.budget_ms:.0f}ms cannot be met: the mandatory lanes "
            f"({', '.join(plan.ran)}) are estimated at {plan.spent_ms:.0f}ms in "
            f"{req.mode} mode with a {'warm' if warm else 'cold'} cache. Proceeding "
            f"and reporting the true cost — consider snapshot mode or a warm cache "
            f"for genuinely latency-bound decisions."
        )

    # ---- Lane 3: narrative friction (TIER 1, STANDARD+) ----
    run_narrative = tier.run_narrative
    skip_reason: str | None = None
    narrative_est = plan.estimate("narrative_friction")
    if not tier.run_narrative:
        skip_reason = f"{tier.name} tier — narrative deferred for latency"
    elif plan.spent_ms + narrative_est > plan.budget_ms:
        run_narrative = False
        skip_reason = (
            f"insufficient budget ({plan.budget_left:.0f}ms left < "
            f"{narrative_est:.0f}ms)"
        )
    if skip_reason:
        plan._skip("narrative_friction", skip_reason)
        # Mindful: a high-stakes decision skipping the narrative read — for ANY
        # reason — is worth surfacing rather than silently cutting the corner.
        if req.stakes_gbp >= NARRATIVE_STAKES_FLOOR:
            plan.asks.append(
                f"Stakes £{req.stakes_gbp:,.0f} but narrative skipped ({skip_reason}) — "
                f"confirm the fast path is acceptable?"
            )
    if run_narrative:
        plan._run("narrative_friction")

    # Live mode reads a real free-RSS corpus; snapshot uses the bundled sample corpus.
    t0 = time.perf_counter()
    live_corpus = None
    if req.mode == "live" and run_narrative:
        from src import live_feeds
        live_corpus = live_feeds.live_corpus()

    ifl_state = narrative_brain.build_ifl_state(
        macro_state=macro_state_to_dict(macro_state),
        releases=releases,
        yields=yields,
        include_narrative=run_narrative,
        now=asof,
        corpus=live_corpus,
    )
    if run_narrative:
        plan._record("narrative_friction", (time.perf_counter() - t0) * 1000.0)

    # ---- Preliminary fusion ----
    profile = get_profile(req.market) if req.market else None
    result = fusion.fuse(macro_state, ifl_state, profile=profile, mode=req.mode)

    # ---- Lane 4: expensive deepen (TIER 2/3, DEEP or escalation) ----
    want_expensive = tier.allow_expensive
    if not want_expensive and req.pd_score is not None:
        adj = result.adjustments
        approve = fusion.BASE_APPROVE * (1.0 - adj.threshold_tightening)
        review = fusion.BASE_REVIEW * (1.0 - adj.threshold_tightening)
        near_boundary = min(abs(req.pd_score - approve), abs(req.pd_score - review)) <= BORDERLINE
        if near_boundary and req.stakes_gbp >= ESCALATE_STAKES_FLOOR and \
                plan.budget_left >= plan.estimate("finbert_llm_deepen"):
            want_expensive = True
            plan.escalated = True

    if want_expensive:
        if plan.budget_left >= plan.estimate("finbert_llm_deepen"):
            plan._run("finbert_llm_deepen")  # deferred exec hook — see module docstring
        else:
            plan._skip("finbert_llm_deepen", "anytime cutoff — budget exhausted")
            if req.stakes_gbp >= 1_000_000:
                plan.asks.append(
                    "High-stakes decision hit the anytime cutoff before the expensive "
                    "tier — extend the budget for a deeper read?"
                )
    else:
        plan._skip("finbert_llm_deepen", f"{tier.name}: expensive tier not warranted")

    action = (
        fusion.banking_decision(req.pd_score, result.adjustments)
        if req.pd_score is not None else None
    )
    return TempoDecision(request=req, plan=plan, fusion=result, action=action)


# ---------------------------------------------------------------------------
def _print(td: TempoDecision) -> None:
    r, p = td.request, td.plan
    print(f"\n──────── {r.kind}  (£{r.stakes_gbp:,.0f}, budget {r.time_budget_ms:.0f}ms) ────────")
    print(f"  TIER            : {p.tier}")
    print(f"  ran             : {', '.join(p.ran)}")
    for s in p.skipped:
        print(f"  skipped         : {s['lane']:<20} — {s['reason']}")
    print(f"  budget (est)    : {p.spent_ms:.0f} / {p.budget_ms:.0f} ms"
          f"{'   (ESCALATED)' if p.escalated else ''}"
          f"{'   (BUDGET INFEASIBLE)' if not p.feasible else ''}")
    if p.measured_ms:
        print(f"  measured        : {p.measured_total_ms:.0f} ms  "
              + "  ".join(f"{k}={v:.0f}ms" for k, v in p.measured_ms.items()))
    print(f"  fused regime    : {td.fusion.fused_regime}   "
          f"(friction {td.fusion.information_friction_index:.2f})")
    print(f"  ACL tightening  : {td.fusion.adjustments.threshold_tightening:+.3f}   "
          f"action: {td.action}")
    for a in p.asks:
        print(f"  ⚠ MINDFUL ASK   : {a}")


if __name__ == "__main__":
    scenarios = [
        DecisionRequest("retail_options_trade", stakes_gbp=100, time_budget_ms=150,
                        pd_score=0.28, mode="snapshot"),
        DecisionRequest("credit_review (borderline)", stakes_gbp=300_000, time_budget_ms=2000,
                        pd_score=0.28, mode="snapshot"),
        DecisionRequest("pe_deal", stakes_gbp=100_000_000, time_budget_ms=60_000,
                        pd_score=0.28, mode="snapshot"),
        # Demonstrates the feasibility check: a 150ms budget cannot cover even the
        # mandatory numerical lane on a cold live path, and Tempo now says so.
        DecisionRequest("pe_deal (URGENT, live)", stakes_gbp=100_000_000, time_budget_ms=150,
                        pd_score=0.28, mode="live"),
    ]
    print("================ TEMPO LAYER — same system, different tempo ================")
    for req in scenarios:
        _print(run(req))

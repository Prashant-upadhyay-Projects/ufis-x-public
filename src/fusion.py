"""
Fusion — where the two brains meet.
===================================

The ACL is the single point of fusion in the Two-Brain OS:

    Numerical Brain ─► MacroState ─┐
                                   ├─► (narrative-aware nudge) ─► ACL.derive ─► ACLAdjustments ─► Decision
    Narrative Brain ─► IFLState  ─┘

This module owns the central, testable contract:
    fuse(MacroState, IFLState) -> ACLAdjustments + Decision

It also reconciles the two macro representations: the v4 MacroEngine emits a
pydantic ``MacroState`` (``.regime``), while the ACL / IFL orchestrator consume a
plain dict (``macro_regime``). ``macro_state_to_dict`` bridges them.

The "narrative-aware nudge" implements the v5 insight: the regime itself should
react to narrative friction, not just the numbers. High friction or strong
institutional-vs-retail divergence can escalate the regime by one step — but
never *into* fiscal_crisis, which requires the fiscal/JGB numerical trigger from
the Numerical Brain.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from src import narrative_brain, numerical_brain
from src.acl import ACLAdjustments, AdaptiveContextLayer
from src.information_friction import IFLState, MacroRelease, YieldObservation
from src.utils.logging_setup import get_logger
from src.utils.schemas import MacroState

logger = get_logger(__name__)

SNAPSHOT_PATH = Path("data/trial_snapshot/snapshot.json")

# Severity ladder. Narrative can escalate up to carry_unwind; fiscal_crisis is
# reserved for the fiscal/JGB numerical trigger.
REGIME_LADDER = ["carry_on", "carry_stress", "carry_unwind", "fiscal_crisis"]
NUDGE_CEILING = "carry_unwind"

# Base banking decision thresholds (mirror configs/config.yaml :: banking).
BASE_APPROVE = 0.30
BASE_REVIEW = 0.60


# ---------------------------------------------------------------------------
# Representation bridge
# ---------------------------------------------------------------------------
def macro_state_to_dict(ms: MacroState) -> dict:
    """v4 MacroState (object, ``.regime``) -> the dict the ACL/IFL consume."""
    return {
        "macro_regime": ms.regime,
        "regime_confidence": ms.confidence,
        "volatility_state": ms.volatility_state,
        "liquidity_stress": ms.liquidity_stress,
        "rate_pressure": ms.rate_pressure,
        "currency_stress": ms.currency_stress,
        "risk_appetite": ms.risk_appetite,
        # 0..1 composite stress proxy for downstream consumers that want a scalar
        "carry_stress_score": round(1.0 - ms.risk_appetite, 4),
        "rate_differential_bps": ms.rate_differential_bps,
        "jpy_30d_change": ms.jpy_30d_change,
        "jgb_10yr_yield": ms.jgb_10yr_yield,
        "vix": ms.vix,
    }


# ---------------------------------------------------------------------------
# Narrative-aware regime nudge (v5 insight)
# ---------------------------------------------------------------------------
def narrative_nudge(
    macro_dict: dict, ifl: IFLState, *, threshold: float = 0.60
) -> tuple[dict, list[str]]:
    """Escalate the regime by one step under high narrative pressure.

    pressure = max(information_friction_index, 1 - institutional_alignment_index).
    Only carry_on / carry_stress can be nudged, and never beyond carry_unwind.
    Returns (possibly-updated dict, human-readable notes).
    """
    regime = macro_dict.get("macro_regime", "carry_on")
    friction = ifl.information_friction_index
    divergence = 1.0 - ifl.institutional_alignment_index
    pressure = max(friction, divergence)

    out = dict(macro_dict)
    can_nudge = regime in ("carry_on", "carry_stress")
    if pressure >= threshold and can_nudge:
        nudged = REGIME_LADDER[REGIME_LADDER.index(regime) + 1]
        # Respect the ceiling (carry_stress -> carry_unwind is the max).
        if REGIME_LADDER.index(nudged) > REGIME_LADDER.index(NUDGE_CEILING):
            nudged = NUDGE_CEILING
        out["macro_regime"] = nudged
        out["narrative_nudged_from"] = regime
        notes = [
            f"Narrative-aware nudge: {regime} -> {nudged} "
            f"(pressure {pressure:.2f} = max(friction {friction:.2f}, "
            f"divergence {divergence:.2f}) >= {threshold:.2f})"
        ]
    else:
        why = "already elevated" if not can_nudge else f"pressure {pressure:.2f} < {threshold:.2f}"
        notes = [f"No narrative nudge ({why})"]
    return out, notes


# ---------------------------------------------------------------------------
# Decision
# ---------------------------------------------------------------------------
def banking_decision(pd_score: float, adj: ACLAdjustments) -> str:
    """Apply ACL threshold tightening to a borrower PD -> APPROVE/REVIEW/REJECT."""
    approve = BASE_APPROVE * (1.0 - adj.threshold_tightening)
    review = BASE_REVIEW * (1.0 - adj.threshold_tightening)
    if pd_score <= approve:
        return "APPROVE"
    if pd_score <= review:
        return "REVIEW"
    return "REJECT"


@dataclass
class FusionResult:
    numerical_regime: str
    fused_regime: str
    information_friction_index: float
    institutional_alignment_index: float
    macro_stress_index: float
    adjustments: ACLAdjustments
    nudge_notes: list[str]
    decisions: dict[float, str] = field(default_factory=dict)
    macro_state: MacroState | None = None
    ifl_state: IFLState | None = None
    contagion: object | None = None      # ContagionRead, when a profile is given

    def to_dict(self) -> dict:
        return {
            "numerical_regime": self.numerical_regime,
            "fused_regime": self.fused_regime,
            **({"contagion": self.contagion.to_dict()} if self.contagion is not None else {}),
            "information_friction_index": round(self.information_friction_index, 4),
            "institutional_alignment_index": round(self.institutional_alignment_index, 4),
            "macro_stress_index": round(self.macro_stress_index, 4),
            "adjustments": self.adjustments.to_dict(),
            "nudge_notes": self.nudge_notes,
            "decisions": {str(k): v for k, v in self.decisions.items()},
        }


def fuse(
    macro_state: MacroState,
    ifl_state: IFLState,
    *,
    apply_nudge: bool = True,
    pd_grid: tuple[float, ...] = (0.22, 0.28, 0.40, 0.55, 0.72),
    profile=None,
    mode: str = "live",
) -> FusionResult:
    """The central contract: (MacroState, IFLState) -> ACLAdjustments + Decision.

    `profile` enables cross-market contagion for markets that declare a source
    (currently UK <- Japan), and only when `market.contagion_enabled` is set.
    Without it this behaves exactly as before.
    """
    macro_dict = macro_state_to_dict(macro_state)
    numerical_regime = macro_dict["macro_regime"]

    if apply_nudge:
        macro_dict, nudge_notes = narrative_nudge(macro_dict, ifl_state)
    else:
        nudge_notes = ["nudge disabled"]

    # Contagion runs AFTER narrative and is capped against `numerical_regime`,
    # so the two together still move the regime at most one step.
    contagion_read = None
    if profile is not None:
        from src.markets.contagion import contagion_nudge
        macro_dict, contagion_read = contagion_nudge(
            macro_dict, profile, numerical_regime=numerical_regime, mode=mode)
        if contagion_read.enabled:
            nudge_notes.extend(contagion_read.notes)

    fused_regime = macro_dict["macro_regime"]

    adj = AdaptiveContextLayer().derive(macro_state=macro_dict, ifl_state=ifl_state)
    decisions = {pd: banking_decision(pd, adj) for pd in pd_grid}

    return FusionResult(
        numerical_regime=numerical_regime,
        fused_regime=fused_regime,
        information_friction_index=ifl_state.information_friction_index,
        institutional_alignment_index=ifl_state.institutional_alignment_index,
        macro_stress_index=ifl_state.macro_stress_index,
        adjustments=adj,
        nudge_notes=nudge_notes,
        decisions=decisions,
        macro_state=macro_state,
        ifl_state=ifl_state,
        contagion=contagion_read,
    )


# ---------------------------------------------------------------------------
# Full pipeline
# ---------------------------------------------------------------------------
def _load_snapshot_structured(path: Path = SNAPSHOT_PATH):
    snap = json.loads(Path(path).read_text(encoding="utf-8"))
    releases = [MacroRelease(**r) for r in snap.get("releases", [])]
    yields = [YieldObservation(**y) for y in snap.get("yields", [])]
    return releases, yields


def run(mode: str = "snapshot", *, now: datetime | None = None) -> FusionResult:
    """Build both brains, fuse, decide — the end-to-end Two-Brain pipeline."""
    macro_state = numerical_brain.build_macro_state(mode)
    releases, yields = _load_snapshot_structured()
    ifl_state = narrative_brain.build_ifl_state(
        macro_state=macro_state_to_dict(macro_state),
        releases=releases,
        yields=yields,
        now=now or datetime(2024, 10, 31),
    )
    return fuse(macro_state, ifl_state)


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------
def _print_result(title: str, res: FusionResult) -> None:
    print(f"\n================ {title} ================")
    arrow = (
        f"{res.numerical_regime}  ->  {res.fused_regime}"
        if res.numerical_regime != res.fused_regime
        else res.numerical_regime
    )
    print(f"  regime (numerical -> fused) : {arrow}")
    print(f"  IFL friction / alignment    : {res.information_friction_index:.3f} / "
          f"{res.institutional_alignment_index:.3f}")
    print(f"  macro_stress_index          : {res.macro_stress_index:.3f}")
    print(f"  nudge                       : {res.nudge_notes[0]}")
    a = res.adjustments
    print(f"  ACL threshold_tightening    : {a.threshold_tightening:+.3f}")
    print(f"  ACL confidence_multiplier   : {a.confidence_multiplier:.3f}")
    print(f"  ACL retail_signal_weight    : {a.retail_signal_weight:.3f}")
    print(f"  ACL macro_surprise_alert    : {a.macro_surprise_alert}")
    print("  rationale:")
    for line in a.rationale:
        print(f"    - {line}")
    print("  banking decisions (PD -> action):")
    for pd, action in res.decisions.items():
        print(f"    PD={pd:.2f} -> {action}")


if __name__ == "__main__":
    # 1. Real fusion on the Aug/Oct-2024 carry-unwind episode.
    macro = numerical_brain.build_macro_state("snapshot")
    releases, yields = _load_snapshot_structured()
    ifl = narrative_brain.build_ifl_state(
        macro_state=macro_state_to_dict(macro),
        releases=releases,
        yields=yields,
        now=datetime(2024, 10, 31),
    )
    _print_result("TWO-BRAIN FUSION — Aug/Oct 2024 carry-unwind", fuse(macro, ifl))

    # 2. Nudge illustration: CALM numbers + the SAME noisy narrative.
    #    Shows the Narrative Brain pulling the regime up on its own.
    calm = macro.model_copy(
        update={"regime": "carry_on", "risk_appetite": 0.85, "volatility_state": "calm"}
    )
    _print_result("NUDGE ILLUSTRATION — calm numbers, noisy narrative", fuse(calm, ifl))

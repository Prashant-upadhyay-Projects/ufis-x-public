"""
ADAPTIVE CONTEXT LAYER — IFL EXTENSION
======================================

The v4 Phase 3 ACL already translates the macro_regime ({carry_on,
carry_stress, carry_unwind, fiscal_crisis}) into threshold adjustments
for downstream modules (Phase 4 retail banking, Phase 5 portfolio, etc).

This module extends the ACL so it also reacts to the *Information
Friction Layer*. The intuition is:

- High friction → tighten thresholds further than macro_regime alone
  would suggest, because the institution is operating under noisier
  signals.
- High institutional/retail divergence → reduce confidence in retail-
  flavoured signals.
- Sharp macro surprise → trigger a one-off recalibration nudge.

The output is a small dict (`acl_adjustments`) consumed by the existing
v4 BankingOrchestrator. Other modules (portfolio, PE) can read the same
adjustments.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..information_friction.orchestrator import IFLState


# Base macro tightening already used by v4 Phase 4. Keep these in sync
# with config.yaml in the v4 banking module.
BASE_MACRO_TIGHTENING: dict[str, float] = {
    "carry_on": 0.00,
    "carry_stress": 0.05,
    "carry_unwind": 0.10,
    "fiscal_crisis": 0.15,
}


@dataclass
class ACLAdjustments:
    """Threshold adjustments emitted by the ACL for downstream modules."""

    threshold_tightening: float       # multiplicative on PD thresholds
    confidence_multiplier: float      # 1.0 = neutral, <1.0 = penalise scores
    retail_signal_weight: float       # 0..1 — how much to trust retail data
    macro_surprise_alert: bool        # one-shot flag
    rationale: list[str]              # human-readable explanation

    def to_dict(self) -> dict:
        return {
            "threshold_tightening": self.threshold_tightening,
            "confidence_multiplier": self.confidence_multiplier,
            "retail_signal_weight": self.retail_signal_weight,
            "macro_surprise_alert": self.macro_surprise_alert,
            "rationale": self.rationale,
        }


class AdaptiveContextLayer:
    """ACL fusion of macro_regime + IFL composite indices."""

    # Tunables — these would live in config.yaml in a production deploy.
    FRICTION_TIGHTENING_WEIGHT = 0.10     # full-friction adds +10% tightening
    DIVERGENCE_TRUST_PENALTY = 0.50       # full divergence halves retail trust
    SURPRISE_ALERT_THRESHOLD = 0.70       # macro_stress_index trigger level
    CONFIDENCE_PENALTY_WEIGHT = 0.30      # full friction => 30% score haircut

    def derive(
        self,
        macro_state: dict | None,
        ifl_state: IFLState | None,
    ) -> ACLAdjustments:
        """Translate macro + IFL state into a single ACL adjustment object."""
        regime = (macro_state or {}).get("macro_regime", "carry_on")
        base_tightening = BASE_MACRO_TIGHTENING.get(regime, 0.0)

        rationale: list[str] = [f"Base macro regime '{regime}' tightens by {base_tightening:.0%}"]

        friction = ifl_state.information_friction_index if ifl_state else 0.0
        alignment = ifl_state.institutional_alignment_index if ifl_state else 1.0
        macro_stress = ifl_state.macro_stress_index if ifl_state else 0.0

        friction_tighten = friction * self.FRICTION_TIGHTENING_WEIGHT
        if friction_tighten > 0:
            rationale.append(
                f"Information friction {friction:.2f} adds {friction_tighten:.2%} tightening"
            )

        divergence = 1.0 - alignment
        retail_weight = max(0.0, 1.0 - divergence * self.DIVERGENCE_TRUST_PENALTY)
        if divergence > 0.1:
            rationale.append(
                f"Institutional vs retail divergence {divergence:.2f} -> "
                f"retail signal weight = {retail_weight:.2f}"
            )

        confidence_multiplier = max(0.5, 1.0 - friction * self.CONFIDENCE_PENALTY_WEIGHT)
        if confidence_multiplier < 1.0:
            rationale.append(
                f"Score confidence multiplier reduced to {confidence_multiplier:.2f}"
            )

        macro_alert = macro_stress >= self.SURPRISE_ALERT_THRESHOLD
        if macro_alert:
            rationale.append(
                f"Macro stress index {macro_stress:.2f} >= alert threshold "
                f"{self.SURPRISE_ALERT_THRESHOLD:.2f} -> alert fired"
            )

        return ACLAdjustments(
            threshold_tightening=base_tightening + friction_tighten,
            confidence_multiplier=confidence_multiplier,
            retail_signal_weight=retail_weight,
            macro_surprise_alert=macro_alert,
            rationale=rationale,
        )

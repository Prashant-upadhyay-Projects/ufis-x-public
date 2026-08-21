"""
ThresholdEngine — recalibrates decision thresholds based on macro state.

This is the core implementation of "the system visibly adapts".

For any mode + regime combination, this engine produces the *resolved*
thresholds the domain module should use. The logic is config-driven so the
behaviour is auditable.
"""
from __future__ import annotations

from src.acl.mode_registry import ModeName, get_mode
from src.utils.config import get_config
from src.utils.schemas import MacroRegime


class ThresholdEngine:
    """Compute adjusted thresholds from base × macro-driven multiplier."""

    def __init__(self) -> None:
        self.cfg = get_config()

    # ------------------------------------------------------------------
    def adjustment_factors(self, regime: MacroRegime) -> dict[str, float]:
        """Return the tightening / defensive / discount add for a regime."""
        adj = self.cfg.acl.threshold_adjustments[regime]
        return {
            "tighten": float(adj.tighten),
            "defensive_tilt": float(adj.defensive_tilt),
            "discount_rate_add": float(adj.discount_rate_add),
        }

    # ------------------------------------------------------------------
    def resolve(self, mode: ModeName, regime: MacroRegime) -> dict[str, float]:
        """Apply regime adjustments to the mode's base thresholds."""
        mode_profile = get_mode(mode)
        factors = self.adjustment_factors(regime)
        tighten = factors["tighten"]
        thresholds = dict(mode_profile.base_thresholds)

        # The semantic of "tighten" depends on the mode:
        #  - banking/PE: reduce thresholds (more conservative)
        #  - IM: lower defensive_trigger (rotate sooner)
        #  - IB: lower green_light (more caution)
        for k, base in mode_profile.base_thresholds.items():
            if mode == "retail_banking":
                # Approve threshold drops: harder to approve under stress
                thresholds[k] = round(base * (1.0 - tighten), 4)
            elif mode == "private_equity":
                # Deep-dive threshold rises: harder to greenlight deals
                thresholds[k] = round(base * (1.0 + tighten), 4)
            elif mode == "investment_management":
                # Defensive trigger drops: rotate earlier
                thresholds[k] = round(base * (1.0 - tighten), 4)
            elif mode == "investment_banking":
                # Caution threshold rises: more hesitancy
                thresholds[k] = round(base * (1.0 - tighten), 4)

        return thresholds

    # ------------------------------------------------------------------
    def discount_rate(self, mode: ModeName, regime: MacroRegime, base_rate: float = 0.10) -> float:
        """For PE / IB modes — return the regime-adjusted discount rate."""
        add = self.adjustment_factors(regime)["discount_rate_add"]
        return round(base_rate + add, 4)

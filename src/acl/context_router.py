"""
ContextRouter — the public face of the Adaptive Context Layer.

Pattern:
    router = ContextRouter()
    ctx = router.route(mode="retail_banking", macro_state=state)
    # ctx is an ACLContext with thresholds, narrative, and implications

Every downstream module asks the router for its context — no module
queries the macro engine directly. This enforces the dependency direction.
"""
from __future__ import annotations

from src.acl.macro_translator import MacroTranslator
from src.acl.mode_registry import MODE_REGISTRY, ModeName, get_mode
from src.acl.threshold_engine import ThresholdEngine
from src.utils.logging_setup import get_logger
from src.utils.schemas import ACLContext, MacroState

logger = get_logger(__name__)


class ContextRouter:
    """Resolves mode × macro_state → ACLContext."""

    def __init__(self) -> None:
        self.threshold_engine = ThresholdEngine()
        self.translator = MacroTranslator()

    # ------------------------------------------------------------------
    def route(self, mode: ModeName, macro_state: MacroState) -> ACLContext:
        get_mode(mode)  # validate
        factors = self.threshold_engine.adjustment_factors(macro_state.regime)
        thresholds = self.threshold_engine.resolve(mode, macro_state.regime)
        implications = self.translator.implications(macro_state)

        notes = [
            f"mode={mode}",
            f"regime={macro_state.regime} (conf {macro_state.confidence:.2f})",
            f"resolved_thresholds={thresholds}",
        ]
        notes.extend(implications)

        ctx = ACLContext(
            mode=mode,
            macro_regime=macro_state.regime,
            threshold_tightening=factors["tighten"],
            defensive_tilt=factors["defensive_tilt"],
            discount_rate_add=factors["discount_rate_add"],
            notes=notes,
        )
        # Attach resolved thresholds for domain modules to consume
        ctx.resolved_thresholds = thresholds  # type: ignore[attr-defined]
        ctx.narrative = self.translator.narrative(macro_state)  # type: ignore[attr-defined]

        logger.info(
            "ACL routed: mode=%s, regime=%s, tighten=%.2f",
            mode, macro_state.regime, factors["tighten"],
        )
        return ctx

    # ------------------------------------------------------------------
    def routes_for_all_modes(self, macro_state: MacroState) -> dict[str, ACLContext]:
        """Convenience: get context for every supported mode at once."""
        return {m: self.route(m, macro_state) for m in MODE_REGISTRY}


# ----------------------------------------------------------------------------
if __name__ == "__main__":
    # Smoke demo: build a MacroState, route it through every mode
    from datetime import datetime

    state = MacroState(
        timestamp=datetime.now(),
        regime="carry_unwind",
        volatility_state="high",
        confidence=0.85,
        liquidity_stress=0.60,
        rate_pressure=0.55,
        currency_stress=0.75,
        risk_appetite=0.30,
        rate_differential_bps=240,
        jpy_30d_change=-0.06,
        jgb_10yr_yield=1.8,
        vix=38,
    )
    router = ContextRouter()
    for mode, ctx in router.routes_for_all_modes(state).items():
        print(f"\n=== {mode} ===")
        print(f"  Tighten: {ctx.threshold_tightening:.2f}")
        print(f"  Thresholds: {ctx.resolved_thresholds}")
        print(f"  Narrative: {ctx.narrative}")

"""
Macro translator.

Turns a MacroState into:
  - a human-readable institutional narrative
  - a list of operational implications keyed by domain

The translation logic encodes institutional intuition:
  "JPY 30d at -8%, JGB at 2.6% → unwind/crisis territory →
   tighten credit, halt M&A, raise discount rates."
"""
from __future__ import annotations

from src.utils.schemas import MacroState


# Templated narratives keyed by regime. Each carries a placeholder block
# the translator fills in with live numbers.
_TEMPLATES = {
    "carry_on": (
        "Macro environment is benign. Rate differential stable at {rate_diff:.0f} bps, "
        "USD/JPY 30d move {jpy_chg:+.1%}, VIX at {vix:.1f}, JGB 10yr {jgb:.2f}%. "
        "Standard institutional posture; no regime-driven adjustments warranted."
    ),
    "carry_stress": (
        "Early stress signals detected. Rate differential at {rate_diff:.0f} bps "
        "(compressing), USD/JPY 30d {jpy_chg:+.1%}, VIX at {vix:.1f}. "
        "Tighten lending thresholds modestly, raise discount rates 100 bps, "
        "watch concentration risk in Japan-exposed names."
    ),
    "carry_unwind": (
        "Active carry-trade unwind in progress. USD/JPY has appreciated "
        "{jpy_chg:+.1%} over 30 days, VIX at {vix:.1f}, JGB 10yr {jgb:.2f}%. "
        "Escalate review-band credit to reject. Halt new Japan M&A. "
        "Rotate to defensive sectors (staples, utilities, healthcare). "
        "Raise PE discount rates 300 bps."
    ),
    "fiscal_crisis": (
        "Fiscal crisis regime triggered. JGB 10yr at {jgb:.2f}% (well above crisis "
        "threshold), USD/JPY 30d {jpy_chg:+.1%}, VIX at {vix:.1f}. "
        "Reject all approve-band credit borderlines. Suspend new transactions. "
        "Compress valuation multiples 20%+. Raise discount rates 500 bps. "
        "Watch for BoJ intervention announcements."
    ),
}

_IMPLICATIONS = {
    "carry_on":      ["Standard thresholds across all domains"],
    "carry_stress":  [
        "Lending: tighten approve/review thresholds by 5%",
        "Portfolio: 5% defensive tilt",
        "PE: refinancing radar active",
    ],
    "carry_unwind":  [
        "Lending: escalate review-band to reject (~10% tightening)",
        "Portfolio: 15% defensive rotation, reduce Japan exposure",
        "PE: discount rate +300 bps, valuation compression watch",
        "IB: pause new M&A mandates",
    ],
    "fiscal_crisis": [
        "Lending: reject all borderlines (~15% tightening)",
        "Portfolio: 25% defensive shift, max diversification",
        "PE: discount rate +500 bps, halt deep-dives",
        "IB: shut M&A pipeline, raise debt only in green windows",
    ],
}


class MacroTranslator:
    """Pure-function translator — no state."""

    def narrative(self, state: MacroState) -> str:
        tmpl = _TEMPLATES.get(state.regime, "Regime not recognised.")
        return tmpl.format(
            rate_diff=state.rate_differential_bps or 0.0,
            jpy_chg=state.jpy_30d_change or 0.0,
            vix=state.vix or 0.0,
            jgb=state.jgb_10yr_yield or 0.0,
        )

    def implications(self, state: MacroState) -> list[str]:
        return list(_IMPLICATIONS.get(state.regime, ["No implications mapped"]))

    def both(self, state: MacroState) -> dict:
        return {"narrative": self.narrative(state), "implications": self.implications(state)}

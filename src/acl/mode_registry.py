"""
Mode registry — defines the four institutional operating modes.

Each ModeProfile encodes:
  - what thresholds matter (lending PD bands, deal score bands, etc.)
  - which macro signals are most relevant
  - which dashboard tab is the "home" view

This is consulted by the ContextRouter to produce mode-specific behaviour.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

ModeName = Literal["retail_banking", "investment_management", "private_equity", "investment_banking"]


@dataclass
class ModeProfile:
    name: ModeName
    display: str
    description: str
    primary_macro_signals: list[str]
    dashboard_tab: str
    base_thresholds: dict[str, float] = field(default_factory=dict)


MODE_REGISTRY: dict[ModeName, ModeProfile] = {
    "retail_banking": ModeProfile(
        name="retail_banking",
        display="Retail Banking — Credit Intelligence",
        description=(
            "Macro-aware credit underwriting and borrower risk assessment. "
            "Decisions tighten as systemic stress rises, escalating borderline "
            "applications during carry unwinds and fiscal crises."
        ),
        primary_macro_signals=["rate_pressure", "liquidity_stress", "risk_appetite"],
        dashboard_tab="banking_risk",
        base_thresholds={"approve": 0.30, "review": 0.60},
    ),
    "investment_management": ModeProfile(
        name="investment_management",
        display="Investment Management — Portfolio Intelligence",
        description=(
            "Stress-aware portfolio analytics. Re-weights toward defensive "
            "sectors and de-risks concentration as regime deteriorates."
        ),
        primary_macro_signals=["currency_stress", "liquidity_stress", "risk_appetite"],
        dashboard_tab="portfolio_intelligence",
        base_thresholds={"defensive_trigger": 0.50, "concentration_warn": 0.30},
    ),
    "private_equity": ModeProfile(
        name="private_equity",
        display="Private Equity — Deal Intelligence",
        description=(
            "Macro-adjusted deal screening with leverage sensitivity, "
            "refinancing risk, and valuation pressure under stress."
        ),
        primary_macro_signals=["rate_pressure", "currency_stress", "liquidity_stress"],
        dashboard_tab="deal_intelligence",
        base_thresholds={"deep_dive": 0.75, "monitor": 0.50},
    ),
    "investment_banking": ModeProfile(
        name="investment_banking",
        display="Investment Banking — Transaction Intelligence",
        description=(
            "Transaction timing and financing environment monitoring. "
            "Recommends holding M&A pipeline during high VIX / wide spreads."
        ),
        primary_macro_signals=["liquidity_stress", "currency_stress"],
        dashboard_tab="ai_intelligence_hub",
        base_thresholds={"green_light": 0.65, "caution": 0.40},
    ),
}


def get_mode(name: str) -> ModeProfile:
    """Validated mode lookup."""
    if name not in MODE_REGISTRY:
        raise KeyError(
            f"Unknown mode: {name}. Available: {list(MODE_REGISTRY.keys())}"
        )
    return MODE_REGISTRY[name]

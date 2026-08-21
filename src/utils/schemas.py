"""
Shared data contracts used across the UFIS-X platform.

These Pydantic models are the *interface* between modules:
ingestion → macro engine → ACL → domain modules → governance.

If a module produces something downstream needs, it should be a schema here.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, ConfigDict


# -- Macro Engine outputs --------------------------------------------------

MacroRegime = Literal["carry_on", "carry_stress", "carry_unwind", "fiscal_crisis"]
VolatilityState = Literal["calm", "elevated", "high", "extreme"]


class MacroState(BaseModel):
    """
    Single source of macro truth — produced by the macro engine, consumed
    by every downstream module via the ACL.
    """
    model_config = ConfigDict(extra="allow")

    timestamp: datetime
    regime: MacroRegime
    volatility_state: VolatilityState
    confidence: float = Field(..., ge=0.0, le=1.0)

    # Stress sub-indices (0 = none, 1 = crisis-level)
    liquidity_stress: float = Field(default=0.0, ge=0.0, le=1.0)
    rate_pressure: float = Field(default=0.0, ge=0.0, le=1.0)
    currency_stress: float = Field(default=0.0, ge=0.0, le=1.0)
    risk_appetite: float = Field(default=0.5, ge=0.0, le=1.0)

    # Raw drivers — kept for explainability/audit
    rate_differential_bps: float | None = None
    jpy_30d_change: float | None = None
    jgb_10yr_yield: float | None = None
    vix: float | None = None

    # Narrative summary (optional, populated by FAI layer)
    narrative: str | None = None


class ACLContext(BaseModel):
    """Adaptive Context — the resolved decision environment for a given mode."""
    model_config = ConfigDict(extra="allow")

    mode: Literal["retail_banking", "investment_management", "private_equity", "investment_banking"]
    macro_regime: MacroRegime
    threshold_tightening: float
    defensive_tilt: float
    discount_rate_add: float
    notes: list[str] = Field(default_factory=list)


# -- Banking outputs -------------------------------------------------------

class LendingDecision(BaseModel):
    """Single credit decision with explainability hooks."""
    customer_id: str
    pd_score: float = Field(..., ge=0.0, le=1.0)
    decision: Literal["Approve", "Review", "Reject"]
    confidence: float = Field(..., ge=0.0, le=1.0)
    thresholds_applied: dict[str, float]
    macro_regime: MacroRegime
    macro_adjustment_applied: bool
    top_drivers: list[dict[str, Any]] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    next_action: str | None = None


# -- Portfolio outputs -----------------------------------------------------

class PortfolioSignal(BaseModel):
    """Portfolio-level macro-aware output."""
    timestamp: datetime
    stress_score: float = Field(..., ge=0.0, le=1.0)
    sector_rotation: dict[str, float]
    defensive_trigger: bool
    concentration_risk: float
    weights: dict[str, float]
    expected_return: float | None = None
    expected_vol: float | None = None
    sharpe: float | None = None


# -- Private Equity outputs ------------------------------------------------

class DealScore(BaseModel):
    """Single PE deal score with macro adjustment."""
    deal_id: str
    company_name: str | None = None
    raw_score: float
    macro_adjusted_score: float
    action: Literal["Deep Dive", "Monitor", "Pass"]
    refinancing_risk: float
    valuation_pressure: float
    japan_exposure: float
    top_drivers: list[dict[str, Any]] = Field(default_factory=list)


# -- Investment Banking outputs --------------------------------------------

class TransactionReadiness(BaseModel):
    """IB transaction window assessment."""
    timestamp: datetime
    readiness_score: float = Field(..., ge=0.0, le=1.0)
    financing_environment: Literal["open", "tight", "closed"]
    recommendation: str
    sector_heatmap: dict[str, float] = Field(default_factory=dict)


# -- Governance / Explainability ------------------------------------------

class FeatureContribution(BaseModel):
    feature: str
    value: float
    shap_value: float
    pct_of_total: float


class ModelCard(BaseModel):
    name: str
    version: str
    purpose: str
    training_data: str
    metrics: dict[str, float]
    limitations: list[str]
    intended_use: str
    last_updated: datetime

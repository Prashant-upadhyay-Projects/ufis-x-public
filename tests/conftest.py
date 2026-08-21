"""Shared pytest fixtures."""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pytest

# Add project root to path so tests can `from src...` cleanly
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def macro_state_carry_on():
    from src.utils.schemas import MacroState
    return MacroState(
        timestamp=datetime.now(),
        regime="carry_on",
        volatility_state="calm",
        confidence=0.85,
        liquidity_stress=0.10, rate_pressure=0.15,
        currency_stress=0.05, risk_appetite=0.80,
        rate_differential_bps=350, jpy_30d_change=0.01,
        jgb_10yr_yield=0.8, vix=14.5,
    )


@pytest.fixture
def macro_state_fiscal_crisis():
    from src.utils.schemas import MacroState
    return MacroState(
        timestamp=datetime.now(),
        regime="fiscal_crisis",
        volatility_state="extreme",
        confidence=0.92,
        liquidity_stress=0.85, rate_pressure=0.78,
        currency_stress=0.90, risk_appetite=0.15,
        rate_differential_bps=80, jpy_30d_change=-0.12,
        jgb_10yr_yield=2.8, vix=55.0,
    )


@pytest.fixture
def macro_state_carry_unwind():
    from src.utils.schemas import MacroState
    return MacroState(
        timestamp=datetime.now(),
        regime="carry_unwind",
        volatility_state="high",
        confidence=0.82,
        liquidity_stress=0.55, rate_pressure=0.50,
        currency_stress=0.70, risk_appetite=0.30,
        rate_differential_bps=180, jpy_30d_change=-0.05,
        jgb_10yr_yield=1.7, vix=37.0,
    )

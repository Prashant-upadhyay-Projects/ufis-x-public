"""Unit tests for the macro engine."""
from __future__ import annotations

import pandas as pd
import pytest


def test_synthetic_market_data():
    """Market data should always return a frame even without network."""
    from src.ingestion.market_data import fetch_market_data
    data = fetch_market_data(["TEST_TICKER"], start="2024-01-01", end="2024-06-30")
    assert "TEST_TICKER" in data
    df = data["TEST_TICKER"]
    assert not df.empty
    assert "Close" in df.columns


def test_fred_client_synthetic():
    from src.ingestion.fred_client import fetch_fred_series
    s = fetch_fred_series("DGS10", "2024-01-01", "2024-03-31")
    assert isinstance(s, pd.Series)
    assert len(s) > 0


def test_japan_macro_frame_columns():
    from src.ingestion.japan_macro import fetch_japan_macro
    df = fetch_japan_macro("2024-01-01", "2024-06-30")
    required = {"usdjpy", "us_10yr", "jp_10yr", "vix",
                "rate_diff_bps", "jpy_30d_chg", "jpy_vol_30d"}
    assert required.issubset(set(df.columns))
    assert len(df) > 10


def test_stress_indicators_in_unit_range():
    from src.ingestion.japan_macro import fetch_japan_macro
    from src.macro_engine.stress_indicators import compute_stress_indicators
    df = fetch_japan_macro("2024-01-01", "2024-06-30")
    df2 = compute_stress_indicators(df)
    for col in ["liquidity_stress", "rate_pressure", "currency_stress", "risk_appetite"]:
        assert col in df2.columns
        assert df2[col].between(0, 1).all(), f"{col} out of [0,1] range"


def test_regime_classifier_produces_valid_labels():
    from src.macro_engine.engine import MacroEngine
    eng = MacroEngine()
    df, state = eng.run(persist=False)
    valid = {"carry_on", "carry_stress", "carry_unwind", "fiscal_crisis"}
    assert df["regime"].isin(valid).all()
    assert state.regime in valid
    assert 0 <= state.confidence <= 1


def test_regime_classifier_crisis_detection():
    """A crisis-level synthetic row should classify as fiscal_crisis."""
    from src.macro_engine.regime_classifier import classify_single
    from src.utils.config import get_config

    cfg = get_config()
    thresholds = cfg.macro_engine.thresholds

    crisis_row = pd.Series({
        "jp_10yr": 3.0,
        "jpy_30d_chg": -0.10,
        "vix": 55,
        "rate_diff_velocity": -100,
        "jpy_vol_30d": 0.20,
    })
    regime, conf, drivers = classify_single(crisis_row, thresholds)
    assert regime == "fiscal_crisis"
    assert conf > 0.5
    assert len(drivers) > 0


def test_regime_classifier_calm_classification():
    """A calm row should classify as carry_on."""
    from src.macro_engine.regime_classifier import classify_single
    from src.utils.config import get_config

    cfg = get_config()
    thresholds = cfg.macro_engine.thresholds

    calm_row = pd.Series({
        "jp_10yr": 0.5,
        "jpy_30d_chg": 0.01,
        "vix": 13.0,
        "rate_diff_velocity": 5,
        "jpy_vol_30d": 0.05,
    })
    regime, conf, _ = classify_single(calm_row, thresholds)
    assert regime == "carry_on"


def test_macro_engine_state_serializable():
    from src.macro_engine.engine import MacroEngine
    eng = MacroEngine()
    _, state = eng.run(persist=False)
    payload = state.model_dump(mode="json")
    assert isinstance(payload, dict)
    assert payload["regime"] in {"carry_on", "carry_stress", "carry_unwind", "fiscal_crisis"}

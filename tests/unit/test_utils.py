"""Unit tests for src.utils — config loading, helpers, schemas."""
from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd
import pytest


def test_config_loads():
    from src.utils.config import get_config
    cfg = get_config()
    assert cfg.project.name == "ufis_x"
    assert cfg.project.version.startswith("4")
    assert "carry_on" in cfg.macro_engine.regimes
    assert cfg.acl.threshold_adjustments.fiscal_crisis.tighten == 0.15


def test_attrdict_nested():
    from src.utils.config import AttrDict
    d = AttrDict({"a": {"b": {"c": 42}}})
    assert d.a.b.c == 42


def test_helpers_winsorize():
    from src.utils.helpers import winsorize
    s = pd.Series([1.0, 2.0, 3.0, 100.0, 4.0])
    w = winsorize(s, lower=0.0, upper=0.8)
    assert w.max() <= s.quantile(0.8)


def test_helpers_rolling_zscore():
    from src.utils.helpers import rolling_zscore
    s = pd.Series(np.arange(100, dtype=float))
    z = rolling_zscore(s, window=10)
    # After warmup, z-score should be roughly stable
    assert not z.iloc[-1] != z.iloc[-1]  # not NaN


def test_helpers_content_hash_deterministic():
    from src.utils.helpers import content_hash
    a = content_hash({"x": 1, "y": [1, 2]})
    b = content_hash({"y": [1, 2], "x": 1})
    assert a == b
    assert len(a) == 12


def test_schemas_macro_state(macro_state_carry_on):
    state = macro_state_carry_on
    assert state.regime == "carry_on"
    assert 0 <= state.confidence <= 1
    d = state.model_dump()
    assert d["regime"] == "carry_on"


def test_schemas_lending_decision():
    from src.utils.schemas import LendingDecision
    d = LendingDecision(
        customer_id="C001", pd_score=0.42, decision="Review", confidence=0.7,
        thresholds_applied={"approve": 0.3, "review": 0.6},
        macro_regime="carry_on", macro_adjustment_applied=False,
    )
    assert d.decision == "Review"

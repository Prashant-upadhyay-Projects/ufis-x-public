"""Unit tests for governance and monitoring."""
from __future__ import annotations

import pytest
import numpy as np
import pandas as pd


def test_audit_logger_persists(tmp_path):
    from src.governance.audit_log import AuditLogger
    db = tmp_path / "audit.db"
    logger_ = AuditLogger(db_path=db)
    rid = logger_.log(
        module="test", action="test_action",
        inputs={"x": 1}, outputs={"y": 2},
        macro_regime="carry_on", macro_confidence=0.8,
    )
    assert rid > 0
    s = logger_.summary()
    assert s["total_records"] >= 1
    assert "test" in s["by_module"]


def test_drift_no_drift_when_identical():
    from src.monitoring.drift import DriftMonitor
    rng = np.random.default_rng(0)
    base = pd.DataFrame({"x": rng.normal(0, 1, 500), "y": rng.normal(5, 2, 500)})
    report = DriftMonitor().compare(base, base)
    assert report.n_features_drifted == 0
    assert report.overall_severity == "none"


def test_drift_detects_shift():
    from src.monitoring.drift import DriftMonitor
    rng = np.random.default_rng(0)
    base = pd.DataFrame({"x": rng.normal(0, 1, 500)})
    shifted = pd.DataFrame({"x": rng.normal(2, 1, 500)})  # large shift
    report = DriftMonitor().compare(base, shifted)
    # Either PSI flags it OR overall severity rises
    assert report.feature_results[0].psi > 0.1


def test_calibration_metrics_perfect():
    from src.monitoring.calibration import calibration_metrics
    n = 1000
    rng = np.random.default_rng(0)
    proba = rng.uniform(0, 1, n)
    # "Perfect" calibration: outcome is bernoulli(proba)
    y = (rng.uniform(0, 1, n) < proba).astype(int)
    r = calibration_metrics(y, proba, n_bins=10)
    assert 0 <= r.brier_score <= 0.30
    assert r.ece < 0.10


def test_model_card_generation():
    from src.governance.model_cards import standard_credit_model_card, generate_model_card
    card = standard_credit_model_card({"auc_roc": 0.82, "pr_auc": 0.65})
    md = generate_model_card(card)
    assert "credit_risk_lgbm" in md
    assert "AUC" in md.upper() or "auc_roc" in md

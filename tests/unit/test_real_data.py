"""
Tests for the real-data plumbing (P6b) — the application-date → macro-history
join. Exercised offline against MacroEngine's synthetic fallback, so the JOIN
logic is validated now; a FRED key swaps in real macro via the same code.
"""
import numpy as np
import pandas as pd

from src.backtest import BORROWER_FEATURES, FEATURE_SETS, prepare_real, run_real


def _fake_loans(n: int = 500, seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.to_datetime("2023-01-01") + pd.to_timedelta(rng.integers(0, 600, n), unit="D")
    data = {f: rng.normal(0, 1, n) for f in BORROWER_FEATURES}
    data["target"] = rng.binomial(1, 0.2, n)
    data["application_date"] = dates
    return pd.DataFrame(data)


def test_prepare_real_joins_macro_history_offline():
    df = prepare_real(_fake_loans())
    # macro columns joined cleanly (no gaps)
    assert df["macro_regime"].notna().all()
    assert df["carry_stress_score"].between(0, 1).all()
    assert df["macro_regime_idx"].between(0, 3).all()
    assert (df["narrative_friction"] == 0.0).all()      # none provided
    assert int(df["period"].min()) == 0                  # out-of-time index built
    # every arm's feature columns now exist
    for feats in FEATURE_SETS.values():
        assert all(c in df.columns for c in feats)


def test_prepare_real_raises_on_missing_columns():
    bad = _fake_loans().drop(columns=["target"])
    try:
        prepare_real(bad)
        assert False, "expected ValueError for missing 'target'"
    except ValueError as e:
        assert "target" in str(e)


def test_run_real_end_to_end_offline(tmp_path):
    p = tmp_path / "loans.csv"
    _fake_loans().to_csv(p, index=False)
    results = run_real(str(p))
    assert len(results) == 3
    assert {r.arm for r in results} == set(FEATURE_SETS.keys())

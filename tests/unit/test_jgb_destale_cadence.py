"""Regression tests for JGB de-staling input cadence.

`_destale_jgb` is named for a monthly series, and the real OECD long-rate
print is monthly — but nothing upstream guarantees that cadence. The synthetic
fallback used when no FRED key is present generates a DAILY series, and an
earlier version of this function snapped every index date straight to
month-end. That mapped roughly twenty-one daily observations onto a single
anchor, producing a duplicated index, and the subsequent reindex raised
"cannot reindex on an axis with duplicate labels".

The failure was invisible in any environment holding a FRED key and total in
any environment without one: every monitoring check reported ERROR. These
tests pin both cadences so it cannot regress.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.ingestion.japan_macro import _destale_jgb

START, END = "2024-01-01", "2025-12-31"


def _series(index: pd.DatetimeIndex) -> pd.Series:
    """A gently rising yield series over the given index."""
    return pd.Series(
        np.linspace(1.0, 2.5, len(index)), index=index, name="jp_10yr"
    )


def test_monthly_input_produces_unique_business_day_index() -> None:
    idx = pd.date_range(START, END, freq="MS")  # month START, as OECD publishes
    daily, info = _destale_jgb(_series(idx), START, END)

    assert not daily.index.duplicated().any()
    assert daily.index.is_monotonic_increasing
    assert len(daily) > 0
    assert info["method"] in {"monthly_ffill", "etf_proxy"}


def test_daily_input_does_not_raise_and_stays_unique() -> None:
    """The bug: a daily series collapsed onto duplicate month-end anchors."""
    idx = pd.date_range(START, END, freq="D")
    daily, _ = _destale_jgb(_series(idx), START, END)

    assert not daily.index.duplicated().any()
    assert len(daily) > 0


def test_month_end_input_is_handled() -> None:
    idx = pd.date_range(START, END, freq="ME")
    daily, _ = _destale_jgb(_series(idx), START, END)

    assert not daily.index.duplicated().any()
    assert len(daily) > 0


def test_monthly_and_daily_inputs_agree_on_the_monthly_anchors() -> None:
    """Resampling must not change what a genuinely monthly series reports.

    A daily series carrying the same underlying path should anchor to the same
    month-ends, since the value taken is the last observation inside the month
    the anchor closes.
    """
    month_end_idx = pd.date_range(START, END, freq="ME")
    monthly = pd.Series(
        np.linspace(1.0, 2.5, len(month_end_idx)), index=month_end_idx
    )

    # A daily series that holds each month's value flat until month end.
    daily_idx = pd.date_range(START, END, freq="D")
    daily_vals = monthly.reindex(daily_idx, method="bfill").ffill()

    from_monthly, _ = _destale_jgb(monthly, START, END)
    from_daily, _ = _destale_jgb(daily_vals, START, END)

    common = from_monthly.index.intersection(from_daily.index)
    assert len(common) > 0
    pd.testing.assert_series_equal(
        from_monthly.loc[common], from_daily.loc[common], check_names=False
    )


def test_single_observation_does_not_crash() -> None:
    idx = pd.DatetimeIndex(["2024-06-30"])
    daily, info = _destale_jgb(pd.Series([1.8], index=idx), START, END)

    assert not daily.index.duplicated().any()
    assert info["anchor_yield"] == 1.8

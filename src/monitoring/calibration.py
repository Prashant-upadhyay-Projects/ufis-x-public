"""
Probabilistic calibration metrics.

Used by the Governance dashboard to display calibration curves and
Expected Calibration Error (ECE) for the credit model.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class CalibrationResult:
    brier_score: float
    ece: float
    mean_predicted: list[float]
    mean_observed: list[float]
    bin_counts: list[int]


def calibration_metrics(
    y_true: np.ndarray,
    y_proba: np.ndarray,
    n_bins: int = 10,
) -> CalibrationResult:
    """
    Compute Brier score, ECE, and reliability curve points.

    ECE = sum over bins of (bin_size / N) × |mean_pred − mean_obs|
    """
    y_true = np.asarray(y_true).astype(int)
    y_proba = np.asarray(y_proba).astype(float)
    n = len(y_true)
    if n == 0:
        return CalibrationResult(0.0, 0.0, [], [], [])

    brier = float(np.mean((y_proba - y_true) ** 2))

    # Bin by predicted probability
    bin_edges = np.linspace(0, 1, n_bins + 1)
    means_pred, means_obs, counts = [], [], []
    ece = 0.0
    for i in range(n_bins):
        lo, hi = bin_edges[i], bin_edges[i + 1]
        if i == n_bins - 1:
            mask = (y_proba >= lo) & (y_proba <= hi)
        else:
            mask = (y_proba >= lo) & (y_proba < hi)
        bin_n = int(mask.sum())
        counts.append(bin_n)
        if bin_n == 0:
            means_pred.append((lo + hi) / 2)
            means_obs.append(0.0)
            continue
        mp = float(y_proba[mask].mean())
        mo = float(y_true[mask].mean())
        means_pred.append(round(mp, 4))
        means_obs.append(round(mo, 4))
        ece += (bin_n / n) * abs(mp - mo)

    return CalibrationResult(
        brier_score=round(brier, 4),
        ece=round(float(ece), 4),
        mean_predicted=means_pred,
        mean_observed=means_obs,
        bin_counts=counts,
    )

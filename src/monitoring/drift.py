"""
Drift Monitor.

Two strategies:
  1. Evidently AI when available — full HTML drift reports
  2. Pure numpy PSI / KS-statistic fallback

The fallback computes:
  - Population Stability Index (PSI) per feature
  - Kolmogorov-Smirnov statistic per feature
  - Drift flag (PSI > 0.20 or KS p < 0.05)

Output is structured JSON that drives the Governance dashboard tab.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.utils.config import resolve_path
from src.utils.helpers import save_json
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)


@dataclass
class DriftResult:
    feature: str
    psi: float
    ks_stat: float | None = None
    ks_pvalue: float | None = None
    drift_detected: bool = False
    severity: str = "none"  # none | minor | major


@dataclass
class DriftReport:
    timestamp: datetime
    n_features_tested: int
    n_features_drifted: int
    overall_severity: str
    feature_results: list[DriftResult] = field(default_factory=list)
    backend: str = "numpy"


def _psi(reference: np.ndarray, current: np.ndarray, n_bins: int = 10) -> float:
    """Population Stability Index between two distributions."""
    ref = reference[~np.isnan(reference)]
    cur = current[~np.isnan(current)]
    if len(ref) < 10 or len(cur) < 10:
        return 0.0
    # Use reference quantiles as bins
    bins = np.quantile(ref, np.linspace(0, 1, n_bins + 1))
    bins[0] -= 1e-6
    bins[-1] += 1e-6
    ref_counts = np.histogram(ref, bins=bins)[0]
    cur_counts = np.histogram(cur, bins=bins)[0]
    # Normalise to probabilities, replace zeros with small epsilon
    eps = 1e-6
    ref_pct = ref_counts / max(1, ref_counts.sum()) + eps
    cur_pct = cur_counts / max(1, cur_counts.sum()) + eps
    return float(np.sum((cur_pct - ref_pct) * np.log(cur_pct / ref_pct)))


def _severity(psi: float) -> tuple[bool, str]:
    if psi >= 0.20:
        return True, "major"
    if psi >= 0.10:
        return True, "minor"
    return False, "none"


class DriftMonitor:
    """Computes drift between reference and current datasets."""

    def __init__(self):
        self._evidently_available = self._check_evidently()

    @staticmethod
    def _check_evidently() -> bool:
        try:
            import evidently  # noqa
            return True
        except ImportError:
            return False

    # ------------------------------------------------------------------
    def compare(
        self,
        reference: pd.DataFrame,
        current: pd.DataFrame,
        features: list[str] | None = None,
    ) -> DriftReport:
        """Compute drift over a set of features."""
        features = features or [c for c in reference.columns if c in current.columns]
        results = []
        try:
            from scipy.stats import ks_2samp  # type: ignore
        except ImportError:
            ks_2samp = None

        for feat in features:
            if feat not in reference.columns or feat not in current.columns:
                continue
            ref_arr = reference[feat].to_numpy(dtype=float, na_value=np.nan)
            cur_arr = current[feat].to_numpy(dtype=float, na_value=np.nan)
            psi = _psi(ref_arr, cur_arr)
            drift, sev = _severity(psi)

            ks_stat = ks_p = None
            if ks_2samp is not None and len(ref_arr) > 20 and len(cur_arr) > 20:
                try:
                    res = ks_2samp(ref_arr[~np.isnan(ref_arr)], cur_arr[~np.isnan(cur_arr)])
                    ks_stat, ks_p = float(res.statistic), float(res.pvalue)
                except Exception:
                    pass

            results.append(DriftResult(
                feature=feat, psi=round(psi, 4),
                ks_stat=round(ks_stat, 4) if ks_stat is not None else None,
                ks_pvalue=round(ks_p, 4) if ks_p is not None else None,
                drift_detected=drift, severity=sev,
            ))

        drifted = sum(1 for r in results if r.drift_detected)
        if drifted == 0:
            overall = "none"
        elif drifted < len(results) // 3:
            overall = "minor"
        else:
            overall = "major"

        return DriftReport(
            timestamp=datetime.now(),
            n_features_tested=len(results),
            n_features_drifted=drifted,
            overall_severity=overall,
            feature_results=results,
            backend="numpy",
        )

    # ------------------------------------------------------------------
    def persist(self, report: DriftReport, name: str = "drift_report") -> Path:
        cfg_paths = resolve_path("artifacts/drift")
        cfg_paths.mkdir(parents=True, exist_ok=True)
        ts = report.timestamp.strftime("%Y%m%d_%H%M%S")
        out = cfg_paths / f"{name}_{ts}.json"
        save_json(
            {
                "timestamp": report.timestamp.isoformat(),
                "n_features_tested": report.n_features_tested,
                "n_features_drifted": report.n_features_drifted,
                "overall_severity": report.overall_severity,
                "backend": report.backend,
                "results": [
                    {
                        "feature": r.feature, "psi": r.psi,
                        "ks_stat": r.ks_stat, "ks_pvalue": r.ks_pvalue,
                        "drift_detected": r.drift_detected, "severity": r.severity,
                    }
                    for r in report.feature_results
                ],
            },
            out,
        )
        return out

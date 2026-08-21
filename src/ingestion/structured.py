"""
STRUCTURED INTELLIGENCE PIPE — INGESTION
========================================

Wraps the existing v4 macro/market data loaders behind a uniform
`StructuredIngestor` interface so the dual-lane orchestrator can call:

    structured = StructuredIngestor(config).load_snapshot(asof=date)

The class is *deliberately* offline-friendly: it loads from local CSVs by
default, and only attempts API calls if explicitly enabled. This keeps
the dual-lane demo runnable on a laptop with no API keys.

Live wiring to FRED / yfinance / Alpha Vantage / FinancialModelingPrep
lives in `live_adapters.py` (not built here — that's existing v4 code).
"""

from __future__ import annotations

from src.utils.helpers import utc_now

import csv
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable

from ..information_friction.macro_surprise import MacroRelease, YieldObservation


@dataclass
class StructuredSnapshot:
    """A single point-in-time snapshot of the structured pipe."""

    asof: datetime
    macro_releases: list[MacroRelease] = field(default_factory=list)
    yield_observations: list[YieldObservation] = field(default_factory=list)
    macro_state: dict = field(default_factory=dict)
    raw_series: dict[str, list[float]] = field(default_factory=dict)


class StructuredIngestor:
    """Loads structured macro / market / financial data.

    The class supports two modes:
    - 'offline': read from local CSVs (default).
    - 'live'  : (placeholder) hook into v4 macro adapters.
    """

    def __init__(self, data_dir: str | Path, mode: str = "offline") -> None:
        self.data_dir = Path(data_dir)
        if mode not in {"offline", "live"}:
            raise ValueError(f"unknown ingestor mode: {mode}")
        self.mode = mode

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load_snapshot(self, asof: datetime | None = None) -> StructuredSnapshot:
        asof = asof or utc_now()
        if self.mode == "live":
            raise NotImplementedError(
                "Live mode wires into v4 macro adapters (yfinance/FRED/AV/FMP). "
                "Implement here when integrating with the existing repo."
            )
        return self._load_offline(asof)

    # ------------------------------------------------------------------
    # Offline loader
    # ------------------------------------------------------------------

    def _load_offline(self, asof: datetime) -> StructuredSnapshot:
        releases = self._load_releases_csv(self.data_dir / "macro_releases.csv")
        yields = self._load_yields_csv(self.data_dir / "yield_observations.csv")
        macro_state = self._load_macro_state(self.data_dir / "macro_state.csv")

        return StructuredSnapshot(
            asof=asof,
            macro_releases=releases,
            yield_observations=yields,
            macro_state=macro_state,
        )

    # ------------------------------------------------------------------
    # CSV parsers (tolerant to missing files)
    # ------------------------------------------------------------------

    @staticmethod
    def _load_releases_csv(path: Path) -> list[MacroRelease]:
        if not path.exists():
            return []
        out: list[MacroRelease] = []
        with path.open() as f:
            reader = csv.DictReader(f)
            for row in reader:
                out.append(
                    MacroRelease(
                        name=row["name"],
                        actual=float(row["actual"]),
                        consensus=float(row["consensus"]),
                        rolling_std=float(row.get("rolling_std") or 0.0),
                        is_policy=row.get("is_policy", "false").lower() == "true",
                        revision=float(row.get("revision") or 0.0),
                    )
                )
        return out

    @staticmethod
    def _load_yields_csv(path: Path) -> list[YieldObservation]:
        if not path.exists():
            return []
        out: list[YieldObservation] = []
        with path.open() as f:
            reader = csv.DictReader(f)
            for row in reader:
                out.append(
                    YieldObservation(
                        tenor=row["tenor"],
                        observed=float(row["observed"]),
                        expected=float(row["expected"]),
                        rolling_std=float(row.get("rolling_std") or 0.0),
                    )
                )
        return out

    @staticmethod
    def _load_macro_state(path: Path) -> dict:
        if not path.exists():
            return {"macro_regime": "carry_on"}
        with path.open() as f:
            reader = csv.DictReader(f)
            for row in reader:
                # Use the most recent row only.
                state = dict(row)
        # Coerce numeric fields if present.
        for k in list(state.keys()):
            try:
                state[k] = float(state[k])
            except (TypeError, ValueError):
                pass
        return state

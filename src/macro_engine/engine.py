"""
MacroEngine — the orchestrator for Phase 2.

Single entry point. Takes optional date range, returns:
  - the full historical macro frame (with all features + regime labels)
  - the latest MacroState (the object all downstream modules consume)

Usage:
    engine = MacroEngine()
    frame, state = engine.run()
    print(state.regime, state.confidence)
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from src.ingestion.japan_macro import fetch_japan_macro
from src.macro_engine.regime_classifier import classify_regime
from src.macro_engine.stress_indicators import compute_stress_indicators
from src.utils.config import get_config, resolve_path
from src.utils.helpers import save_json
from src.utils.logging_setup import get_logger
from src.utils.schemas import MacroState

logger = get_logger(__name__)


class MacroEngine:
    """Top-level orchestrator for the macro intelligence layer."""

    def __init__(self) -> None:
        self.cfg = get_config()
        self.frame: pd.DataFrame | None = None

    # ----------------------------------------------------------------------
    def run(
        self,
        start: str | None = None,
        end: str | None = None,
        persist: bool = True,
        walk_forward: bool = False,
    ) -> tuple[pd.DataFrame, MacroState]:
        """Fetch → compute stress → classify → snapshot.

        `walk_forward=True` fits the JGB de-staling duration using only prints
        preceding each anchor — required for any historical claim, unnecessary
        for a live read where the sample ends today.
        """
        logger.info("MacroEngine.run starting")

        # Step 1: fetch
        df = fetch_japan_macro(start=start, end=end, walk_forward=walk_forward)

        # Step 2: stress indicators
        df = compute_stress_indicators(df)

        # Step 3: regime classification
        df = classify_regime(df)

        self.frame = df

        # Step 4: snapshot latest
        latest = self._snapshot_latest(df)
        if persist:
            self._persist(df, latest)

        logger.info(
            "MacroEngine.run complete: latest=%s (conf %.2f)",
            latest.regime, latest.confidence,
        )
        return df, latest

    # ----------------------------------------------------------------------
    def _snapshot_latest(self, df: pd.DataFrame) -> MacroState:
        last = df.iloc[-1]
        return MacroState(
            timestamp=last.name.to_pydatetime() if hasattr(last.name, "to_pydatetime") else datetime.now(),
            regime=last["regime"],
            volatility_state=last["volatility_state"],
            confidence=float(last["regime_confidence"]),
            liquidity_stress=float(last["liquidity_stress"]),
            rate_pressure=float(last["rate_pressure"]),
            currency_stress=float(last["currency_stress"]),
            risk_appetite=float(last["risk_appetite"]),
            rate_differential_bps=float(last["rate_diff_bps"]),
            jpy_30d_change=float(last["jpy_30d_chg"]),
            jgb_10yr_yield=float(last["jp_10yr"]),
            vix=float(last["vix"]),
            narrative=last["regime_drivers"],
        )

    def _persist(self, df: pd.DataFrame, state: MacroState) -> None:
        out_dir = resolve_path(self.cfg.paths.data_processed) / "macro"
        out_dir.mkdir(parents=True, exist_ok=True)
        try:
            df.to_parquet(out_dir / "macro_frame.parquet")
        except Exception as e:
            logger.warning("Failed to write parquet: %s — falling back to CSV", e)
            df.to_csv(out_dir / "macro_frame.csv")
        save_json(state.model_dump(mode="json"), out_dir / "macro_state_latest.json")
        logger.info("Macro snapshot persisted to %s", out_dir)

    # ----------------------------------------------------------------------
    def regime_history(self) -> pd.Series:
        """Return historical regime labels indexed by date."""
        if self.frame is None:
            raise RuntimeError("MacroEngine has not been run yet. Call .run() first.")
        return self.frame["regime"]

    def regime_transitions(self) -> pd.DataFrame:
        """Identify the dates on which regimes transitioned."""
        if self.frame is None:
            raise RuntimeError("MacroEngine has not been run yet. Call .run() first.")
        regs = self.frame["regime"]
        changes = regs.ne(regs.shift())
        transitions = self.frame.loc[changes, ["regime", "regime_confidence", "regime_drivers"]]
        return transitions


# ----------------------------------------------------------------------------
# CLI entry point
# ----------------------------------------------------------------------------
if __name__ == "__main__":
    eng = MacroEngine()
    df, state = eng.run()
    print("\n=== MACRO STATE (latest) ===")
    print(state.model_dump_json(indent=2))
    print("\n=== REGIME TRANSITIONS ===")
    print(eng.regime_transitions().tail(10).to_string())

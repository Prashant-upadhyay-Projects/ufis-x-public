"""
MLflow tracker — experiment tracking with safe fallback.

When MLflow isn't installed, writes the equivalent metadata to a JSONL run log
so the experiment trace is still preserved.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from src.utils.config import get_config, resolve_path
from src.utils.helpers import save_json
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)


class MLflowTracker:
    """Thin wrapper over mlflow with a JSONL fallback."""

    def __init__(self, experiment_name: str | None = None):
        self.cfg = get_config()
        self.experiment_name = experiment_name or self.cfg.governance.experiment_name
        self._mlflow = None
        self._fallback_path = resolve_path(self.cfg.paths.mlruns) / "fallback_runs.jsonl"
        self._fallback_path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _init(self) -> None:
        try:
            import mlflow  # type: ignore
            mlflow.set_tracking_uri(self.cfg.governance.mlflow_tracking_uri)
            mlflow.set_experiment(self.experiment_name)
            self._mlflow = mlflow
            logger.info("MLflow active (experiment=%s)", self.experiment_name)
        except Exception as e:
            logger.info("MLflow unavailable (%s) — falling back to JSONL", type(e).__name__)
            self._mlflow = None

    # ------------------------------------------------------------------
    @contextmanager
    def run(self, run_name: str):
        """Context manager for a single run. Yields the active tracker."""
        if self._mlflow is not None:
            with self._mlflow.start_run(run_name=run_name):
                yield self
        else:
            self._pending = {
                "run_name": run_name,
                "started_at": datetime.now().isoformat(),
                "params": {},
                "metrics": {},
                "tags": {},
            }
            yield self
            self._flush_fallback()

    # ------------------------------------------------------------------
    def log_param(self, key: str, value: Any) -> None:
        if self._mlflow is not None:
            self._mlflow.log_param(key, value)
        else:
            self._pending["params"][key] = value

    def log_metric(self, key: str, value: float, step: int | None = None) -> None:
        if self._mlflow is not None:
            self._mlflow.log_metric(key, value, step=step)
        else:
            self._pending["metrics"][key] = float(value)

    def log_tag(self, key: str, value: str) -> None:
        if self._mlflow is not None:
            self._mlflow.set_tag(key, value)
        else:
            self._pending["tags"][key] = value

    def log_artifact(self, local_path: str | Path) -> None:
        if self._mlflow is not None:
            self._mlflow.log_artifact(str(local_path))
        else:
            self._pending.setdefault("artifacts", []).append(str(local_path))

    # ------------------------------------------------------------------
    def _flush_fallback(self) -> None:
        if self._mlflow is not None:
            return
        self._pending["ended_at"] = datetime.now().isoformat()
        # Append as JSONL
        with self._fallback_path.open("a") as f:
            import json
            f.write(json.dumps(self._pending) + "\n")
        logger.info("Fallback run logged to %s", self._fallback_path)

"""
Audit logger.

Persists structured records of every meaningful decision made by the platform.
This is the "decision log" required by the v4 blueprint's governance layer.

Each entry captures:
  - timestamp
  - module (banking, IM, PE, IB)
  - action taken
  - macro context (regime + confidence)
  - inputs hash + outputs hash (for reproducibility)
  - explainability hooks if available
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from src.utils.config import get_config, resolve_path
from src.utils.helpers import JsonEncoder, content_hash
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)


class AuditLogger:
    """SQLite-backed audit log."""

    def __init__(self, db_path: str | Path | None = None):
        if db_path is None:
            cfg = get_config()
            db_path = resolve_path(cfg.paths.artifacts) / "audit" / "audit_log.db"
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _init_schema(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    module TEXT NOT NULL,
                    action TEXT NOT NULL,
                    macro_regime TEXT,
                    macro_confidence REAL,
                    inputs_hash TEXT,
                    outputs_hash TEXT,
                    payload TEXT
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_module ON audit_log(module)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_timestamp ON audit_log(timestamp)")

    # ------------------------------------------------------------------
    def log(
        self,
        module: str,
        action: str,
        inputs: Any,
        outputs: Any,
        macro_regime: str | None = None,
        macro_confidence: float | None = None,
        metadata: dict | None = None,
    ) -> int:
        record = {
            "module": module,
            "action": action,
            "macro_regime": macro_regime,
            "macro_confidence": macro_confidence,
            "metadata": metadata or {},
        }
        inputs_hash = content_hash(inputs)
        outputs_hash = content_hash(outputs)

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                """INSERT INTO audit_log
                   (timestamp, module, action, macro_regime, macro_confidence,
                    inputs_hash, outputs_hash, payload)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    datetime.now().isoformat(),
                    module,
                    action,
                    macro_regime,
                    macro_confidence,
                    inputs_hash,
                    outputs_hash,
                    json.dumps(
                        {"inputs": inputs, "outputs": outputs, "metadata": record["metadata"]},
                        cls=JsonEncoder, default=str,
                    ),
                ),
            )
            return cursor.lastrowid

    # ------------------------------------------------------------------
    def recent(self, n: int = 50, module: str | None = None) -> list[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            if module:
                rows = conn.execute(
                    "SELECT * FROM audit_log WHERE module = ? ORDER BY id DESC LIMIT ?",
                    (module, n),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?",
                    (n,),
                ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    def summary(self) -> dict:
        with sqlite3.connect(self.db_path) as conn:
            total = conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
            by_module = dict(
                conn.execute(
                    "SELECT module, COUNT(*) FROM audit_log GROUP BY module"
                ).fetchall()
            )
            by_regime = dict(
                conn.execute(
                    "SELECT macro_regime, COUNT(*) FROM audit_log "
                    "WHERE macro_regime IS NOT NULL GROUP BY macro_regime"
                ).fetchall()
            )
        return {
            "total_records": total,
            "by_module": by_module,
            "by_regime": by_regime,
        }

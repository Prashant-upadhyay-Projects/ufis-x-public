"""
Structured logging configuration.

Every module should use `get_logger(__name__)` rather than logging.getLogger directly,
so that configuration can be centralised here and so that file output is consistent.
"""
from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path

_configured = False
_log_file: Path | None = None

MAX_BYTES = 10 * 1024 * 1024   # 10 MB per file
BACKUP_COUNT = 3               # keep 3 rotations — bounded disk use


def _attach_file_handler(root: logging.Logger, log_file: str | Path,
                         fmt: logging.Formatter) -> None:
    """Add a rotating file handler if one is not already attached."""
    global _log_file
    log_path = Path(log_file)
    if any(isinstance(h, logging.FileHandler) for h in root.handlers):
        return
    log_path.parent.mkdir(parents=True, exist_ok=True)
    # Rotating rather than plain: an unbounded log is an outage waiting to happen.
    fh = logging.handlers.RotatingFileHandler(
        log_path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    _log_file = log_path


def _formatter() -> logging.Formatter:
    return logging.Formatter(
        "%(asctime)s | %(name)-30s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def configure_logging(level: str = "INFO", log_file: str | Path | None = None) -> None:
    """Configure root logger once. Safe to call repeatedly.

    If logging was already configured WITHOUT a file (the usual case — module-level
    `get_logger` calls run at import time, before an entry point can bootstrap from
    config) and a file is now requested, the handler is attached retroactively
    rather than silently dropped.
    """
    global _configured
    if _configured:
        if log_file:
            _attach_file_handler(logging.getLogger(), log_file, _formatter())
        return

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Remove default handlers (Streamlit, Jupyter, etc. add their own)
    for h in list(root.handlers):
        root.removeHandler(h)

    fmt = _formatter()

    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    root.addHandler(sh)

    if log_file:
        _attach_file_handler(root, log_file, fmt)

    # Quieten noisy third-party loggers
    for noisy in ("yfinance", "urllib3", "matplotlib", "PIL"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    _configured = True


def bootstrap_logging() -> Path | None:
    """Configure logging FROM CONFIG — call this once at every entry point.

    Without it, `get_logger` auto-configures with no arguments and logs go to
    stdout only, so `logging.log_to_file: true` in config.yaml silently does
    nothing and `logs/` stays empty. Returns the active log file, or None when
    file logging is disabled.
    """
    try:
        from src.utils.config import get_config, resolve_path
        cfg = get_config().logging
        level = str(cfg.get("level", "INFO"))
        if not cfg.get("log_to_file", False):
            configure_logging(level)
            return None
        path = resolve_path(str(cfg.get("log_file", "logs/ufis_x.log")))
        configure_logging(level, path)
        return path
    except Exception:  # noqa: BLE001 — logging must never break a run
        configure_logging()
        return None


def active_log_file() -> Path | None:
    """The file currently being written to, if any (used by the status command)."""
    return _log_file


def get_logger(name: str) -> logging.Logger:
    """Get a configured logger. Auto-configures on first call."""
    if not _configured:
        configure_logging()
    return logging.getLogger(name)

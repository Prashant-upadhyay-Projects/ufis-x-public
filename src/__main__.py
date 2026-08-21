"""
UFIS unified CLI — run the full Two-Brain + Tempo pipeline and emit artifacts.
=============================================================================

    python -m src                  # daily Japan briefing + thesis A/B, write artifacts
    python -m src --mode live      # live FRED+yfinance (synthetic fallback if no keys)
    python -m src --no-thesis      # skip the System A/B harness
    python -m src --stakes 100 --budget-ms 150   # drive the Tempo tier

Writes to artifacts/ufis_run_<timestamp>/:
    briefing.json    — the 5-pillar Japan investment briefing
    tempo_plan.json  — the Tempo execution plan (ran / skipped / why / budget) = audit trail
    thesis_ab.json   — System A vs System B comparison + narrative attribution
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from src import investment_engine, thesis_ab
from src.markets import list_profiles
from src.utils.logging_setup import bootstrap_logging, get_logger

logger = get_logger("ufis.cli")
ARTIFACTS = Path("artifacts")


def _write(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8")


def main(argv: list[str] | None = None) -> Path:
    ap = argparse.ArgumentParser(prog="ufis", description="UFIS — Two-Brain + Tempo pipeline")
    ap.add_argument("--mode", default="live", choices=["snapshot", "live"],
                    help="data source for all lanes (default: live; snapshot = deterministic offline)")
    ap.add_argument("--no-thesis", action="store_true", help="skip the System A/B harness")
    ap.add_argument("--stakes", type=float, default=5_000_000.0, help="decision stakes (£)")
    ap.add_argument("--budget-ms", type=float, default=10_000.0, help="Tempo latency budget (ms)")
    ap.add_argument("--market", default="japan", choices=list_profiles(),
                    help="which MarketProfile to brief on (default: japan)")
    args = ap.parse_args(argv)

    # Windows consoles default to cp1252, which can't encode the briefing arrows
    # (← → •) and used to crash the thesis print before artifacts were written.
    # Force UTF-8 so every run completes and writes all three artifacts.
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8")
            except Exception:
                pass

    # Logging must be configured FROM CONFIG before anything else runs, or
    # `log_to_file: true` silently writes nowhere.
    log_path = bootstrap_logging()

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = ARTIFACTS / f"ufis_run_{ts}"
    out.mkdir(parents=True, exist_ok=True)
    logger.info("UFIS run %s starting (market=%s, mode=%s, stakes=%.0f, budget=%.0fms)",
                ts, args.market, args.mode, args.stakes, args.budget_ms)

    # 1. Daily investment briefing (product surface, Tempo-governed).
    briefing = investment_engine.run_briefing(
        stakes_gbp=args.stakes, time_budget_ms=args.budget_ms, mode=args.mode,
        market=args.market)
    investment_engine._print(briefing)
    _write(out / "briefing.json", briefing.to_dict())
    _write(out / "tempo_plan.json", briefing.tempo_plan)

    # 2. Thesis A/B validation (optional).
    thesis_ran = False
    if not args.no_thesis:
        results = thesis_ab.run_all()
        for r in results:
            thesis_ab._print(r)
        _write(out / "thesis_ab.json", [r.to_dict() for r in results])
        thesis_ran = True

    # 3. Scheduled monitoring — enforced opportunistically. There is no cron
    #    here, so the cadence is met by asking, on each run, whether a check is
    #    due. A system that is never run needs no monitoring; one run daily gets
    #    checked weekly.
    from src.monitoring.runner import run_if_due
    monitoring = run_if_due()
    if monitoring.get("ran"):
        logger.info("scheduled monitoring ran: drift=%s thresholds=%s",
                    monitoring.get("drift", {}).get("status"),
                    monitoring.get("threshold_staleness", {}).get("status"))

    # 4. Governance: one audit row per run, and a manifest tying every record
    #    for this run together (logs, artifacts, audit rows, memory episode).
    audit_id = _audit_run(args, briefing)
    _write(out / "manifest.json", _manifest(ts, out, args, briefing,
                                            log_path, audit_id, thesis_ran))

    print(f"\nArtifacts (audit trail) written to: {out}")
    logger.info("UFIS run complete — artifacts at %s", out)
    return out


def _audit_run(args, briefing) -> int | None:
    """Record the run in the governance audit log. Never breaks a briefing."""
    try:
        from src.governance.audit_log import AuditLogger
        return AuditLogger().log(
            module="briefing",
            action="run",
            inputs={"mode": args.mode, "stakes_gbp": args.stakes,
                    "time_budget_ms": args.budget_ms},
            outputs={"regime": briefing.regime,
                     "friction": briefing.friction,
                     "macro_stress": briefing.macro_stress,
                     "n_alerts": len(briefing.alerts),
                     "n_active_pillars": sum(1 for p in briefing.pillars if p.active)},
            macro_regime=briefing.regime,
            macro_confidence=(briefing.memory or {}).get("causal_confidence"),
            metadata={"data_source": briefing.tempo_plan.get("data_source"),
                      "tier": briefing.tempo_plan.get("tier")},
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("audit log skipped (%s: %s)", type(e).__name__, e)
        return None


def _manifest(ts, out, args, briefing, log_path, audit_id, thesis_ran) -> dict:
    """The per-run index: what ran, on what data, and where every record landed."""
    try:
        from src.utils.config import get_config
        version = str(get_config().project.version)
    except Exception:  # noqa: BLE001
        version = "unknown"
    mem = briefing.memory or {}
    return {
        "run_id": ts,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "version": version,
        "mode": args.mode,
        "stakes_gbp": args.stakes,
        "time_budget_ms": args.budget_ms,
        "data_source": briefing.tempo_plan.get("data_source"),
        "regime": briefing.regime,
        "friction": briefing.friction,
        "macro_stress": briefing.macro_stress,
        "tempo": {k: briefing.tempo_plan.get(k) for k in ("tier", "ran", "skipped", "spent_ms")},
        "memory": {"episode_id": mem.get("episode_id"),
                   "concentration_risk": mem.get("concentration_risk"),
                   "effective_bets": mem.get("effective_bets"),
                   "concentration_basis": mem.get("concentration_basis"),
                   "n_analogues": len(mem.get("analogues", []))},
        "records": {
            "artifacts": sorted(p.name for p in out.glob("*.json")),
            "log_file": str(log_path) if log_path else None,
            "audit_row_id": audit_id,
            "thesis_ab_ran": thesis_ran,
        },
    }


if __name__ == "__main__":
    main()

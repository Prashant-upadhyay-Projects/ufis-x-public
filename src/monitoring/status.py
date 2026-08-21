"""
System health — one command that reads every record UFIS keeps.

    python -m src.monitoring.status

Logs, audit rows, run manifests, memory state, and every ratchet ledger live in
different places by necessity. This reads all of them and answers the only
question that matters operationally: is the system actually recording what it
claims to record? It exits non-zero when a hard check fails, so it doubles as a
smoke test.

Deliberately honest: subsystems that are configured but not actually running are
reported as NOT SCHEDULED rather than quietly omitted.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from src.utils.config import get_config, resolve_path

OK, WARN, FAIL = "OK", "WARN", "FAIL"


def _fmt_bytes(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f}{unit}"
        n /= 1024.0
    return f"{n:.0f}TB"


def _age(ts: float) -> str:
    delta = datetime.now() - datetime.fromtimestamp(ts)
    if delta.days:
        return f"{delta.days}d ago"
    h = delta.seconds // 3600
    return f"{h}h ago" if h else f"{max(delta.seconds // 60, 1)}m ago"


# ---------------------------------------------------------------------------
def check_logging() -> tuple[str, list[str]]:
    cfg = get_config().logging
    want_file = bool(cfg.get("log_to_file", False))
    path = resolve_path(str(cfg.get("log_file", "logs/ufis_x.log")))
    lines = [f"level={cfg.get('level', 'INFO')}  log_to_file={want_file}  path={path.name}"]

    if not want_file:
        return OK, lines + ["file logging disabled in config"]
    if not path.exists():
        return FAIL, lines + ["log file MISSING though log_to_file is true — "
                              "is bootstrap_logging() called at the entry point?"]

    st = path.stat()
    tail = path.read_text(encoding="utf-8", errors="replace").splitlines()[-400:]
    errs = sum(1 for ln in tail if "| ERROR" in ln)
    warns = sum(1 for ln in tail if "| WARNING" in ln)
    rotations = len(list(path.parent.glob(path.name + ".*")))
    lines.append(f"size={_fmt_bytes(st.st_size)}  written={_age(st.st_mtime)}  "
                 f"rotations={rotations}")
    lines.append(f"last 400 lines: {errs} errors, {warns} warnings")
    if st.st_size == 0:
        return FAIL, lines + ["log file is EMPTY"]
    return (WARN if errs else OK), lines


def check_audit() -> tuple[str, list[str]]:
    db = resolve_path("artifacts") / "audit" / "audit_log.db"
    if not db.exists():
        return FAIL, [f"audit DB missing at {db} — the live path is not writing governance records"]
    try:
        from src.governance.audit_log import AuditLogger
        s = AuditLogger(db).summary()
        recent = AuditLogger(db).recent(1)
    except Exception as e:  # noqa: BLE001
        return FAIL, [f"audit DB unreadable: {type(e).__name__}: {e}"]

    lines = [f"rows={s['total_records']}  by_module={s['by_module']}",
             f"by_regime={s['by_regime']}"]
    if recent:
        lines.append(f"latest: {recent[0]['module']}/{recent[0]['action']} "
                     f"at {recent[0]['timestamp'][:19]}")
    return (OK if s["total_records"] else WARN), lines


def check_runs(n: int = 3) -> tuple[str, list[str]]:
    root = resolve_path("artifacts")
    runs = sorted(root.glob("ufis_run_*"), key=lambda p: p.name, reverse=True)
    if not runs:
        return WARN, ["no runs recorded yet"]

    lines = [f"{len(runs)} runs on disk"]
    n_manifest = 0
    for r in runs[:n]:
        mf = r / "manifest.json"
        if mf.exists():
            n_manifest += 1
            m = json.loads(mf.read_text(encoding="utf-8"))
            mem = m.get("memory", {})
            lines.append(f"  {m['run_id']}  {m.get('mode'):8} {m.get('regime'):14} "
                         f"conc={mem.get('concentration_risk')} "
                         f"audit_row={m.get('records', {}).get('audit_row_id')}")
        else:
            lines.append(f"  {r.name}  (pre-manifest run)")
    total_manifests = sum(1 for r in runs if (r / "manifest.json").exists())
    lines.append(f"{total_manifests}/{len(runs)} runs carry a manifest")
    return OK, lines


def check_memory() -> tuple[str, list[str]]:
    try:
        from src.memory.store import RegimeMemory
        mem = RegimeMemory()
    except Exception as e:  # noqa: BLE001
        return FAIL, [f"memory store unreadable: {type(e).__name__}: {e}"]
    if not mem.episodes:
        return WARN, ["memory store empty — run `seed_core()` or a briefing"]

    s = mem.stats()
    lines = [f"episodes={s['n_episodes']}  tiers={s['by_tier']}",
             f"with_outcome={s['n_with_outcome']}  evicted={s['n_evicted']}"]

    gate = resolve_path("artifacts") / "memory" / "baseline.json"
    if gate.exists():
        steps = json.loads(gate.read_text(encoding="utf-8")).get("steps", {})
        locked = steps.get("_locked", {})
        lines.append(f"recall gate: recall@k={locked.get('recall_at_k')}  "
                     f"steps_locked={[k for k in steps if not k.startswith('_')]}")
    else:
        lines.append("no recall-gate baseline recorded")
    return OK, lines


def check_ledgers() -> tuple[str, list[str]]:
    """Every ratchet ledger in the project, wherever it lives."""
    root = resolve_path(".")
    candidates = [
        ("memory", root / "artifacts" / "memory" / "ledger.md"),
        ("alphasphere:main", root.parent / "Aphasphere" / "eval" / "ledger.md"),
        ("alphasphere:rep2010", root.parent / "Aphasphere" / "eval" / "ledger_rep2010.md"),
    ]
    lines, found = [], 0
    for name, path in candidates:
        if not path.exists():
            lines.append(f"  {name:22} (absent)")
            continue
        found += 1
        entries = [ln for ln in path.read_text(encoding="utf-8").splitlines()
                   if ln.startswith("- ")]
        last = entries[-1] if entries else "(empty)"
        lines.append(f"  {name:22} {len(entries):2d} clicks · last: {last[2:110]}")
    return (OK if found else WARN), [f"{found}/{len(candidates)} ledgers present"] + lines


def check_monitoring() -> tuple[str, list[str]]:
    """Scheduled drift / calibration — is the cadence actually being met?"""
    from src.monitoring import runner

    cadence = runner.cadence_days()
    prev, nxt = runner.last_run(), runner.next_due()
    lines = [f"cadence: every {cadence} days"]

    if prev is None:
        return FAIL, lines + ["NEVER RUN — `python -m src.monitoring.runner --force`"]

    overdue = runner.is_due()
    lines.append(f"last run: {prev.isoformat(timespec='minutes')} ({_age(prev.timestamp())})")
    lines.append(f"next due: {nxt.isoformat(timespec='minutes') if nxt else 'now'}"
                 + ("  — OVERDUE" if overdue else ""))

    try:
        marker = json.loads(runner.MARKER.read_text(encoding="utf-8"))
        for key in ("data_quality", "drift", "threshold_staleness", "calibration"):
            if key in marker:
                lines.append(f"  {key:22} {marker[key]}")
        # Stale thresholds are a real finding, not noise — surface them here.
        if marker.get("threshold_staleness") == "STALE":
            lines.append("  ! thresholds no longer discriminate — see the latest "
                         "artifacts/monitoring report")
        if marker.get("data_quality") == "DEGRADED":
            return FAIL, lines + ["  ! data quality DEGRADED — pipeline health issue"]
    except Exception:  # noqa: BLE001
        lines.append("  (marker unreadable)")

    reports = sorted((resolve_path("artifacts") / "monitoring").glob("monitoring_*.json"))
    lines.append(f"reports on disk: {len(reports)}")
    return (WARN if overdue else OK), lines


# ---------------------------------------------------------------------------
SECTIONS = [
    ("LOGGING", check_logging, True),
    ("AUDIT", check_audit, True),
    ("RUNS", check_runs, False),
    ("MEMORY", check_memory, False),
    ("RATCHET LEDGERS", check_ledgers, False),
    ("MONITORING", check_monitoring, False),
]


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass

    print("\n" + "=" * 74)
    print(f"  UFIS SYSTEM STATUS   {datetime.now().isoformat(timespec='seconds')}")
    print("=" * 74)

    hard_fail = False
    for title, fn, is_hard in SECTIONS:
        try:
            state, lines = fn()
        except Exception as e:  # noqa: BLE001
            state, lines = FAIL, [f"check raised {type(e).__name__}: {e}"]
        if state == FAIL and is_hard:
            hard_fail = True
        print(f"\n[{state:4}] {title}")
        for ln in lines:
            print(f"       {ln}")

    print("\n" + "=" * 74)
    print("  FAIL on a hard check = the system is not recording what it claims."
          if hard_fail else "  All hard checks passed.")
    print("=" * 74)
    return 1 if hard_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())

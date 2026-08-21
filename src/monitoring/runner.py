"""
Scheduled drift and calibration — the cadence, actually enforced.

`configs/config.yaml :: governance.drift_check_frequency_days` has always said 7,
and nothing has ever read it. The machinery existed (`DriftMonitor`,
`calibration_metrics`) but no runner invoked it, so the status command honestly
reported NOT SCHEDULED. This module is that runner.

    python -m src.monitoring.runner            # run if due
    python -m src.monitoring.runner --force     # run regardless
    python -m src.monitoring.runner --status    # when is the next one due?

SCHEDULING WITHOUT A SCHEDULER
------------------------------
There is no cron here, and adding a daemon to a system that runs on demand would
be more moving parts than the problem deserves. Instead the cadence is enforced
opportunistically: every pipeline run asks "is a check due?" and performs one if
so. A system that is never run needs no monitoring; a system that is run daily
gets checked weekly. `--force` covers the rest.

WHAT IS ACTUALLY CHECKED
------------------------
Drift: the macro features the regime classifier consumes, comparing a reference
window against the recent window. If the inputs the thresholds were calibrated
against have moved, the regime labels mean something different than they used to
— which is the failure mode that matters here.

Calibration: whether the system's confidence tracks its realised outcomes, using
matured memory episodes. With few matured episodes this reports INSUFFICIENT
rather than a number, because a calibration curve over five points is decoration.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from src.monitoring.calibration import calibration_metrics
from src.monitoring.drift import DriftMonitor
from src.utils.config import get_config, resolve_path
from src.utils.logging_setup import bootstrap_logging, get_logger

logger = get_logger(__name__)

MONITOR_DIR = resolve_path("artifacts") / "monitoring"
MARKER = MONITOR_DIR / "last_run.json"

# Features the regime classifier actually reads. Drift in these is what makes a
# calibrated threshold stop meaning what it meant.
WATCHED_FEATURES = ["vix", "jpy_30d_chg", "jp_10yr", "rate_diff_bps",
                    "jpy_vol_30d", "rate_diff_velocity", "jgb_velocity"]

RECENT_WINDOW_DAYS = 90
MIN_EPISODES_FOR_CALIBRATION = 20


# ---------------------------------------------------------------------------
def cadence_days() -> int:
    try:
        return int(get_config().governance.get("drift_check_frequency_days", 7))
    except Exception:  # noqa: BLE001
        return 7


def last_run() -> datetime | None:
    if not MARKER.exists():
        return None
    try:
        return datetime.fromisoformat(json.loads(MARKER.read_text(encoding="utf-8"))["at"])
    except Exception:  # noqa: BLE001
        return None


def is_due(now: datetime | None = None) -> bool:
    prev = last_run()
    if prev is None:
        return True
    return ((now or datetime.now()) - prev) >= timedelta(days=cadence_days())


def next_due() -> datetime | None:
    prev = last_run()
    return prev + timedelta(days=cadence_days()) if prev else None


# ---------------------------------------------------------------------------
def run_drift_check() -> dict:
    """Compare recent macro features against their own history."""
    from src.macro_engine.engine import MacroEngine

    frame, _ = MacroEngine().run(persist=False)
    frame.index = pd.to_datetime(frame.index)
    feats = [f for f in WATCHED_FEATURES if f in frame.columns]
    if not feats or len(frame) < 200:
        return {"status": "INSUFFICIENT",
                "reason": f"{len(frame)} rows, {len(feats)} watched features available"}

    cutoff = frame.index.max() - pd.Timedelta(days=RECENT_WINDOW_DAYS)
    reference, current = frame[frame.index <= cutoff][feats], frame[frame.index > cutoff][feats]
    if len(reference) < 100 or len(current) < 20:
        return {"status": "INSUFFICIENT",
                "reason": f"reference={len(reference)} current={len(current)} rows"}

    monitor = DriftMonitor()
    report = monitor.compare(reference, current, features=feats)
    path = monitor.persist(report, name="macro_drift")

    drifted = [r.feature for r in report.feature_results if r.drift_detected]
    shifts = {f: {"reference_mean": round(float(reference[f].mean()), 4),
                  "recent_mean": round(float(current[f].mean()), 4)} for f in feats}
    return {
        "status": "OK" if report.overall_severity == "none" else report.overall_severity.upper(),
        "overall_severity": report.overall_severity,
        "interpretation": (
            "Level shift in trending macro series is EXPECTED and is not evidence of a "
            "pipeline fault — it means the world moved. Treat it as a signal that "
            "thresholds calibrated on the reference period may be stale (see "
            "threshold_staleness). Use data_quality to judge pipeline health."),
        "level_shifts": shifts,
        "n_features_tested": report.n_features_tested,
        "n_features_drifted": report.n_features_drifted,
        "drifted_features": drifted,
        "reference_window": f"{reference.index.min().date()} -> {reference.index.max().date()}",
        "current_window": f"{current.index.min().date()} -> {current.index.max().date()}",
        "per_feature": [{"feature": r.feature, "psi": r.psi, "ks_p": r.ks_pvalue,
                         "severity": r.severity} for r in report.feature_results],
        "report_path": str(path),
    }


def run_threshold_staleness(market: str = "japan") -> dict:
    """Are this market's regime thresholds still meaningful for current levels?

    A threshold calibrated when JGB yields averaged 1.5% behaves very differently
    once they average 2.6%: it stops discriminating and starts firing
    permanently. That is the failure mode drift monitoring exists to catch here,
    and it is far more actionable than a generic 'distribution changed'.

    Percentile-threshold markets are checked against their OWN resolved levels,
    which is the point of the design: a rolling quantile cannot drift out of the
    distribution it is drawn from. Running this on both markets side by side is
    the evidence for the relative-threshold choice — see docs/UK_PORT.md.
    """
    from src.markets import get_profile

    profile = get_profile(market)
    if profile.id == "japan":
        from src.macro_engine.engine import MacroEngine
        frame, _ = MacroEngine().run(persist=False)
    else:
        import datetime as _dt

        from src.markets.frame import build_macro_frame
        end = _dt.date.today().isoformat()
        start = (_dt.date.today() - _dt.timedelta(days=365 * 12)).isoformat()
        frame = build_macro_frame(profile, start, end)
    frame.index = pd.to_datetime(frame.index)
    recent = frame[frame.index > frame.index.max() - pd.Timedelta(days=RECENT_WINDOW_DAYS)]
    if recent.empty:
        return {"status": "INSUFFICIENT", "reason": "no recent rows", "market": profile.id}

    if profile.thresholds.mode == "percentile":
        from src.markets.frame import as_classifier_thresholds, percentile_thresholds
        th = as_classifier_thresholds(percentile_thresholds(frame, profile))
    else:
        th = get_config().macro_engine.thresholds
    checks = [
        ("jgb_10yr_crisis_pct", float(th.jgb_10yr_crisis_pct), "jp_10yr", "above"),
        ("jgb_10yr_spike_pct", float(th.jgb_10yr_spike_pct), "jp_10yr", "above"),
        ("vix_stress", float(th.vix_stress), "vix", "above"),
        ("vix_unwind", float(th.vix_unwind), "vix", "above"),
    ]
    # An ABSOLUTE threshold is asked "do you still discriminate right now?" —
    # firing on every recent day or none means the level has drifted out of the
    # market it was calibrated against.
    #
    # A PERCENTILE threshold cannot drift out of its own distribution, so that
    # question is not meaningful for it: a 95th-percentile trigger is SUPPOSED
    # to be silent through a calm quarter, and scoring that as "never firing"
    # measures the weather, not the instrument. The right question is
    # calibration — over the window it is drawn from, does it fire at about the
    # rate it was designed to? Both figures are reported either way.
    percentile_mode = profile.thresholds.mode == "percentile"
    designed = {}
    if percentile_mode:
        from src.markets.frame import THRESHOLD_ALIAS
        designed = {THRESHOLD_ALIAS[k]: v for k, v in profile.thresholds.values.items()
                    if k in THRESHOLD_ALIAS}
    window = frame.tail(profile.thresholds.lookback_days) if percentile_mode else recent

    findings, stale = [], []
    for name, value, col, direction in checks:
        if col not in recent.columns:
            continue
        series = recent[col].dropna()
        if series.empty:
            continue

        def _frac(s):
            return float((s >= value).mean() if direction == "above" else (s <= value).mean())

        frac = _frac(series)
        entry = {"threshold": name, "value": round(value, 4), "feature": col,
                 "fraction_of_recent_days_triggered": round(frac, 3),
                 "recent_mean": round(float(series.mean()), 4)}

        if percentile_mode and name in designed:
            # "above" a q-quantile should fire (1 - q) of the time.
            expect = 1.0 - float(designed[name])
            actual = _frac(window[col].dropna())
            tol = max(0.05, 0.5 * expect)
            entry.update(designed_fire_rate=round(expect, 3),
                         actual_fire_rate_over_lookback=round(actual, 3),
                         lookback_days=profile.thresholds.lookback_days)
            if abs(actual - expect) <= tol:
                entry["verdict"] = (f"healthy — fires {actual:.1%} over its own window "
                                    f"against a {expect:.1%} design")
            else:
                entry["verdict"] = (f"MISCALIBRATED — fires {actual:.1%} over its own "
                                    f"window against a {expect:.1%} design")
                stale.append(name)
        else:
            if frac >= 0.95:
                entry["verdict"] = "ALWAYS FIRING — threshold sits below the current normal range"
                stale.append(name)
            elif frac <= 0.005:
                entry["verdict"] = "NEVER FIRING — threshold is far outside the current range"
                stale.append(name)
            else:
                entry["verdict"] = "healthy"
        findings.append(entry)

    return {"status": "STALE" if stale else "OK",
            "market": profile.id,
            "threshold_mode": profile.thresholds.mode,
            "stale_thresholds": stale,
            "findings": findings,
            "note": ("A threshold that fires on ~every day (or no day) no longer "
                     "discriminates; recalibrate or make it relative to a rolling level.")}


def run_data_quality_check() -> dict:
    """Pipeline health — the thing a level shift does NOT tell you."""
    from src.macro_engine.engine import MacroEngine

    frame, _ = MacroEngine().run(persist=False)
    frame.index = pd.to_datetime(frame.index)
    feats = [f for f in WATCHED_FEATURES if f in frame.columns]
    recent = frame[frame.index > frame.index.max() - pd.Timedelta(days=RECENT_WINDOW_DAYS)]

    staleness_days = int((pd.Timestamp.today().normalize() - frame.index.max()).days)
    missing_pct = round(float(recent[feats].isna().mean().mean()) * 100, 3)
    # A series that never moves is the classic signature of a broken/frozen feed.
    frozen = [f for f in feats if recent[f].dropna().nunique() <= 1]

    problems = []
    if staleness_days > 5:
        problems.append(f"data is {staleness_days} days stale")
    if missing_pct > 2.0:
        problems.append(f"{missing_pct}% missing in the recent window")
    if frozen:
        problems.append(f"frozen (constant) series: {frozen}")

    return {"status": "OK" if not problems else "DEGRADED",
            "latest_data_date": str(frame.index.max().date()),
            "staleness_days": staleness_days,
            "missing_pct_recent": missing_pct,
            "frozen_features": frozen,
            "n_rows": len(frame),
            "problems": problems}


def run_calibration_check() -> dict:
    """Does the system's confidence track its realised outcomes?

    Uses matured memory episodes: conviction as the predicted probability, and
    'the posture made money' as the outcome. Reports INSUFFICIENT rather than
    fabricating a curve from a handful of points.
    """
    from src.memory.store import RegimeMemory

    mem = RegimeMemory()
    matured = [e for e in mem.episodes.values()
               if e.outcome and isinstance(e.outcome.get("forward_return"), (int, float))]
    if len(matured) < MIN_EPISODES_FOR_CALIBRATION:
        return {"status": "INSUFFICIENT",
                "n_matured_episodes": len(matured),
                "required": MIN_EPISODES_FOR_CALIBRATION,
                "reason": ("too few episodes with realised outcomes — a calibration curve "
                           "over this many points would be decoration, not evidence"),
                "note": "episodes mature ~60 days after they are written"}

    y_proba = np.array([float(e.conviction) for e in matured])
    y_true = np.array([1 if float(e.outcome["forward_return"]) > 0 else 0 for e in matured])
    res = calibration_metrics(y_true, y_proba, n_bins=int(
        get_config().governance.get("calibration_bins", 10)))

    out_dir = resolve_path("artifacts") / "calibration"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"calibration_{datetime.now():%Y%m%d_%H%M%S}.json"
    payload = {"n_episodes": len(matured), "brier_score": res.brier_score, "ece": res.ece,
               "mean_predicted": res.mean_predicted, "mean_observed": res.mean_observed,
               "bin_counts": res.bin_counts}
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    return {"status": "OK", "n_episodes": len(matured),
            "brier_score": res.brier_score, "ece": res.ece,
            "report_path": str(path)}


# ---------------------------------------------------------------------------
def run_all(force: bool = False, now: datetime | None = None,
            market: str = "japan") -> dict:
    """Run the scheduled checks if due (or forced). Never raises into a caller —
    monitoring must not be able to break the thing it monitors."""
    now = now or datetime.now()
    if not force and not is_due(now):
        nxt = next_due()
        return {"ran": False, "reason": "not due",
                "next_due": nxt.isoformat(timespec="seconds") if nxt else None}

    result = {"ran": True, "at": now.isoformat(timespec="seconds"),
              "market": market, "cadence_days": cadence_days()}
    for key, fn in (("data_quality", run_data_quality_check),
                    ("drift", run_drift_check),
                    ("threshold_staleness",
                     lambda: run_threshold_staleness(market)),
                    ("calibration", run_calibration_check)):
        try:
            result[key] = fn()
        except Exception as e:  # noqa: BLE001
            logger.warning("%s check failed: %s", key, e)
            result[key] = {"status": "ERROR", "error": f"{type(e).__name__}: {e}"}

    MONITOR_DIR.mkdir(parents=True, exist_ok=True)
    MARKER.write_text(json.dumps({"at": result["at"], **{
        k: result[k].get("status") for k in
        ("data_quality", "drift", "threshold_staleness", "calibration")}}, indent=2),
        encoding="utf-8")
    (MONITOR_DIR / f"monitoring_{now:%Y%m%d_%H%M%S}.json").write_text(
        json.dumps(result, indent=2, default=str), encoding="utf-8")

    logger.info("monitoring run complete — data_quality=%s drift=%s thresholds=%s calibration=%s",
                result["data_quality"].get("status"), result["drift"].get("status"),
                result["threshold_staleness"].get("status"), result["calibration"].get("status"))
    return result


def run_if_due() -> dict:
    """Opportunistic hook for pipeline entry points. Silent when not due."""
    try:
        return run_all(force=False)
    except Exception as e:  # noqa: BLE001
        logger.warning("scheduled monitoring skipped (%s)", type(e).__name__)
        return {"ran": False, "reason": f"error: {type(e).__name__}"}


# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ufis-monitoring")
    ap.add_argument("--force", action="store_true", help="run even if not due")
    ap.add_argument("--market", default="japan",
                    help="market whose thresholds to health-check")
    ap.add_argument("--status", action="store_true", help="report schedule only")
    args = ap.parse_args(argv)

    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8")
            except Exception:
                pass
    bootstrap_logging()

    if args.status:
        prev, nxt = last_run(), next_due()
        print(f"\n  cadence      : every {cadence_days()} days")
        print(f"  last run     : {prev.isoformat(timespec='seconds') if prev else 'never'}")
        print(f"  next due     : {nxt.isoformat(timespec='seconds') if nxt else 'now (never run)'}")
        print(f"  due now      : {is_due()}")
        return 0

    res = run_all(force=args.force, market=args.market)
    if not res.get("ran"):
        print(f"\n  Not due — next check {res.get('next_due')}. Use --force to override.")
        return 0

    print("\n" + "=" * 74)
    print(f"  UFIS SCHEDULED MONITORING   {res['at']}   (every {res['cadence_days']}d)")
    print("=" * 74)

    q = res["data_quality"]
    print(f"\n[{q.get('status'):12}] DATA QUALITY — is the pipeline healthy?")
    if q.get("status") in ("OK", "DEGRADED"):
        print(f"       latest {q['latest_data_date']} ({q['staleness_days']}d old) · "
              f"{q['missing_pct_recent']}% missing · {q['n_rows']} rows")
        for p in q.get("problems", []):
            print(f"       ! {p}")
    else:
        print(f"       {q.get('error')}")

    d = res["drift"]
    print(f"\n[{d.get('status'):12}] DRIFT — macro feature distributions")
    if d.get("status") in ("OK", "MINOR", "MAJOR"):
        print(f"       reference {d['reference_window']}  ->  current {d['current_window']}")
        print(f"       {d['n_features_drifted']}/{d['n_features_tested']} features shifted"
              + (f": {', '.join(d['drifted_features'])}" if d["drifted_features"] else ""))
        for f in d["per_feature"]:
            sh = d.get("level_shifts", {}).get(f["feature"], {})
            move = (f"  {sh.get('reference_mean')} -> {sh.get('recent_mean')}"
                    if sh else "")
            print(f"         {f['feature']:22} PSI {f['psi']:>8.4f}  {f['severity']}{move}")
        print(f"       NOTE: {d['interpretation']}")
    else:
        print(f"       {d.get('reason') or d.get('error')}")

    t = res["threshold_staleness"]
    print(f"\n[{t.get('status'):12}] THRESHOLD STALENESS — do the thresholds still discriminate?")
    if t.get("status") in ("OK", "STALE"):
        for f in t["findings"]:
            print(f"       {f['threshold']:22} {f['value']:>7} vs recent mean "
                  f"{f['recent_mean']:>8}  fires {f['fraction_of_recent_days_triggered']:>6.1%}"
                  f"  {f['verdict']}")
        if t["stale_thresholds"]:
            print(f"       ! stale: {', '.join(t['stale_thresholds'])}")
            print(f"       {t['note']}")
    else:
        print(f"       {t.get('reason') or t.get('error')}")

    c = res["calibration"]
    print(f"\n[{c.get('status'):12}] CALIBRATION — confidence vs realised outcomes")
    if c.get("status") == "OK":
        print(f"       {c['n_episodes']} episodes · Brier {c['brier_score']} · ECE {c['ece']}")
    else:
        print(f"       {c.get('reason') or c.get('error')}")
        if "n_matured_episodes" in c:
            print(f"       {c['n_matured_episodes']}/{c['required']} matured episodes")

    print("\n" + "=" * 74)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

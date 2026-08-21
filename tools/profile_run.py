"""
Measure where UFIS actually spends time and memory.

Written because an optimisation plan built on assumption is worthless. Every
number in docs/PERFORMANCE.md comes from this script; re-run it after any change
that could plausibly move the cost profile.

    python tools/profile_run.py [--mode live|snapshot] [--repeat N]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import tracemalloc
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

RESULTS: list[dict] = []


@contextmanager
def stage(name: str, note: str = ""):
    tracemalloc.start()
    t0 = time.perf_counter()
    try:
        yield
    finally:
        ms = (time.perf_counter() - t0) * 1000.0
        cur, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        RESULTS.append({"stage": name, "ms": round(ms, 1),
                        "peak_mb": round(peak / 1024 / 1024, 2), "note": note})
        print(f"  {name:34} {ms:9.1f} ms   peak {peak/1024/1024:6.2f} MB  {note}")


def profile(mode: str) -> dict:
    print(f"\n=== profiling mode={mode} ===")

    global fusion, investment_engine, narrative_brain, numerical_brain
    with stage("import: core modules"):
        from src import fusion, investment_engine, narrative_brain, numerical_brain  # noqa

    with stage("config load"):
        from src.utils.config import get_config
        get_config()

    with stage("numerical brain (regime)", "FRED+yfinance in live mode"):
        macro = numerical_brain.build_macro_state(mode)

    with stage("structured releases"):
        if mode == "live":
            from src import live_feeds
            releases, yields = live_feeds.live_structured()
        else:
            releases, yields = fusion._load_snapshot_structured()

    with stage("narrative corpus fetch", "RSS network I/O" if mode == "live" else "disk"):
        if mode == "live":
            from src import live_feeds
            corpus = live_feeds.live_corpus()
        else:
            corpus = None

    with stage("narrative brain (6 IFL engines)", "TF-IDF, lexicons, JSD"):
        ifl = narrative_brain.build_ifl_state(
            macro_state=fusion.macro_state_to_dict(macro),
            releases=releases, yields=yields, corpus=corpus)

    with stage("fusion (ACL)"):
        fr = fusion.fuse(macro, ifl)

    with stage("memory: load store"):
        from src.memory.store import RegimeMemory
        mem = RegimeMemory()
        if not mem.episodes:
            mem.seed_core()

    with stage("memory: recall k=3", f"{len(mem.episodes)} episodes"):
        mem.recall({"vix": macro.vix, "jpy_30d_change": macro.jpy_30d_change,
                    "jp_10yr": macro.jgb_10yr_yield, "rate_pressure": macro.rate_pressure},
                   fr.fused_regime, k=3)

    with stage("memory: concentration risk", "correlation matrix of instruments"):
        from src.memory.coordinates import concentration_risk
        concentration_risk([1, 5], fr.fused_regime)

    with stage("pillar evaluation (5 pillars)"):
        [investment_engine.evaluate_pillar(p, fr) for p in investment_engine.PILLARS]

    return {"mode": mode, "stages": list(RESULTS)}


def footprint() -> dict:
    """On-disk and in-memory size of the things that grow over time."""
    root = ROOT

    def size(p: Path) -> float:
        if not p.exists():
            return 0.0
        if p.is_file():
            return p.stat().st_size / 1024 / 1024
        return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / 1024 / 1024

    runs = list((root / "artifacts").glob("ufis_run_*"))
    return {
        "memory_store_mb": round(size(root / "data" / "embeddings" / "regime_memory.json"), 3),
        "audit_db_mb": round(size(root / "artifacts" / "audit" / "audit_log.db"), 3),
        "log_mb": round(size(root / "logs"), 3),
        "artifacts_total_mb": round(size(root / "artifacts"), 2),
        "n_runs": len(runs),
        "mb_per_run": round(size(root / "artifacts") / max(len(runs), 1), 3),
        "raw_cache_mb": round(size(root / "data" / "raw"), 2),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="live", choices=["live", "snapshot"])
    args = ap.parse_args()

    t0 = time.perf_counter()
    out = profile(args.mode)
    total = (time.perf_counter() - t0) * 1000.0

    print(f"\n  {'TOTAL':34} {total:9.1f} ms")
    out["total_ms"] = round(total, 1)
    out["footprint"] = footprint()

    print("\n=== footprint ===")
    for k, v in out["footprint"].items():
        print(f"  {k:24} {v}")

    # Tempo gates lanes on these estimates, so drift between model and reality is
    # a correctness problem, not a cosmetic one. Uses the mode/cache-aware model
    # (`estimate_lane_ms`), NOT the deprecated compute-only `LANE_COST_MS`.
    from src.tempo import _cache_is_warm, estimate_lane_ms
    warm = _cache_is_warm(args.mode)
    by_stage = {r["stage"]: r["ms"] for r in out["stages"]}
    print(f"\n=== Tempo cost model vs measured (mode={args.mode}, "
          f"cache={'warm' if warm else 'cold'}) ===")
    pairs = [("numerical_regime", "numerical brain (regime)"),
             ("macro_surprise", "structured releases"),
             ("narrative_friction", "narrative brain (6 IFL engines)")]
    for lane, stg in pairs:
        modelled = estimate_lane_ms(lane, args.mode, warm)
        measured = by_stage.get(stg, 0.0)
        ratio = measured / modelled if modelled else float("inf")
        print(f"  {lane:20} modelled {modelled:8.1f} ms   measured {measured:9.1f} ms"
              f"   x{ratio:,.2f}")
        out.setdefault("tempo_model_check", []).append(
            {"lane": lane, "modelled_ms": round(modelled, 1),
             "measured_ms": round(measured, 1), "ratio": round(ratio, 2)})

    dest = Path(__file__).resolve().parents[1] / "artifacts" / "profile.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nwrote {dest}")


if __name__ == "__main__":
    main()

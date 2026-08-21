"""
The ratchet gate for the memory layer.

Memory-internal steps are gated on RECALL QUALITY: given a world state, does the
store surface the historically correct analogue? A change that lowers recall is
reverted, never accepted. Agent/decision steps are gated separately on realised
performance (see `perf_gate`).

The fixtures below are deliberately the obvious cases. If a system cannot
retrieve 2008 when the world looks like 2008, nothing subtler it claims is worth
believing.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from src.memory.store import RegimeMemory
from src.utils.config import resolve_path

BASELINE = resolve_path("artifacts/memory") / "baseline.json"
LEDGER = resolve_path("artifacts/memory") / "ledger.md"

# (name, macro snapshot, regime, acceptable analogue years)
RECALL_FIXTURES: list[tuple[str, dict, str, set[int]]] = [
    ("aug_2024_carry_unwind",
     {"jpy_30d_change": -0.07, "vix": 38.0, "jp_10yr": 1.0, "rate_pressure": 0.6},
     "carry_unwind", {2024, 2008, 1998}),
    ("gfc_2008",
     {"jpy_30d_change": -0.15, "vix": 70.0, "jp_10yr": 1.5, "rate_pressure": 0.9},
     "fiscal_crisis", {2008, 1998, 2020}),
    ("covid_2020",
     {"jpy_30d_change": -0.03, "vix": 75.0, "jp_10yr": 0.0, "rate_pressure": 0.85},
     "fiscal_crisis", {2020, 2008, 1998}),
    ("calm_2019",
     {"jpy_30d_change": 0.01, "vix": 15.0, "jp_10yr": -0.1, "rate_pressure": 0.2},
     "carry_on", {2019}),
    ("taper_2013",
     {"jpy_30d_change": 0.05, "vix": 22.0, "jp_10yr": 0.9, "rate_pressure": 0.5},
     "carry_stress", {2013, 2019}),
]


def _year_of(ep) -> int:
    try:
        return int(str(ep.asof)[:4])
    except (TypeError, ValueError):
        return -1


def recall_quality(memory: RegimeMemory | None = None, k: int = 3) -> dict:
    """recall@k and mean reciprocal rank over the frozen fixtures."""
    memory = memory or RegimeMemory()
    if not memory.episodes:
        memory.seed_core()

    hits, rr, detail = 0, [], []
    for name, macro, regime, expected in RECALL_FIXTURES:
        got = memory.recall(macro, regime, k=k)
        years = [_year_of(ep) for ep, _, _ in got]
        hit = any(y in expected for y in years)
        hits += int(hit)
        rank = next((i + 1 for i, y in enumerate(years) if y in expected), None)
        rr.append(1.0 / rank if rank else 0.0)
        detail.append({"fixture": name, "top_years": years,
                       "expected": sorted(expected), "hit": hit, "rank": rank})

    return {"recall_at_k": round(hits / len(RECALL_FIXTURES), 4),
            "mrr": round(sum(rr) / len(rr), 4),
            "k": k,
            "n_fixtures": len(RECALL_FIXTURES),
            "detail": detail}


def perf_gate() -> dict:
    """Realised-performance gate for the agent/decision steps.

    Thin wrapper over the existing returns backtest so memory changes that touch
    the briefing are judged on Sharpe and drawdown, not on vibes.
    """
    from src.returns_backtest import run_for_asset
    results, meta = run_for_asset("^N225", start="2023-06-01")
    by_name = {r.name: r for r in results}
    return {"asset": meta["asset"], "window": meta["window"],
            "sharpe_de_risk": round(by_name["de_risk"].sharpe, 4),
            "max_dd_de_risk": round(by_name["de_risk"].max_drawdown, 4)}


# ---------------------------------------------------------------------------
def _load() -> dict:
    if BASELINE.exists():
        return json.loads(BASELINE.read_text(encoding="utf-8"))
    return {"steps": {}}


def click(step: str, metrics: dict, *, gate_key: str, higher_is_better: bool = True,
          tolerance: float = 0.0) -> dict:
    """Ratchet a step forward — only if the guarded metric did not regress.

    Returns the comparison. Raises on regression: the point of a ratchet is that
    it does not turn backwards.
    """
    state = _load()
    prev = state["steps"].get("_locked", {}).get(gate_key)
    now = metrics.get(gate_key)
    if prev is not None and now is not None:
        regressed = (now < prev - tolerance) if higher_is_better else (now > prev + tolerance)
        if regressed:
            raise RuntimeError(
                f"Ratchet REGRESSION at '{step}': {gate_key} {prev} -> {now}. "
                f"Revert and tune; the ledger does not accept a step backwards."
            )

    state["steps"][step] = {"at": datetime.now().isoformat(timespec="seconds"),
                            "metrics": metrics}
    locked = state["steps"].setdefault("_locked", {})
    if now is not None:
        locked[gate_key] = now
    BASELINE.parent.mkdir(parents=True, exist_ok=True)
    BASELINE.write_text(json.dumps(state, indent=2, default=str), encoding="utf-8")

    line = (f"- {datetime.now().isoformat(timespec='seconds')} · **{step}** · "
            f"{gate_key}={now} (prev {prev}) · {json.dumps({k: v for k, v in metrics.items() if k != 'detail'})[:220]}\n")
    header = "# UFIS memory — ratchet ledger\n\n" if not LEDGER.exists() else ""
    with LEDGER.open("a", encoding="utf-8") as f:
        f.write(header + line)
    print(f"[memory-ratchet] {step} locked — {gate_key}: {prev} -> {now}")
    return {"step": step, "gate": gate_key, "prev": prev, "now": now}

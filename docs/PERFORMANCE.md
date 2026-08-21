# UFIS — Latency, Space & the Case For (and Against) a Rewrite

**Measured 2026-07-31** on the live path. Every number here comes from
`tools/profile_run.py`; re-run it after any change that could move the profile.
Raw output: `artifacts/profile.json`.

---

## Summary

| Question | Answer |
|---|---|
| Are we within industry latency standards? | **Yes, by a wide margin** — for the class of system UFIS actually is |
| Is latency a problem? | **No.** Actual computation is ~2% of wall time |
| Would C++/Rust help the product path? | **No.** Best case ≈ 2% improvement (Amdahl's law) |
| Is space a problem? | **No.** ~7 KB per run; 10 years of daily runs ≈ 26 MB |
| Is there a real performance bug? | **Yes** — Tempo's lane cost model is wrong by up to 1,440× (§4) |
| Where *would* a faster language pay? | The **research** path, not the product path (§6) |

---

## 1. Measured baseline

### 1.1 Live mode — the production path

```
import: core modules              5,066 ms   (48.1%)   pandas / sklearn / numpy
structured releases (FRED)        2,881 ms   (27.3%)   network
narrative corpus fetch (RSS)      1,317 ms   (12.5%)   network
numerical brain (FRED+yfinance)   1,130 ms   (10.7%)   network
config load                          39 ms
narrative brain (6 IFL engines)      26 ms
memory: concentration risk           21 ms             (cache hit)
memory: load store                    6 ms
memory: recall k=3                    0.4 ms           11 episodes
fusion (ACL)                          0.1 ms
pillar evaluation (5 pillars)         0.1 ms
─────────────────────────────────────────────
TOTAL                            10,542 ms
```

### 1.2 Snapshot mode — no live feeds

```
import: core modules              4,728 ms   (80.4%)
memory: concentration risk          862 ms             (cache miss → price fetch)
narrative brain (6 IFL engines)     159 ms             (larger sample corpus)
config load                          37 ms
numerical brain                      30 ms             compute only
─────────────────────────────────────────────
TOTAL                             5,879 ms
```

### 1.3 The finding that matters

Isolating genuine computation from imports and network:

| Category | Cost | Share |
|---|---|---|
| Python/library **import** | ~4.7–5.1 s | 45–80% |
| **Network I/O** (FRED, yfinance, RSS) | ~5.3 s live | ~50% |
| **Actual computation** | **~0.2 s** | **~2%** |

The whole analytical apparatus — a four-state regime classifier, six NLP
friction engines, the ACL fusion, memory recall over the episode store, and five
pillar evaluations — costs **roughly 200 milliseconds combined**. Fusion itself
is 0.1 ms. Recall over the memory store is 0.4 ms.

The system is not compute-bound. It is import-bound and network-bound.

---

## 2. Are we within industry standards?

Latency expectations are meaningless without a category. Rough industry bands:

| Class | Typical budget | Usual stack |
|---|---|---|
| HFT / market making | 1–100 µs | FPGA, kernel bypass, hand-tuned C++ |
| Low-latency execution, SOR | 100 µs – 10 ms | C++, Rust, Java (tuned GC) |
| Systematic signal generation (intraday) | 10 ms – 1 s | C++, Java, Python + NumPy |
| **Risk / portfolio / regime analytics** | **seconds – minutes** | **Python, R, Java** |
| Research, EOD batch, daily briefing | minutes – hours | Python, notebooks, Spark |

**UFIS sits in the fourth and fifth bands.** It produces a daily briefing, its
decision horizon is days-to-weeks (swing), and its own backtest rebalances every
five trading days. Nothing about the product requires sub-second response.

**Verdict: comfortably within standard.** A 10.5-second live run against a
seconds-to-minutes budget is not merely acceptable — the Tempo layer's own DEEP
tier allots a 10-second budget, which the *decision logic* consumes 0.2 s of.

The honest framing: UFIS is a **research and risk-management system that happens
to be fast enough**, not a latency-sensitive execution system. Optimising it
toward microseconds would be optimising against its own purpose.

---

## 3. Amdahl's law, applied

If every line of UFIS computation were rewritten in perfectly optimised Rust and
ran in **zero** time:

```
live run:  10,542 ms → 10,342 ms      (1.9% faster)
```

That is the entire ceiling of a language rewrite on the product path. The
remaining 98% is `import pandas` and waiting for Yahoo Finance.

A rewrite is not a small win here — it is very nearly *no* win, at the cost of
losing the ecosystem (pandas, scikit-learn, UMAP, yfinance) that the system is
built out of.

---

## 4. Real finding — Tempo's cost model was wrong (FIXED 2026-07-31)

> **Status: fixed.** The section below documents the original diagnosis; the fix
> and its verification are at §4.1. Estimate-vs-measured error went from
> **1,440× to ~1.1×**.

`src/tempo.py :: LANE_COST_MS` drives lane gating: which lanes run, which are
skipped, and whether a decision escalates. Measured against reality on the live
path:

| Lane | Modelled | Measured (live) | Error |
|---|---|---|---|
| `numerical_regime` | 2 ms | **1,130 ms** | **565×** |
| `macro_surprise` | 2 ms | **2,881 ms** | **1,440×** |
| `narrative_friction` | 25 ms | 26 ms | 1.06× ✓ |

The diagnosis is precise: **`LANE_COST_MS` models computation, but on the live
path lane cost is dominated by network I/O.** It is not merely miscalibrated —
for two of three lanes it is measuring the wrong quantity.

The consequence is a genuinely inverted cost hierarchy. Tempo treats
`numerical_regime` and `macro_surprise` as TIER 0 "~free" and gates
`narrative_friction` as the expensive TIER 1 lane. In reality the two "free"
lanes cost **four seconds** and the "expensive" one costs **26 milliseconds** —
the cheapest step in the system.

In FAST tier (150 ms budget) Tempo will therefore run two lanes it believes cost
4 ms total, blow the budget by ~4,000 ms, and skip the one lane that would have
cost 26 ms. The mindful-ask flag fires on the wrong lane.

This is a correctness issue in the governor, not a performance issue in the
engines.

### 4.1 The fix, and what verifying it revealed

`LANE_COST_MS` (a flat number per lane) became `LANE_COSTS`, a `LaneCost` record
splitting **compute** from **I/O**, with I/O varying by data mode and cache state:

```python
LaneCost(compute_ms=30.0, io_cold_ms=1130.0, io_warm_ms=5.0, cacheable=True)
```

Four changes:

1. **Cost split by driver.** Gating estimates now use `compute + I/O`, where
   snapshot mode never pays network cost.
2. **Cacheability is explicit — and this is the part testing caught.** The first
   version assumed a warm parquet cache helps every lane. It does not:
   `numerical_regime` goes through `fetch_fred_series`/`fetch_market_data` which
   cache to parquet, but `macro_surprise` calls the FRED API directly and
   `narrative_friction` pulls RSS — **neither consults any cache**. The initial
   fix therefore still estimated 36 ms for a run that measured 3,457 ms. Marking
   those lanes `cacheable=False` closed the gap.
3. **Runtime measurement.** Every lane is timed with `perf_counter` and recorded
   in `tempo_plan` as `per_lane_measured_ms` alongside `per_lane_estimated_ms`,
   with an `estimate_vs_measured_ratio`. The model can no longer drift away from
   reality unobserved, and this is exactly the training data a Value-of-
   Information layer would need.
4. **Feasibility check.** Evaluated against the TIER-0 lanes *actually booked*
   (not a predicted floor, which was too narrow — `macro_surprise` is effectively
   mandatory in live mode too). When the unconditional lanes alone exceed the
   budget, the plan is marked `budget_feasible: false` and raises a mindful ask,
   rather than silently overrunning by seconds.

**Verified.** A 150 ms live budget now reports:

```
budget (est)  : 2916 / 150 ms   (BUDGET INFEASIBLE)
measured      : 3548 ms   numerical_regime=299ms  macro_surprise=3248ms
⚠ MINDFUL ASK : Budget 150ms cannot be met: the mandatory lanes are estimated
                at 2916ms in live mode with a warm cache...
```

On the normal DEEP path, estimate 4,796 ms against measured 3,700 ms —
`estimate_vs_measured_ratio` **0.77**, versus errors of 565× and 1,440× before.
The estimate is now conservative (slightly over) rather than wrong by three
orders of magnitude, which is the correct direction for a budget governor.

---

## 5. The optimisation ladder — cheapest first

Ordered by return on effort. **Do not skip to §6.**

| # | Change | Expected gain | Effort |
|---|---|---|---|
| 1 | **Fix Tempo's cost model** (§4) | Correct gating; no latency change | Low |
| 2 | **Parallelise the three network fetches** — FRED, yfinance and RSS run sequentially (~5.3 s); they are independent | ~2.4 s (23%) | Low — `asyncio` or a thread pool |
| 3 | **Lazy / deferred imports** — `sklearn` and `umap` are imported eagerly but used on few paths | ~1–2 s on light paths | Low |
| 4 | **Persistent service** — amortise the 5 s import across many requests instead of paying it per run (FastAPI already exists in `src/api/`) | ~5 s per request after the first | Medium |
| 5 | **Extend the parquet cache TTL** for slow-moving series (monthly OECD data does not need refetching hourly) | up to ~4 s on warm runs | Low |
| 6 | Vectorise / batch any hot loop found *after* the above | small | Medium |
| 7 | Language rewrite | ~2% (§3) | Very high |

Items 2–5 together take the live run from ~10.5 s to roughly **1–2 s**, entirely
within Python, without touching a single analytical line.

---

## 6. When a faster language genuinely earns its place

The product path does not need it. The **research** path is a different story,
and this is where the honest case lives.

### 6.1 Measured compute-bound workloads

| Workload | Current cost | Why it is compute-bound |
|---|---|---|
| AlphaSphere walk-forward manifold | **~20 min** for 108 UMAP refits | 108 × (fit on ~5,000×18 + transform); no I/O after the first fetch |
| Projection stability (PSS) | 108 dates × 100 projections × kNN | pure linear algebra |
| Returns backtest across windows | seconds per window | vectorised already, but grows with parameter sweeps |

The AlphaSphere manifold stage is the one place in this project where compute
genuinely hurts — a 20-minute wait per experiment iteration.

### 6.2 Thresholds — when to revisit

Move to a compiled language (or GPU) when any of these becomes true:

- **Universe grows ~1000×** — 100 instruments → 100,000. The correlation matrix
  in `concentration_risk` is O(n²) and the kNN in PSS is O(n² d); both are
  trivial at n=100 and painful at n=100,000.
- **Cadence moves intraday** — regime recomputed per tick rather than per day.
  This changes the system's class (§2) and the whole argument with it.
- **Parameter sweeps become the workflow** — hundreds of manifold configurations
  rather than one pre-registered set.
- **A single analytical step exceeds ~30% of wall time** on the product path.
  Today the largest is 26 ms out of 10,542 ms.

None currently hold.

### 6.3 If you do it — what to port, and what not to

**Port (compute kernels, stable interfaces, no ecosystem dependency):**

| Component | Language fit | Expected gain |
|---|---|---|
| PSS projection loop (`stability.py`) | Rust + `ndarray`, or C++ + Eigen | 10–50× on the loop |
| Correlation / eigenvalue work (`coordinates.py`) | Rust + `nalgebra`, or BLAS directly | 5–20× at large n |
| Backtest inner loop (`backtest.py`) | Rust | 10–30× on sweeps |
| Regime classifier waterfall | *not worth it* — 30 ms, pure branching | ~0 |

**Do not port:** anything touching pandas, scikit-learn, UMAP, yfinance, or the
narrative engines. You would be reimplementing a mature ecosystem to save
milliseconds.

**Integration pattern.** Do not rewrite the system; extend it.

- **Rust → Python: [PyO3](https://pyo3.rs) + `maturin`.** Write the kernel as a
  Rust crate exposing a `#[pyfunction]`, build a wheel, `import` it. NumPy arrays
  cross the boundary zero-copy via `numpy` / `ndarray`. This is the modern
  default and keeps the Python orchestration intact.
- **C++ → Python: `pybind11`.** Equivalent story, larger build surface. Prefer it
  only if you already depend on a C++ library (QuantLib, Eigen).
- **Cheaper first step: `numba`.** Already installed as a UMAP dependency. A
  `@njit` decorator on the PSS loop may recover much of the gain for one line of
  change — measure before committing to a Rust toolchain.

The boundary is the thing to get right: keep it **coarse** (one call per refit,
not per row) so FFI overhead does not eat the gain, and keep the Python side as
the orchestrator so the ecosystem, the ratchet gates and the audit trail all
continue to work unchanged.

---

## 7. Space and scalability

### 7.1 Measured

| Store | Size | Notes |
|---|---|---|
| Per run artifacts | **7 KB** | briefing + tempo_plan + manifest |
| Memory store | 19 KB | 11 episodes ≈ 1.7 KB each |
| Audit DB | 20 KB | SQLite, indexed |
| Logs | 3 KB | rotating, capped at 10 MB × 3 |
| Raw price cache | 0.64 MB | parquet |
| Peak process RSS | ~84 MB | dominated by library imports |

### 7.2 Projected

| Horizon | Artifacts | Memory store | Verdict |
|---|---|---|---|
| 1 year daily | ~2.6 MB | ~0.6 MB | trivial |
| 10 years daily | ~26 MB | ~6 MB | trivial |
| 10 years hourly | ~600 MB | ~150 MB | still fine; add retention |

Space is not a constraint at any realistic horizon. The rotating log is already
capped; artifacts and the memory store grow linearly and slowly.

### 7.3 Where it would change

- **Storing embeddings per episode** (384-dim float32 ≈ 1.5 KB) roughly doubles
  the episode size — still negligible.
- **Tick or minute data** would change the class entirely: move the price cache
  from parquet-per-ticker to a columnar store (DuckDB, ClickHouse) and the
  episode store from JSON to SQLite/Postgres.
- **Episode store beyond ~100k entries** — JSON is loaded whole into memory. The
  natural migration is SQLite (already a dependency via the audit log), keeping
  the same `RegimeMemory` interface. The eviction/tiering machinery already
  exists to bound growth, and is the correct first lever.

---

## 8. Recommendation

1. **Do not rewrite in C++ or Rust for the product path.** The ceiling is ~2%
   and the cost is the ecosystem.
2. **Fix Tempo's cost model** (§4) — a correctness bug worth more than any
   speedup, because it currently gates the wrong lanes.
3. **If latency ever matters:** parallelise the network fetches, then defer
   imports, then run as a persistent service. That path reaches ~1–2 s in pure
   Python.
4. **If research iteration becomes painful:** put `numba` on the PSS loop first,
   and reach for Rust + PyO3 on the manifold kernel only if that is insufficient.
5. **Space needs no action** beyond the retention the tiering layer already
   provides.

Re-measure with `python tools/profile_run.py` before acting on any of this. The
profile is cheap; assumptions are not.

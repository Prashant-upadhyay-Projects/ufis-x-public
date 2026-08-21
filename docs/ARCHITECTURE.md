# UFIS: Architecture

**Current as of 2026-08-21.** Covers the system as it actually runs. The
v4-era design that preceded the Two-Brain pipeline is not included in the
public build.

Visual companions (generated from `tools/system_map.py`, never hand-edited):
[ufis_blueprint.html](ufis_blueprint.html) · [ufis_flowchart.html](ufis_flowchart.html) ·
[ufis_architecture_flow.html](ufis_architecture_flow.html)

The live memory sphere is *not* shipped, because it renders the contents of an
actual memory store. Generate your own once you have episodes, see
`src/memory/visualise.py`.

---

## 1. What this system is

UFIS is a **regime-specific Japan carry-unwind hedge and risk-management
system**. That description is narrower than the original ambition, and it is
narrower because the system was tested rather than assumed.

Two pieces of evidence set the boundary:

- **The returns backtest** (`src/returns_backtest.py`) found the regime signal to
  be a defensive overlay. On the Nikkei through 2008 it turned a −35% loss into
  −0.7% (de-risk) or +26% (short). On non-Japan assets, and in the 2022
  rate-shock bear (which was not a carry unwind) it added little or hurt.
- **The AlphaSphere programme** (`../Aphasphere/reports/REPLICATION.md`) found
  manifold geometry to be a risk lens, not an alpha source. Persistent structure
  and hidden-concentration detection replicated across two independent eras; the
  return claim did not (ΔSharpe +0.595 → +0.061).

So the thesis the architecture now serves is: **detect the regime honestly,
size the risk, remember what happened last time, and make no alpha claim that
has not survived replication.**

## 2. The seven layers

| # | Layer | Does | Key modules |
|---|---|---|---|
| 1 | Data | Real feeds only; no synthetic fallback on validation paths | `ingestion/fred_client.py`, `market_data.py`, `live_feeds.py` |
| 2 | Ingestion | Macro frame, stress indicators, **JGB de-staling** | `ingestion/japan_macro.py` |
| 3a | Numerical brain | Corroboration-gated regime classifier → `MacroState` | `macro_engine/regime_classifier.py`, `numerical_brain.py` |
| 3b | Narrative brain | Six information-friction engines → `IFLState` | `information_friction/*`, `narrative_brain.py` |
| 4 | Fusion + Tempo | The one place the brains meet; how hard to think | `fusion.py`, `acl/`, `tempo.py` |
| 5 | Product | Five pillars → the terminal call | `investment_engine.py` |
| 6 | Learning & governance | Backtests, audit, ratchet ledgers, drift/calibration | `returns_backtest.py`, `governance/`, `monitoring/` |
| 7 | Memory | Regime episodes, recall, concentration risk | `memory/` |

### 2.1 Why the two brains are parallel, not sequential

The numerical brain reads prices and rates; the narrative brain reads language.
They are computed independently and converge **only** at the Adaptive Context
Layer. This is the central architectural claim: markets move on stories before
the numbers confirm them, so a system that derives narrative *from* prices
cannot see the lead. Keeping the lanes separate until fusion is what makes the
"narrative nudge" (narrative escalating the regime by one step) meaningful
rather than circular.

### 2.2 The JGB de-staling sub-engine (layer 2)

The authoritative Japanese 10-year yield (OECD, via FRED) is monthly and lags
roughly two and a half months. Consuming it directly means a "current" regime
built on a quarter-old number, which is exactly how a spurious `fiscal_crisis`
call arose and survived until it was investigated.

The fix anchors on the authoritative monthly print and rolls it forward with a
Tokyo JGB ETF as a price proxy, under the duration identity `ΔP/P ≈ −D·Δy` with
an empirically calibrated modified duration. A **correlation guard** rejects the
proxy if it stops behaving like a bond (as it would offline, on synthetic data)
and falls back to the monthly series *with a staleness warning*. The coordinate
is always present and never silently fabricated. Full study:
[REGIME_CALIBRATION_STUDY.md](REGIME_CALIBRATION_STUDY.md).

### 2.3 Corroboration gating (layer 3a)

`fiscal_crisis` (the most severe label) cannot be triggered by a single
elevated indicator. An extreme JGB level scores one point and requires a second,
independent corroborator (rising JGB momentum, elevated VIX, collapsing rate
differential, or a yen unwind) to reach crisis. An uncorroborated extreme routes
to `carry_unwind` instead, and never falls back to calm. This brought spurious
crisis classifications across a two-year history from 63 days to 19.

### 2.4 Tempo (layer 4)

Not every decision deserves the same compute. `tempo.py` classifies each request
by stakes × time-sensitivity into FAST / STANDARD / DEEP, runs cheap lanes first
within a latency budget, escalates only near a decision boundary at material
stakes, and logs the plan. One lane, `finbert_llm_deepen`, is a **costed but
deferred hook**: the decision to run it is real, the execution is not yet wired.
The plan records this rather than hiding it.

### 2.5 Memory (layer 7)

The unit is a **regime episode**, world snapshot, decision taken, and realised
outcome. Recall ranks by `similarity × regime adjacency × recency × outcome`,
with core-tier crises **exempt from decay** (2008 does not become less relevant
to a carry unwind for being old). Eviction keeps the connectors and a compressed
summary and discards the bulk; `reconstruct()` re-derives from foundations.

Geometry enters here as exactly one coordinate, `concentration_risk`, the
effective number of independent bets, because that is the only geometric claim
that replicated. Full detail: [MEMORY_LAYER.md](MEMORY_LAYER.md).

## 3. Dependency direction

```
data ──► ingestion ──┬──► numerical brain ──┐
                     └──► narrative brain ──┴──► fusion + Tempo ──► product
                                                      ▲               │
                                     learned weights  │               ▼
                                          (open) ─────┘         learning + governance
                                                                      │
             recalled analogue + concentration risk ◄── memory ◄───────┘
                                                          (realised outcomes)
```

Nothing downstream writes upstream except through the two dashed feedback paths:
realised outcomes into memory, and recalled context back into the product. That
constraint is what keeps the pipeline auditable.

## 4. Two runnable pipelines

- `python -m src`, **the product.** Two-Brain + Tempo daily briefing, live by
  default, with memory recall and episode recording. Writes
  `artifacts/ufis_run_<ts>/{briefing,tempo_plan,manifest}.json` (+ `thesis_ab`).
- `python -m src.main`, the v4 "phases" platform (banking / IM / PE / IB).
  Retained and working; not the primary surface.

Health: `python -m src.monitoring.status`.

## 5. What is deliberately not built

Seven open gateways, each rendered dashed in the visuals and enumerated by
`tools/system_map.py::open_gateways()`:

| Gateway | Why it is open |
|---|---|
| Real-time JGB futures feed | Would remove the residual monthly-anchor lag |
| Multi-market regimes (US/EU/EM) | The engine is Japan-specific by design |
| FinBERT / LLM deepen | Tempo decides to run it; execution deferred |
| Learned fusion weights | Current weights are hand-set defaults |
| Position sizing + portfolio overlay | A direction without a quantity is not a trade |
| Real credit backtest | Pre-wired; needs a real labelled loan tape |
| Scheduled drift / calibration | Cadence configured; no runner enforces it |

Each is a scoped boundary rather than an oversight, and each is recorded in one
place so the diagrams and the docs cannot disagree about them.

## 6. Governance posture

Every run leaves: a rotating log (`logs/ufis_x.log`), audit rows in
`artifacts/audit/audit_log.db`, a run manifest tying those records together, and
, where a claim is involved, a ratchet ledger entry that refuses to move
backwards. The experiments carry pre-registrations written before their data was
downloaded. See [LOGGING_AND_MONITORING.md](LOGGING_AND_MONITORING.md) and
[MODEL_CARDS.md](MODEL_CARDS.md).

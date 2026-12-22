# UFIS: Architecture

**Current as of 2026-11-30.** Covers the public build as it actually runs, and
agrees with `tools/system_map.py`, from which the visuals are generated. The
v4-era design that preceded the Two-Brain pipeline is not included in this
build.

Visual companions, produced by `python tools/generate_visuals.py` and never
hand-edited: [ufis_blueprint.html](ufis_blueprint.html) ·
[ufis_flowchart.html](ufis_flowchart.html) ·
[ufis_architecture_flow.html](ufis_architecture_flow.html)

The live memory sphere is *not* shipped, because it renders the contents of an
actual memory store. Generate your own once you have episodes with
`python -m src.memory.visualise`, which writes `docs/memory_sphere_live.html`.

---

## 1. What this system is

UFIS is a **regime-specific Japan carry-unwind hedge and risk-management
system**, with a UK profile alongside. That description is narrower than the
original ambition, and it is narrower because the system was tested rather than
assumed.

Two pieces of evidence set the boundary:

- **The returns backtest** (`src/returns_backtest.py`) found the regime signal to
  be a defensive overlay. On the Nikkei through 2008 it turned a −35% loss into
  −0.7% (de-risk) or +26% (short). On non-Japan assets, and in the 2022
  rate-shock bear (which was not a carry unwind), it added little or hurt.
- **The AlphaSphere programme** (`../Aphasphere/reports/REPLICATION.md`) found
  manifold geometry to be a risk lens, not an alpha source. Persistent structure
  and hidden-concentration detection replicated across two independent eras; the
  return claim did not (ΔSharpe +0.595 → +0.061).

So the thesis the architecture serves is: **detect the regime honestly, size the
risk, remember what happened last time, and make no alpha claim that has not
survived replication.**

## 2. The layers

Eleven layers, matching the generated map. Tempo is drawn as its own layer
because it is the outermost call: the two brains and fusion run inside it.

| # | Layer | Does | Key modules |
|---|---|---|---|
| E | Entry points | `src` (the daily product, live or snapshot); `src.live` (a fully-live path) | `__main__.py`, `live.py` |
| 0 | Market profiles | The single binding point: instruments, thresholds, pillars, canon | `markets/` |
| 1 | Data | Real feeds; validation paths refuse synthetic data | `ingestion/fred_client.py`, `market_data.py`, `live_feeds.py` |
| 2 | Ingestion | Macro frame, stress indicators, long-rate de-staling | `markets/frame.py`, `ingestion/japan_macro.py`, `ingestion/unstructured.py` |
| G | Tempo governor | Classifies the request, runs the lanes cheapest first within budget, then calls fusion | `tempo.py` |
| 3a | Numerical brain | Corroboration-gated regime classifier → `MacroState` | `macro_engine/regime_classifier.py`, `numerical_brain.py` |
| 3b | Narrative brain | Six information-friction engines → `IFLState` | `information_friction/*`, `narrative_brain.py` |
| 4 | Fusion | The one place the brains meet | `fusion.py`, `acl/` |
| 5 | Product | Five pillars → briefing; sizing on request | `investment_engine.py`, `portfolio/` |
| 6 | Learning and governance | Run records, audit, backtests, ratchet ledgers, monitoring | `__main__.py`, `governance/`, `monitoring/`, `tools/` |
| 7 | Memory | Regime episodes, recall, concentration risk | `memory/` |

The thresholds and canon this build ships are illustrative: example threshold
values, and two canon entries per market. See the README's *What is and is not
included*.

### 2.1 Why the two brains are independent

The numerical brain reads prices and rates; the narrative brain reads language.
They are computed independently and converge **only** at the Adaptive Context
Layer. This is the central architectural claim: markets move on stories before
the numbers confirm them, so a system that derives narrative *from* prices
cannot see the lead. Keeping the lanes separate until fusion is what makes the
"narrative nudge" (narrative escalating the regime by one step) meaningful
rather than circular. They run one after the other inside Tempo, not
concurrently; "independent" means neither reads the other.

### 2.2 The long-rate de-staling sub-engine (layer 2)

The long rate this build reads (OECD, via FRED) is monthly and lags roughly two
and a half months. Consuming it directly means a "current" regime built on a
quarter-old number, which is exactly how a spurious `fiscal_crisis` call arose
and survived until it was investigated.

The fix anchors on the monthly print and rolls it forward with a bond ETF as a
price proxy, under the duration identity `ΔP/P ≈ −D·Δy` with a calibrated
modified duration. A **correlation guard** rejects the proxy if it stops
behaving like a bond (as it would offline, on synthetic data) and falls back to
the monthly series *with a staleness warning*. The coordinate is always present
and never silently fabricated. Full study:
[REGIME_CALIBRATION_STUDY.md](REGIME_CALIBRATION_STUDY.md).

There is a better source than the one this design works around. Japan's Ministry
of Finance and the Bank of England both publish official daily yield curves,
keyless, back to the 1970s. Wiring them in would retire the anchor, the proxy and
the guard together; it is listed as an open gateway in §5.

### 2.3 Corroboration gating (layer 3a)

`fiscal_crisis` (the most severe label) cannot be triggered by a single
elevated indicator. An extreme long-rate level scores one point and requires a
second, independent corroborator (rising long-rate momentum, elevated VIX,
collapsing rate differential, or an FX unwind) to reach crisis. An
uncorroborated extreme routes to `carry_unwind` instead, and never falls back
to calm. This brought spurious crisis classifications across a two-year history
from 63 days to 19.

### 2.4 Tempo (layer G)

Not every decision deserves the same compute. `tempo.run()` classifies each
request by stakes × time-sensitivity into FAST / STANDARD / DEEP, then runs the
lanes one at a time, cheapest first, within a latency budget: numerical regime,
macro surprise, narrative friction, and on DEEP or near a decision boundary at
material stakes, FinBERT / LLM deepening. **Only then does it call
`fusion.fuse()`.** The plan records what ran, what was skipped and why. One
lane, `finbert_llm_deepen`, is a **costed hook**: the decision to run it is
real and its cost is booked, but nothing executes it yet.

### 2.5 Memory (layer 7)

The unit is a **regime episode**: world snapshot, decision taken, and realised
outcome. Recall ranks by `similarity × regime adjacency × recency × outcome`,
with core-tier crises **exempt from decay** (2008 does not become less relevant
to a carry unwind for being old). Eviction keeps the connectors and a compressed
summary and discards the bulk; `reconstruct()` re-derives from foundations.
Outcomes are filled by `src/memory/outcomes.py::backfill()` once a forward window
has closed; schedule it alongside the monitoring runner.

Geometry enters as exactly one coordinate, `concentration_risk`, the effective
number of independent bets, because that is the only geometric claim that
replicated. Full detail: [MEMORY_LAYER.md](MEMORY_LAYER.md).

## 3. Control and data flow

```
 entry points ──► ┌──────────────────── tempo.run() ────────────────────┐
                  │  classify request                                   │
 market profiles  │     │                                               │
      │           │     ├══ lane 1 ══► numerical brain ──┐              │
      ▼           │     ├══ lane 2 ══► macro surprise ───┤              │
 data ──► ingestion ────┼══ lane 3 ══► narrative brain ──┤              │
                  │     │                                ▼              │
                  │     └══ then ════════════════════► fusion           │
                  └──────────────────────────────────────┼──────────────┘
                                                         ▼
                                              product (pillars, briefing)
                                                         │
                       recalled analogue +               ▼
                       concentration risk ◄── memory ◄── run record, audit,
                                                ▲        learning + governance
                                                └── realised outcomes
```

`══►` is Tempo's control flow; `──►` is data. Nothing downstream writes
upstream except through the feedback paths into memory and back into the
product. That constraint is what keeps the pipeline auditable. Learned fusion
weights would be a third path, and remain an open gateway.

## 4. How to run it

- `python -m src`, **the product.** Two-Brain + Tempo daily briefing, live by
  default (`--mode snapshot` runs offline on the bundled fixtures), with memory
  recall and episode recording. Every run writes `artifacts/ufis_run_<ts>/`
  holding `briefing.json`, `tempo_plan.json`, `thesis_ab.json` (unless skipped)
  and `manifest.json`, plus one audit row.
- `python -m src.live`, a fully-live DEEP review of the same brains and fusion,
  called directly rather than through Tempo. It prints its briefing and writes
  no run files, so use `python -m src` for anything you need to keep.
- `python -m src.portfolio`, risk-based position sizing for the current regime.

Health: `python -m src.monitoring.status`.

## 5. What is not built, and what is built but off

Generated from `tools/system_map.py` (`open_gateways()`, `gated_components()`).

**Open gateways (5):**

| Gateway | Why it is open |
|---|---|
| Official daily long rates | Keyless daily curves exist (MOF from 1974, BoE from 1979); wiring them would retire de-staling |
| Further markets (US, EU, EM) | The engine is market-agnostic; a third market is bindings, not rework |
| FinBERT / LLM deepen | Tempo decides to run it and books its cost; execution is not wired |
| Learned fusion weights | Current weights are hand-set defaults |
| Real credit backtest | Pre-wired; needs a real labelled loan tape |

**Built, measured, switched off (1):**

| Component | Why it is off |
|---|---|
| Cross-market contagion (Japan into UK) | Gained 5 crisis days for 7 false positives |

Each is a scoped boundary rather than an oversight, and each is recorded in one
place so the diagrams and the docs cannot disagree about them.

## 6. Governance posture

Every run leaves a rotating log (`logs/ufis_x.log`), one audit row in
`artifacts/audit/audit_log.db` and a run manifest tying those records together.
Where a claim is involved, a ratchet ledger entry refuses to move backwards, and
the experiments carry pre-registrations written before their data was
downloaded. See [LOGGING_AND_MONITORING.md](LOGGING_AND_MONITORING.md) and
[MODEL_CARDS.md](MODEL_CARDS.md).

# UFIS-X (public build)

A macro-regime intelligence system for front-office decision support. It
classifies a market regime from real macro data, scores narrative friction
from a document corpus, fuses the two, governs its own compute budget, and
emits a daily briefing with sized positions and an audit trail, across two
market profiles, Japan and the UK.

**This is a reduced public build.** It runs end to end, and it is meant to be
taken apart. See [What is and is not included](#what-is-and-is-not-included).

**Author:** Prashant Upadhyay · **Licence:** [PolyForm Noncommercial 1.0.0](LICENSE)

---

## Why this exists in public

Most of the value in a system like this is not the code. It is knowing which
parts survived contact with evidence and which quietly did not.

So this build publishes the *method and the results*, including the negative
ones, and withholds the *calibration*. You get the architecture, the
evaluation harnesses, the data-integrity machinery, and an honest account of
what was measured. You do not get tuned thresholds or a curated crisis canon,
because those are both the part that took the work and the part that would be
wrong for your market anyway.

The intended use is to build your own version against your own constraints:
your data, your guardrails, your book. This is one person's way of doing it,
offered as a starting point rather than a product.

---

## What has been established, and what has not

**Established.**

- **The regime overlay is a hedge, not an edge.** On real prices, costed and
  lag-corrected, de-risking to cash cut maximum drawdown (SPY −19% → −15%;
  Nikkei −26% → −19%) while roughly matching Sharpe. The flip-to-short arm
  *lost* value in a bull market. Its value is drawdown control, not alpha.
- **That hedge is Japan-carry-unwind specific, not an all-weather risk-off
  timer.** It won decisively on Nikkei 2008 (−35% → −0.7%), underperformed
  buy-and-hold on SPY/EEM 2008, and barely fired in the 2022 rate shock.
- **Manifold geometry is a risk lens, not alpha.** The apparent edge did not
  replicate across eras (ΔSharpe +0.595 → +0.061). Only the finding that
  replicated (projection stability detecting hidden concentration) is used.
- **Japan→UK contagion carries no incremental information.** Built, A/B
  tested, and deliberately left disabled: +5 crisis days for +7 false
  positives, because Japanese stress is concurrent with UK stress rather than
  leading it.
- **Relative thresholds age better than absolute ones.** The UK's
  percentile-based thresholds still discriminate; Japan's absolute ones no
  longer do, and that is reported by the system's own monitor, not glossed.

**Not established.**

- **Profitability.** Nothing here is a standalone money-maker.
- **The UK result's magnitude.** It is fragile: a ~1% change in the regime
  path swings the headline 55%. One crisis in the window is not a
  distribution.
- **Classifier calibration.** Currently `INSUFFICIENT`. Confidence values are
  ordinal, not probabilistic.

The full register, every open item with measured impact and what would close
it, is **[docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md)**. Read it
before quoting any number from this repository.

---

## Quick start

```bash
pip install -r requirements.txt
```

```bash
python -m src --mode snapshot
```

Runs offline against the bundled synthetic fixtures: no API key, no network.
This is the fastest way to see the whole pipeline execute.

For live macro data, add a free [FRED](https://fred.stlouisfed.org/docs/api/api_key.html)
key:

```bash
cp .env.example .env
```

Then set `FRED_API_KEY` and run `python -m src`. Without a key the system falls
back to synthetic series and says so loudly, in the logs and in the briefing's
provenance line. It will not quietly present fabricated data as measurement.

### Everything else

| Command | Purpose |
|---|---|
| `python -m src --market uk` | Run the UK profile instead of Japan |
| `python -m src.live` | Fully-live path |
| `python -m src.portfolio --market uk` | Risk-based position sizing |
| `python -m src.returns_backtest --start Y-M-D --end Y-M-D` | Returns backtest vs buy-and-hold |
| `python -m src.monitoring.status` | Health check, exits non-zero on hard failure |
| `python -m src.monitoring.runner --force --market japan\|uk` | **Drift, threshold staleness, calibration. Run this before trusting anything** |
| `python tools/audit_data_provenance.py` | Verify no synthetic data is cached as real |
| `python tools/contagion_ab.py` | Reproduce the contagion A/B |
| `python tools/generate_visuals.py` | Regenerate diagrams from `tools/system_map.py` |
| `pytest tests/ -q` | Test suite |

---

## What is and is not included

**Included, and complete:** the regime classifier, the market profile
abstraction, fusion and the adaptive context layer, the Tempo compute
governor, the memory layer, portfolio sizing, provenance-enforced ingestion,
the monitoring stack, the backtest harnesses, and the documentation,
including the engineering records for work that produced negative results.

**Included as reference implementations:** the six information-friction
engines and their lexicons. The interfaces, the output contracts and the
methods are the real ones, and they genuinely run: the full engine test
suite passes against them. The scoring weights and lexicon contents are
compact starter versions rather than the tuned ones. Each engine's module
docstring explains what it measures and why it is built that way.

**Included as structure only:** the crisis canon
(`src/financial_ai/case_layer.py`, `src/markets/canon.py`) ships two
illustrative entries per market instead of the curated library.

**Not included:** calibrated thresholds, the tuned lexicons, the curated
canon, and the v4 vertical modules (retail banking, investment management,
private equity, investment banking) with their dashboard and API surfaces.

Every withheld piece is marked in place, in the file where it would live, with
a note on how to build your own. Nothing is silently absent.

### The three things worth stealing

If you take nothing else from this repository:

1. **Provenance enforcement** (`src/ingestion/provenance.py`,
   `tools/audit_data_provenance.py`). Synthetic fallback data must never be
   cached indistinguishably from real data. This build had exactly that bug:
   both fetchers fell back to synthetic on failure and wrote it to the *same*
   parquet path, unmarked, making it real forever after. An audit found
   nothing contaminated, but nothing would have told us.

2. **Walk-forward everything** (`build_macro_frame(walk_forward=True)`,
   `classify_walk_forward`). Three separate lookahead sites were found here:
   threshold resolution on the frame's tail, whole-sample proxy-duration
   fitting, and `bfill()` seeding a series from its own future. Each was
   invisible in live mode and wrong in every backtest.

3. **Threshold staleness monitoring** (`src/monitoring/runner.py`). A
   threshold that fires on every day, or on no day, carries no information
   however sensible its number looks. Run it on your own thresholds; the
   result is often unwelcome.

---

## How a briefing is produced

```
                    fixed snapshot  ·  or live FRED + yfinance + RSS
                                    │
                                    ▼
 ┌─────────────────────── Tempo governor: tempo.run() ───────────────────────┐
 │  classifies the request (stakes x time) into FAST / STANDARD / DEEP,      │
 │  then runs the lanes one at a time, cheapest first, within the budget:    │
 │                                                                           │
 │    lane 1  Numerical brain        regime classifier, 4 severities         │
 │    lane 2  Macro surprise         actual vs trailing-mean releases        │
 │    lane 3  Narrative brain        information-friction engines            │
 │    lane 4  FinBERT / LLM deepen   chosen on DEEP; execution not wired     │
 │                                                                           │
 │  and only then calls fusion: the Adaptive Context Layer                   │
 │  (regime nudge + threshold tightening), where the brains first meet       │
 └───────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
                   Briefing: 5 pillars · sized book
                   memory analogues · concentration risk
                          · thesis A/B · audit row
```

Tempo is the outermost call; fusion runs inside it (`src/tempo.py`). An
earlier version of this diagram drew Tempo after fusion, which had the order
backwards.

**Canonical severities.** The engine keys everything on
`carry_on` / `carry_stress` / `carry_unwind` / `fiscal_crisis` as severity
levels 0–3. Each market profile carries a display ladder of equal length, and
translation happens only at presentation boundaries. Anything keying on regime
(sizing, memory adjacency, the context layer) must receive **canonical**
names. This is the single most load-bearing convention in the codebase.

---

## Repository map

| Path | Purpose |
|---|---|
| `src/markets/` | Market profile abstraction, the single binding point for Japan/UK |
| `src/macro_engine/` | Regime classifier + stress indicators |
| `src/information_friction/` | The six friction engines (reference implementations) |
| `src/fusion.py` · `src/acl/` | Fusion and the Adaptive Context Layer |
| `src/tempo.py` | Compute-budget governor with measured per-lane costs |
| `src/memory/` | Regime episodes, permanence tiers, recall, concentration risk |
| `src/portfolio/` | Risk-based sizing, concentration haircut, carry overlay |
| `src/ingestion/` | FRED, yfinance, OECD, RSS + **provenance enforcement** |
| `src/monitoring/` | Drift, threshold staleness, calibration, health |
| `src/governance/` | Audit log, model cards, MLflow |
| `tools/` | Provenance audit, system map, profiling, A/B harnesses |
| `data/` | Synthetic fixtures, see [data/README.md](data/README.md) |

---

## Documentation

| Doc | Purpose |
|---|---|
| [KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) | **Read first**: every open item, measured |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | All layers as they run |
| [DUAL_LANE_DESIGN.md](docs/DUAL_LANE_DESIGN.md) | Friction-layer design and maths, the spec behind the reference engines |
| [UK_DEPLOYMENT.md](docs/UK_DEPLOYMENT.md) | UK operator's guide, §6 covers what it may and may not claim |
| [UK_PORT.md](docs/UK_PORT.md) | UK port engineering record, including the five bugs it uncovered |
| [SYSTEM_BACKTEST.md](docs/SYSTEM_BACKTEST.md) | 19.5-year full-system backtest |
| [REGIME_CALIBRATION_STUDY.md](docs/REGIME_CALIBRATION_STUDY.md) | Corroboration gating + de-staling study |
| [MEMORY_LAYER.md](docs/MEMORY_LAYER.md) | Episodes, tiers, recall, concentration risk |
| [PORTFOLIO.md](docs/PORTFOLIO.md) | Sizing methodology |
| [PERFORMANCE.md](docs/PERFORMANCE.md) | Measured latency and space; why not to rewrite in Rust |
| [LOGGING_AND_MONITORING.md](docs/LOGGING_AND_MONITORING.md) | Logging, audit trail, drift, health |
| [MODEL_CARDS.md](docs/MODEL_CARDS.md) | Governance cards |
| [CHANGELOG.md](docs/CHANGELOG.md) | Dated record of every change |

---

## Not financial advice

This is research tooling. Its methods are unproven for any particular
purpose, its bundled thresholds are uncalibrated examples, and its bundled
data is synthetic. Nothing it produces is financial, investment, or trading
advice. Any use in connection with real capital is entirely at your own risk.

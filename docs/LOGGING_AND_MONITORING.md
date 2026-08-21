# UFIS — Logging, Auditing & Monitoring

**Current as of 2026-07-31.** Describes what the system actually records, not
what it intends to. Where a practice is configured but not enforced, this
document says so explicitly rather than omitting it.

One command reads all of it:

```bash
python -m src.monitoring.status
```

---

## 1. Logging

### 1.1 Centralised configuration

Every module obtains its logger through one helper:

```python
from src.utils.logging_setup import get_logger
logger = get_logger(__name__)
```

Format: `%(asctime)s | %(name)-30s | %(levelname)-8s | %(message)s`. Noisy
third-party loggers (`yfinance`, `urllib3`, `matplotlib`, `PIL`) are pinned to
`WARNING`.

### 1.2 File logging — wired from config

`bootstrap_logging()` reads `configs/config.yaml :: logging` and configures the
root logger accordingly. Every entry point calls it before doing work:

```yaml
logging:
  level: INFO
  log_to_file: true
  log_file: "logs/ufis_x.log"
```

Output rotates at **10 MB with 3 backups** — an unbounded log is an outage
waiting to happen.

> **Fixed 2026-07-31.** Previously `log_to_file: true` silently did nothing:
> `configure_logging()` was only ever called with no arguments, from
> `get_logger()`, so `logs/` stayed empty for the life of the project. Two
> changes closed it — `bootstrap_logging()` at each entry point, and the ability
> to attach a file handler *retroactively*, because module-level `get_logger`
> calls run at import time and would otherwise lock in a stdout-only
> configuration before any entry point could intervene.

### 1.3 Console encoding (Windows)

The briefing prints Unicode (`←`, `→`, `•`) that `cp1252` cannot encode; this
used to crash runs before artifacts were written. `src/__main__.py` forces UTF-8
on stdout/stderr at startup. When running a module *directly* rather than through
`python -m src`, set `PYTHONUTF8=1`.

### 1.4 Provenance lines worth watching

| Log line | Meaning |
|---|---|
| `JGB de-staled: OECD x% (as-of …) -> nowcast y% via 2561.T [D, corr]` | The lagged monthly print was rolled forward successfully |
| `STALE JGB: last real print … (N days old)` | De-staling fell back; the regime rests on lagged data |
| `Data: live — macro: …, narrative: …, macro_surprise: …` | Per-lane data provenance |
| `Regime nudged by narrative: A → B` | Narrative escalated the numerical regime |
| `FRED_API_KEY missing — using synthetic series` | Macro degraded to synthetic |

---

## 2. Per-run records

Every `python -m src` run writes a timestamped directory:

```
artifacts/ufis_run_<YYYYMMDD_HHMMSS>/
├── briefing.json     # regime, pillars, signals, alerts, memory block
├── tempo_plan.json   # tier, budget, lanes ran / skipped / why
├── thesis_ab.json    # System A vs B (unless --no-thesis)
└── manifest.json     # the index tying every record together
```

`manifest.json` is the join key across subsystems: run id, version, mode, data
provenance, regime, tempo plan, the memory episode id and its concentration
figures, plus pointers to the log file and the audit row id for that run.

> Runs made before 2026-07-31 have no manifest; the status command reports them
> as `(pre-manifest run)` rather than pretending otherwise.

---

## 3. Governance audit log

SQLite at `artifacts/audit/audit_log.db` (`src/governance/audit_log.py`), in the
spirit of SR 11-7. Columns: timestamp, module, action, macro regime and
confidence, input/output content hashes, and the full JSON payload. Indexed on
module and timestamp.

Written by the **live product path** (`python -m src`):

| Module | Action | Recorded |
|---|---|---|
| `briefing` | `run` | mode, stakes, budget → regime, friction, macro stress, alert count, active pillars |
| `memory` | `write_episode` | episode id, tier, concentration risk, effective bets, basis |

Also written by the v4 pipeline (`src.main`), the API, and the dashboard.

> **Fixed 2026-07-31.** `artifacts/audit/` did not exist: `AuditLogger` was wired
> into the API, dashboard and the *old* v4 pipeline, but never into
> `python -m src` — the actual product. The live path produced JSON artifacts but
> no governance rows.

Both audit calls are wrapped so a governance failure can never break a briefing.

---

## 4. Ratchet ledgers

Three independent ledgers, each recording a sequence that **refuses to move
backwards**:

| Ledger | Guards |
|---|---|
| `artifacts/memory/ledger.md` | Memory recall quality (`recall@k`) and realised performance |
| `../Aphasphere/eval/ledger.md` | AlphaSphere primary run — instrument integrity per stage |
| `../Aphasphere/eval/ledger_rep2010.md` | AlphaSphere 2010–2018 replication |

A memory-layer step is accepted only if the guarded metric did not regress
(`src/memory/eval.py::click`); an experiment stage is accepted only if its
integrity gates pass (`Aphasphere/eval/ratchet.py`), and the holdout stage
refuses to run twice. Current memory state: `recall@3 = 1.0`, three steps locked.

---

## 5. Scheduled monitoring

```bash
python -m src.monitoring.runner            # run if due
python -m src.monitoring.runner --force    # run regardless
python -m src.monitoring.runner --status   # when is the next one due?
```

**Scheduling without a scheduler.** There is no cron here, and a daemon would be
more moving parts than the problem deserves. The cadence
(`governance.drift_check_frequency_days`, default 7) is enforced
*opportunistically*: every `python -m src` run asks whether a check is due and
performs one if so. A system that is never run needs no monitoring; one run daily
gets checked weekly. `--force` covers everything else. State lives in
`artifacts/monitoring/last_run.json`; dated reports beside it.

Four checks, deliberately separated because they fail for different reasons:

| Check | Question | Failure means |
|---|---|---|
| **Data quality** | Is the pipeline healthy? | staleness, missingness, frozen (constant) series → a feed broke |
| **Drift** | Have the feature distributions moved? | the *world* moved — informational, not a fault |
| **Threshold staleness** | Do the thresholds still discriminate? | a threshold fires ~always or ~never → it has stopped carrying information |
| **Calibration** | Does confidence track outcomes? | needs ≥20 matured episodes; reports INSUFFICIENT rather than fabricating a curve |

**Why drift and threshold-staleness are separate.** A PSI of 12.4 on the JGB
yield is not evidence that anything broke — Japanese yields genuinely rose from a
~1.5% to a ~2.6% average, and a trending macro series *will* show distributional
shift. Reporting that as a MAJOR alarm on its own would train the reader to
ignore alarms. What is actually actionable is the consequence: a threshold
calibrated when yields averaged 1.5% behaves differently once they average 2.6%.
So drift reports the shift with an explicit interpretation note, and threshold
staleness reports the operational consequence.

> **Live finding (2026-07-31).** All four checked thresholds are stale:
> `jgb_10yr_crisis_pct` (2.5) and `jgb_10yr_spike_pct` (1.5) fire on **100%** of
> recent days, while `vix_stress` (25) and `vix_unwind` (35) fire on **0%**. The
> JGB dimension is saturated and the VIX dimension is silent, so the classifier
> is effectively running on the FX and rate-differential dimensions alone. See
> §9 — this is a live open issue, not a resolved one.

## 6. Drift monitoring (mechanics)

`src/monitoring/drift.py` compares a reference distribution against a current
one, per feature:

- **PSI** (Population Stability Index), binned on reference quantiles;
- **KS** two-sample statistic and p-value (SciPy, ≥20 observations per side).

Severity: PSI ≥ 0.20 → `major`; ≥ 0.10 → `minor`. Overall is `major` when a third
or more of features drift. Evidently AI is used when installed; otherwise a
pure-NumPy fallback produces the same structured result. `persist()` writes
`artifacts/drift/drift_report_<ts>.json`.

## 6. Calibration

`src/monitoring/calibration.py :: calibration_metrics(y_true, y_proba, n_bins)`
returns Brier score, Expected Calibration Error, and reliability-curve points.

## 7. Experiment tracking

`src/governance/mlflow_tracker.py` wraps MLflow with a JSONL fallback so runs are
tracked even without MLflow installed. URI and experiment name come from
`configs/config.yaml :: governance`.

---

## 8. Health command

```bash
python -m src.monitoring.status
```

Reports six sections and exits non-zero if a **hard** check fails, so it doubles
as a smoke test:

| Section | Hard? | Checks |
|---|---|---|
| LOGGING | ✔ | file exists when `log_to_file: true`, size, last write, rotations, error/warning counts |
| AUDIT | ✔ | DB readable, row count, breakdown by module and regime, latest row |
| RUNS | | run count, latest manifests, how many runs carry one |
| MEMORY | | episodes, tier breakdown, outcomes known, evicted, recall-gate state |
| RATCHET LEDGERS | | every ledger found, click counts, last entry |
| MONITORING | | drift cadence, reports on disk, and the `NOT SCHEDULED` warning |

---

## 9. Remaining gaps (honest list)

- **⚠ Regime thresholds are stale (open).** The first scheduled run found
  `jgb_10yr_crisis_pct`/`jgb_10yr_spike_pct` firing on 100% of recent days and
  `vix_stress`/`vix_unwind` on 0%. A threshold that always fires carries no
  information. The JGB dimension of the classifier is saturated. Options:
  recalibrate the absolute levels, or make them **relative** (percentile of a
  rolling window) so they age with the market instead of against it. Not yet
  actioned — it changes regime behaviour and deserves the same pre-registered
  treatment the last calibration got.
- **Calibration has no data yet.** Needs ≥20 memory episodes with matured
  outcomes (~60 days each); currently 0. It reports INSUFFICIENT by design.
- **`finbert_llm_deepen` is a costed no-op.** Tempo's *decision* to run it is
  real and logged; the execution is deferred. The plan records it as `ran`, which
  overstates the work — read it as "the cascade elected to run it".
- **Outcome write-back needs maturity.** Episodes carry `outcome = None` until a
  forward window closes (~60 days), so a fresh install has none.
- **MLflow tracking is not wired into the live path** — only into the v4 pipeline.

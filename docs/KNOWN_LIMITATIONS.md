# Known Limitations

**Status date: 2026-08-21.** Every figure below was re-verified against the
current codebase on that date; none is quoted from memory.

This register exists because a research system without a stated limitations
boundary is not a finished system: it is an unfinished claim. Each entry
records what the limitation is, its measured impact, whether it is presently
actionable, and what would be required to close it. Items that cannot be
closed in code are marked as such explicitly rather than left implied.

Limitations are grouped as Data, Model, and Contextual.

---

## Summary of live system status

Produced by `python -m src.monitoring.runner --force --market japan`:

| Check | Status |
|---|---|
| Data quality | **OK**, latest 2026-08-21, 0d old, 0.0% missing, 493 rows |
| Drift | **MAJOR** |
| Threshold staleness | **STALE** (4 of 4 checked thresholds) |
| Calibration | **INSUFFICIENT** |

`STALE` and `MAJOR` here are the monitor working correctly, not the pipeline
failing. They are recorded as open items below.

---

## 1. Data limitations

### 1.1 The JGB de-staling proxy has no pre-2020 history *(not fixable in code)*

The Japanese long rate arrives from OECD as a monthly print and is rolled
forward to the present using `2561.T`, a Tokyo-listed JGB ETF, as a price
proxy. `2561.T` did not list until **2020-02-21**.

**Impact.** Approximately **13 of the 19.5 backtest years**, including the
2008 global financial crisis and the 2013 taper episode, have no proxy
available and remain month-stale. Backtest results covering those periods
read the long rate up to roughly a month late.

**Mitigating evidence.** When the de-staling fix was applied to the periods
that *do* have a proxy, the Japanese regime path moved substantially
(`fiscal_crisis` 28 → 60 days) while the headline result did not move at all:
`book_unhedged` stress drawdown −39.85% and `book_hedged` −24.26% were both
unchanged to the basis point. The overlay's protection evidently arrives
through the FX/carry-factor dimension rather than the JGB level, which
bounds (though it does not eliminate) the significance of this gap.

**Status.** Open, and **not addressable in code**. Closing it requires a
JGB instrument with longer listed history, which is a data-availability
constraint rather than an engineering one. This is the largest remaining
data gap in the system.

### 1.2 The UK gilt proxy tracks its underlying materially less well

`IGLT.L` correlates with the UK long rate at **−0.578**, against **−0.91**
for the Japanese `2561.T` proxy.

**Impact.** UK de-staled long-rate nowcasts carry meaningfully wider error
than their Japanese equivalents. Any UK figure depending on the long-rate
level inherits that error.

**Status.** Open. Closing it requires a better-tracking gilt instrument.

### 1.3 The sample corpus is synthetic

Everything under `data/sample_*` and `data/trial_snapshot/` is generated
fixture data, not real market or news content. It is sufficient to exercise
the pipeline deterministically and to regression-test it; it is **not**
evidence about the world.

**Status.** By design, and fully disclosed: see `data/README.md`, the
on-disk `[SYNTHETIC-FIXTURE]` banners, and
`tests/unit/test_fixture_provenance.py`. Recorded here so that no reader
mistakes a demonstration for a measurement.

---

## 2. Model limitations

### 2.1 Japanese regime thresholds are stale *(highest-value open item)*

Verified live on 2026-08-21:

| Threshold | Value | Recent mean | Fires |
|---|---|---|---|
| `jgb_10yr_crisis_pct` | 2.5 | 2.6954 | **100.0%** |
| `jgb_10yr_spike_pct` | 1.5 | 2.6954 | **100.0%** |
| `vix_stress` | 25.0 | 16.8628 | **0.0%** |
| `vix_unwind` | 35.0 | 16.8628 | **0.0%** |

**Impact.** A threshold that fires on every day, or on no day, carries no
information. The JGB dimension is **saturated** and the VIX dimension
**silent**, which means the Japanese classifier is effectively running on the
FX and rate-differential dimensions alone. This is a reduction in the
classifier's evidential base, not a crash: outputs remain plausible, which
is precisely what makes it worth stating plainly.

**Why it is not yet actioned.** Recalibrating thresholds changes regime
behaviour across the entire history, so it warrants the same pre-registered
treatment the previous calibration study received (`REGIME_CALIBRATION_STUDY.md`)
rather than an ad-hoc adjustment. Two candidate routes exist: recalibrate the
absolute levels, or convert them to **relative** (rolling-percentile)
thresholds so they age with the market.

**Evidence bearing on the choice.** The UK market profile already uses
relative thresholds, and on the same check returns **OK**, calibrated within
0.2pp of design. That is a genuine vindication of the relative design. It is
not free, however: relative thresholds cannot go stale, but neither can they
report that a decade was calm. `fiscal_crisis` day counts differ accordingly,
Japan **0.55%** (28/5078) against UK **8.9%** (265/2988). Neither design is
without cost.

**Status.** Open. The highest-value open item in the system.

### 2.2 The regime signal is a hedge, not an edge

Established by returns backtest on real prices, anti-lookahead (position
lagged one day) and costed.

**Impact.** The overlay is a **defensive instrument**, not a source of alpha.
De-risking to cash cut maximum drawdown (SPY −19% → −15%; Nikkei −26% → −19%)
and reduced volatility while approximately matching Sharpe (SPY 1.09 = 1.09).
The literal flip-to-short *lost* value in a bull market (Sharpe 0.46–0.88).

**Out-of-sample bear testing** narrows the claim further: the signal is
specific to **Japanese carry unwinds**, not a universal risk-off timer. It
won cleanly on Nikkei 2008 (de-risk turned −35% into −0.7%; the short arm made
+26%), but on SPY/EEM 2008 the lagged overlay *underperformed* buy-and-hold
through whipsaw and a missed recovery, and in 2022 (a rate shock rather than
a carry unwind) it barely fired and added little.

**Status.** Not a defect; a correctly-bounded finding. Recorded so the system
is never described as standalone alpha. It is not.

### 2.3 The UK backtest result is fragile

Removing lookahead made the UK result *better*, which is the opposite of the
usual direction and is itself a warning.

**Impact.** Only about **1% of days** were reclassified, yet drawdown-saved
swung from 4.2pp to 6.5pp, a **55% relative** move. That sensitivity means
the UK figure is one draw from a distribution containing a single crisis, not
a stable measurement of the overlay's value.

**Contrast.** Japan absorbed a 32-day reclassification with *zero* headline
movement. Japan's number is the robust one even though it is the worse one,
which is what a 19.5-year multi-crisis window buys.

**Status.** Open. The UK result must not be quoted as "better than Japan"
despite its better headline numbers, and should carry a stated sensitivity
band before being quoted as measured at all. Closing this requires more UK
crisis history.

### 2.4 Japan-to-UK contagion is built and measured, but deliberately disabled

`src/markets/contagion.py`, A/B tested via `tools/contagion_ab.py`.

**Impact.** Enabling it costs more than it returns: crisis recall improves
63.0% → 66.2% while calm false positives rise 9.2% → 10.1%, **+5 crisis days
for +7 false positives**. A post-hoc threshold sweep (diagnostic only; it did
not decide the verdict) found no threshold that pays.

**Mechanism.** In the LDI window Japan *was* in `fiscal_crisis` on 13 of 54
days yet contributed **+0**, because the UK's own indicators had already
flagged those days. Japanese stress is **concurrent with** UK stress, not
leading it, so it carries no incremental information.

**Status.** Closed as a negative result, double-gated off in config and in the
market profile. Should not be re-litigated without a genuinely new mechanism
, a lead/lag or funding-cost channel rather than a regime label.

### 2.5 Manifold geometry is diagnostic, not predictive

The AlphaSphere programme's operative verdict is **RISK_LENS_ONLY**, and the
apparent alpha did not replicate across eras (ΔSharpe +0.595 → **+0.061**,
confidence interval [−0.52, +0.60]).

**Impact.** Geometry enters UFIS **only** as `concentration_risk`, a
diversification diagnostic. It makes no alpha claim. The one finding that
replicated and strengthened across both eras is that projection stability
detects hidden concentration (Spearman −0.39 → −0.4687, p < 0.0001).

**Status.** Correctly scoped. Recorded so the geometry is never over-claimed.

### 2.6 `finbert_llm_deepen` is reported as "ran" while its execution is deferred

The Tempo governor books, costs, and marks this lane as executed, but the
FinBERT/LLM engines behind it are a deferred hook and do not run.

**Impact.** The tempo plan's audit trail overstates what was actually
computed on DEEP-tier runs. The lane's *cost model* was corrected (estimate
error reduced from ~1,440× to ~1.1×), and the deferral is documented in the
`src/tempo.py` module docstring, but the plan still records the lane as ran.

**Status.** Open, low severity, cheap to close, the lane should be marked
`deferred` rather than `ran` so the audit trail is literally true.

### 2.7 Calibration status is `INSUFFICIENT`

The monitor reports insufficient data to assess classifier calibration.

**Impact.** Regime-confidence figures are not currently backed by a
calibration measurement. Confidence values should be read as ordinal
(higher means more corroborated) rather than as probabilities.

**Status.** Open. Requires accumulated outcome-labelled runs.

---

## 3. Contextual limitations

### 3.1 The system measures signals and decisions, not money: except where stated

The daily product path emits a briefing, decision-behaviour deltas
(thesis A/B), and prediction quality (backtest AUC). Only
`src/returns_backtest.py` and `src/system_backtest.py` measure returns. AUC is
not profit, and improvements in the former do not entitle any claim about the
latter.

### 3.2 Multiple entry points remain

Three pipelines coexist: `python -m src` (Two-Brain + Tempo, the daily
product), `python -m src.main` (v4 phase platform), and `python -m src.live`
(fully-live path). They serve different purposes but their coexistence is a
standing source of "which am I running?" ambiguity.

**Status.** Open as a structural/documentation matter. The README's entry-point
table disambiguates them.

### 3.3 Historical claims require explicit flags

Any historical result must be produced with `walk_forward=True` and
`strict=True`, and UK regime work must use `classify_walk_forward` rather than
`classify_regime` combined with `percentile_thresholds`. These are correct by
convention rather than enforced by the type system, so the convention has to
be remembered.

**Status.** Open as an ergonomics matter. Earlier reported UK figures were
contaminated before these flags existed and were subsequently corrected.

### 3.4 Deprecation warnings

The suite emits warnings from `datetime.utcnow()` (in
`information_friction/orchestrator.py`, `live.py`) and a pandas `concat`
sort warning (`ingestion/japan_macro.py`). Cosmetic; no behavioural effect.

---

## 4. Recently closed

### 4.1 Same-day analogue crowding: **closed 2026-08-21**

Repeat runs on one day minted a fresh memory episode per invocation, each
carrying the current macro state. They therefore scored ~1.00 against today
and displaced genuine crisis analogues from the top-k.

**Fix.** `MemoryEpisode.make_id` now hashes the calendar date rather than a
second-resolution timestamp, making the repeat write idempotent;
`RegimeMemory.recall` accepts `exclude_asof_date` so an episode of today is
not offered as an analogue *for* today; and `RegimeMemory.dedupe_by_day`
retires pre-existing duplicates on the write path.

**Verified.** 32 accumulated duplicates retired on first run. The top-k now
surfaces the August 2024 Carry Trade Unwind canon case at match 0.76 with its
recorded outcome, in place of a mirror of the present at 1.00. Memory recall
quality held at recall@3 **1.0** and MRR **1.0** across the five frozen
fixtures; the snapshot regression gate held byte-identical.

### 4.2 Synthetic fixtures were labelled with real outlet names: **closed 2026-08-21**

Fixture folders were mapped to `reuters` and `reddit`, and fixture files
carried real mastheads with nothing marking them as generated.

**Fix.** Folder and manifest source labels moved to generic tiers
(`wire_service`, `social_forum`) carrying identical quality weights, so no
score changed; every fixture file gained an on-disk `[SYNTHETIC-FIXTURE]`
banner, stripped at ingest so the disclosure costs nothing in scoring.
Enforced by `tests/unit/test_fixture_provenance.py`.

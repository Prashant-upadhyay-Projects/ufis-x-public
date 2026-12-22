# UFIS — Changelog

A dated record of substantive changes to the platform, most recent first. This
file is the canonical "current progressions" reference; the other docs link here.

> **Note for the public build.** This is the *complete* project changelog, kept
> intact rather than trimmed — a change record edited to match a subset is no
> longer a record. Some entries therefore describe files the public build does
> not ship (the v4 vertical modules, the curated crisis canon, the tuned
> lexicons), and a few links point at documents that are not present. That is
> expected. See the README for what is and is not included.

---

## 2026-11-30: Public build diagrams redrawn in the order the code runs

- **Tempo was drawn in the wrong place.** `tempo.run()` is the outermost call:
  it runs the numerical, macro-surprise and narrative lanes and only then calls
  `fusion.fuse()`. The README drew fusion first and Tempo after it, and the
  generated pages put Tempo beside the context layer with no edge to the lanes it
  gates. The README flow is redrawn, and `tools/system_map.py` now gives Tempo
  its own layer with its control flow drawn as thick edges, separate from data.
- **The diagrams now describe this build.** They were renders of the full
  build's map. `tools/system_map.py` is now scoped to what ships here: 11
  layers, 48 built, 1 gated, 5 open gateways, with official daily long rates
  (keyless from the Ministry of Finance and the Bank of England) listed as an
  open gateway, and `python -m src.live` drawn as calling the brains directly
  and writing no run files, which is what it does.
- **`docs/ARCHITECTURE.md` rewritten** against that map. It documented
  `python -m src.main`, which this build does not ship, and listed seven open
  gateways, two of them already built.
- `ufis_terminal_mockup.html` and the static `memory_sphere.html` carry a
  superseded banner.
- `tools/generate_visuals.py` put a backslash inside an f-string expression, a
  SyntaxError before Python 3.12 although the build declares `>=3.10`. Fixed.
- **Known, not yet fixed:** the test suite writes into the working tree (a run
  directory, audit rows, the memory store, caches marked synthetic). All of it is
  gitignored.

---

## 2026-08-21 — Release preparation: corpus provenance, analogue crowding closed, limitations register

Preparing the repository for release. Three substantive changes, plus the
first consolidated statement of what the system does not establish.

### Synthetic fixtures were labelled as real publications

The `sample_*` corpora are generated test data, but nothing on disk said so:
files opened with `REUTERS —` and `FINANCIAL TIMES —` mastheads, and the
loader mapped the folders to the source labels `reuters` and `reddit`. This
is the same defect class as the cached-synthetic-macro bug fixed on 2026-08-01,
one layer up — generated material indistinguishable from the real thing.

Fixed in three parts:

- **Source labels moved to generic tiers.** `sample_news` → `wire_service`,
  `sample_social` → `social_forum`, in both `FOLDER_TO_SOURCE` and the
  manifests. `InformationDecayEngine.DEFAULT_SOURCE_QUALITY` gained the two
  tier keys at **identical weights** (0.85 and 0.35), so **no score changed**.
  Real outlet names remain in the table for live documents with a genuinely
  known publisher.
- **Every fixture file gained an on-disk `[SYNTHETIC-FIXTURE]` banner**, so no
  file can be mistaken for a genuine publication even in isolation.
- **The banner is stripped at ingest** by
  `UnstructuredIngestor._strip_fixture_banner`. This matters: several friction
  engines normalise by document length, and an ingested banner moved friction
  `0.674 → 0.676` and tightening `+0.167 → +0.168` in testing. Stripping keeps
  the disclosure free — visible to readers, invisible to the pipeline.

Both halves are enforced by the new `tests/unit/test_fixture_provenance.py`
(6 tests), including an assertion that the generic tiers carry exactly the
weights of the outlets they replace.

### Same-day analogue crowding — closed (open item #40)

`MemoryEpisode.make_id` hashed a second-resolution `asof`, so every invocation
minted a fresh episode carrying the current macro state. Those episodes then
scored ~1.00 against today and displaced genuine crisis analogues from the
top-k — the briefing was recalling its own reflection.

- `make_id` now hashes the **calendar date**, making the repeat write
  idempotent. Canon episodes already carry date-only `asof` values, so their
  ids are unchanged.
- `RegimeMemory.recall` accepts `exclude_asof_date`: an episode of today is
  not an analogue *for* today.
- `RegimeMemory.dedupe_by_day` retires pre-existing duplicates on the write
  path, keeping the most recent observation per day and its recall statistics.

**Verified:** 32 accumulated duplicates retired on first run. The top-k now
surfaces the August 2024 Carry Trade Unwind canon case (match 0.76) with its
recorded outcome, in place of a mirror of the present at 1.00. Recall quality
held at recall@3 **1.0** / MRR **1.0** across the five frozen fixtures.

### New: `docs/KNOWN_LIMITATIONS.md`

A consolidated register of every open item — Data, Model, Contextual — each
with measured impact, whether it is actionable, and what would close it.
Items that **cannot** be closed in code (notably the pre-2020 JGB proxy
history gap) are marked as such rather than left implied. Live monitor status
recorded at the top: `data_quality=OK drift=MAJOR thresholds=STALE
calibration=INSUFFICIENT`.

### Housekeeping

- `README.md` rewritten: leads with what is established and what is not,
  replaces the all-green phase table, corrects `UK_PORT` from "in progress" to
  complete, and fixes the licence statement.
- `LICENSE` changed from MIT / "UFIS-X Contributors" to proprietary, all
  rights reserved, correctly attributed.
- `.gitattributes` added — line-ending normalisation, binary guards, and
  `docs/*.html` marked generated so accidental hand-edits surface in review.

**Regression gate held byte-identical throughout:** friction `0.674`, macro
stress `0.8`, regime `carry_unwind`, tightening `+0.167`, retail weight `0.54`.
Suite at **125 passed**.

---

## 2026-08-01 — Japan JGB de-staling fixed; the headline result survives

The last known-wrong input in the system. `ingestion/japan_macro.py::_destale_jgb`
de-staled only the tail — the stretch after the final monthly OECD print —
leaving all earlier history on the raw forward-filled monthly series and
therefore about a month behind. **Every Japan backtest ever run read month-stale
JGB yields.** The multi-anchor fix from `markets/frame.py` is now ported back,
with the walk-forward duration fit alongside it; `MacroEngine.run(walk_forward=)`
threads it, and the backtest passes it.

### The regime path moved materially

| | before | after |
|---|---|---|
| `fiscal_crisis` days | 28 | **60** |
| `carry_stress` days | 2,062 | **2,010** |
| `carry_on` days | 2,470 | **2,498** |

### The headline claim did not move at all

| arm | stress DD | maxDD |
|---|---|---|
| `book_unhedged` | −39.85% → **−39.85%** | unchanged |
| `book_hedged` | −24.26% → **−24.26%** | unchanged |

Hedge cost −1.63%/yr → **−1.59%/yr**; `book_hedged` Sharpe 0.40 → 0.41. The
`ew_derisk` / `sized` / `sized_conc` arms moved by tenths of a point. The
snapshot briefing is byte-identical (it reads the stored snapshot, not this path).

**This is a robustness result.** The overlay's protection does not depend on the
JGB level being right, which points at the FX / carry-factor dimension doing the
work. Japan absorbed a 32-day reclassification with zero headline movement; the
UK's headline swung 55% on a ~30-day change. That contrast is what a 19.5-year
multi-crisis window buys.

### ⚠ What the fix cannot reach

`2561.T` only lists from **2020-02-21**. Everything before that — including the
2008 GFC and the 2013 taper tantrum — has no proxy and remains month-stale.
**Roughly 13 of the 19.5 years are still on the monthly series**, and no change
to this function fixes that; it needs a longer-history JGB proxy.

---

## 2026-08-01 — UK market port, stage 6: visuals, deployment guide, port COMPLETE

The port is done. Stages 0–6 complete and verified.

- **`tools/system_map.py` gains a third status.** `open` was doing two jobs:
  "nobody has written this" and "this is built, measured, and switched off
  because the evidence said so". Japan contagion is the second, and drawing it
  as an unbuilt gateway misreported an answered question as a gap. New `GATED`
  status renders dashed grey, is excluded from `open_gateways()`, and is listed
  separately with its reason.
- **The map was asserting things that stopped being true.** `multi-market
  regimes` was still an open gateway noted "engine is Japan-specific by design;
  repointing is unbuilt" — which is exactly what stages 0–5 built. Now
  `further markets`, noted "a third market is bindings, not rework". Layer 0
  gained the severity translation, layer 1 the provenance guard, layer 2
  walk-forward mode, layer 3a the per-market thresholds, layer 6 the provenance
  audit.
- **Orphan node fixed:** the orientation diagram's flow was hardcoded from
  `S_data`, so the markets layer rendered as a disconnected box.
- **Visuals regenerated** — 9 layers, 43 built, 1 gated, 5 open.
- **New [UK_DEPLOYMENT.md](UK_DEPLOYMENT.md)** — the operator's view: what it
  does for a UK book, how to run it, and §6 on what it is entitled to claim.

**Counts moved 38 → 43 built** because the port added real components, and
**open gateways 6 → 5** because multi-market regimes is now closed.

---

## 2026-08-01 — Data provenance + the rest of the lookahead ([UK_PORT.md §8bis](UK_PORT.md))

Prompted by the right question: the ingestion layer was built when Japan was the
only market — is the data underneath the UK actually sound?

### The fabrication path was unmarked, and Japan-shaped

Both fetchers fall back to synthetic data and wrote it to **the same cache path
as a real series, unmarked** — indistinguishable from a genuine observation for
every later run. The synthetic presets cover Japan's series and not the UK's:
gilts and SONIA fall through to a random walk around **1.0**; `^FTMC` (real
~24,000) and `GBPUSD=X` (real ~1.34) to base **100**. None of it raises.

**Audited: every series both markets use is REAL.** Nothing was contaminated —
but nothing *would have told us* if it were.

- `ingestion/provenance.py` — sidecar markers for synthetic cache entries,
  `DataProvenanceError`, order-of-magnitude ranges.
- `strict=True` on both fetchers **refuses** to fabricate; the backtest and LDI
  test pass it, enforcing "fail loudly on validation paths".
- `tools/audit_data_provenance.py` — 13/13 Japan, 11/11 UK. It also caught its
  own Japan-shaped assumption (policy rates are not all daily: Japan's is OECD
  monthly, the UK's is daily SONIA), so cadence is inferred from the data.

### Two more lookahead sites — and the UK numbers moved

`destale_long_rate` fitted the proxy duration (and the correlation guard) on the
**whole sample**, then rolled every historical anchor with it; `bfill()` seeds a
series head from its first future observation. Both now behind `walk_forward=True`.

| | reported | corrected |
|---|---|---|
| LDI severe days | 35/54 (65%) | **32/54 (59%)** — still PASS, 0% FP |
| UK `book_hedged` Sharpe | 0.40 | **0.45** |
| drawdown saved | 4.2pp for −0.3%/yr | **6.5pp for +0.1%/yr** |

Japan unaffected (it runs the `MacroEngine` path).

### ⚠ The finding that matters more than the numbers

Removing lookahead made the UK result **better** — the opposite of the usual
direction. Only **~1% of days** were reclassified, and that moved drawdown-saved
4.2pp → 6.5pp, a **55% relative swing**. **The UK backtest is fragile**: one draw
from a distribution with one crisis in it, not a measurement of the overlay's
value.

### Correction to a previous entry

The `BOERUKM` entry claimed the dead series "would have fed the classifier a
nine-year-old constant into every decision." **Overstated** — `policy_rate` is
fetched into the frame and read by nothing. Correct hygiene, not a live defect.

---

## 2026-08-01 — UK market port, stage 5: the UK backtest and the threshold verdict

`system_backtest.py` is parameterised by profile — `pillar_trades`,
`default_book`, `risk_asset`, `hedge_factor`, `hedge_fraction` all come from
`MarketProfile`. The three constants it re-declared locally are gone.

**Japan's 19.5-year result is intact**: all six arms reproduce **bit-identically**
against the pre-refactor artifact (to 1e-9), including stress DD −39.9% → −24.3%
for −1.6%/yr, and the same regime-day counts.

### ⚠ A lookahead bug, found while wiring the backtest

`percentile_thresholds` resolves against `df.tail(lookback)` — the **end** of the
frame. Correct for a live read; in a backtest it judges every historical date
against **its own future**. New `frame.classify_walk_forward()` /
`rolling_thresholds()` resolve per date from a strictly trailing window.

### The UK backtest — `--market uk --start 2015-01-01`

| arm | annRet | annVol | Sharpe | maxDD | stressDD |
|---|---|---|---|---|---|
| book_unhedged | 4.0% | 11.2% | 0.36 | −29.2% | −27.3% |
| **book_hedged** | 3.7% | 9.4% | **0.40** | **−25.0%** | **−23.8%** |

Drawdown cut 4.2pp for 0.3%/yr, Sharpe 0.36 → 0.40 — a better trade than Japan's
(−1.6%/yr, Sharpe 0.43 → 0.40), plausibly because the UK hedge factor is the
book's own home risk. **Do not over-read it:** one major UK crisis in the window,
a weaker gilt proxy, and ΔSharpe 0.04 over 11 years is not significant.

> **⚠ SUPERSEDED the same day.** These figures still carried the de-staling
> lookahead found in the next entry. Corrected: Sharpe **0.45**, maxDD
> **−22.8%**, drawdown saved **6.5pp for +0.1%/yr**. Left here as the record of
> what was reported and when — and the size of the revision on a ~1% change in
> the regime path is why the UK result is now described as *fragile*.

### ✅ Threshold health — the relative design is vindicated

| | Japan (absolute) | UK (percentile) |
|---|---|---|
| Verdict | **STALE** | **OK** |
| `long_rate_crisis` | fires **100%** of recent days | 2.2% vs **2.0% design** |
| `long_rate_spike` | fires **100%** | 10.1% vs **10.0%** |
| `vix_stress` | fires **0%** | 20.0% vs **20.0%** |
| `vix_unwind` | fires **0%** | 5.2% vs **5.0%** |

The check itself had to be fixed first: run naively the UK also read STALE,
because a 95th-percentile threshold fired on 0% of a calm quarter. That measures
the weather, not the instrument. Percentile thresholds are now scored on
**calibration** over their own window; absolute ones keep the recent-window test.

**And the cost, stated plainly:** relative thresholds cannot go stale, and cannot
say "this decade was calm". `fiscal_crisis` days: Japan **0.55%**, UK **8.9%**.
Neither design is free.

---

## 2026-08-01 — UK market port, stage 4: contagion built, measured, **left off**

`src/markets/contagion.py` — a source market's regime → 0–1 pressure scalar →
one-step escalation of the target, the same shape and threshold as
`fusion.narrative_nudge`, never into `fiscal_crisis`. Gated by
`market.contagion_enabled` **and** `MarketProfile.contagion_inputs`, so the flag
alone cannot couple a market that never declared a source.

The **one-step cap is global**: narrative and contagion each escalate one step,
and applied naively they compound into `carry_unwind` on two soft signals with no
numerical trigger. The cap is measured against the *numerical* regime.

### ❌ The A/B says do not enable — and the flag stays `false`

`tools/contagion_ab.py`, ground truth = the UK canon's own event windows.

| | Arm A (UK only) | Arm B (+ contagion) |
|---|---|---|
| Crisis recall | 97/154 = **63.0%** | 102/154 = **66.2%** |
| Calm false positives | 72/782 = **9.2%** | 79/782 = **10.1%** |

**+5 crisis days for +7 false positives.** The decision rule was fixed before
measuring; it failed. A post-hoc sweep (diagnostic only) shows no threshold pays
— at 0.80/1.00 contagion fires 50 times and changes **nothing**.

**Why:** in the LDI window Japan *was* in `fiscal_crisis` for 13 of 54 days and
contributed **+0**, because the UK's own indicators had already flagged them.
September 2022 was a UK fiscal event. Japan's stress is **concurrent with UK
stress, not leading it**, so it carries no information the UK book lacks.

Also closed: `configs/config.yaml` now carries an explicit `market:` block
(`default: japan`, `contagion_enabled: false`). `get_profile()` previously fell
back to `"uk"` when the key was absent, making the default a property of a
fallback rather than a decision.

---

## 2026-08-01 — UK market port, stage 3 ([UK_PORT.md](UK_PORT.md)) — IN PROGRESS

The UK is now a first-class market end to end: `python -m src --market uk`
produces a full briefing with UK pillars, UK instruments, UK vocabulary and UK
historical analogues, and `python -m src.portfolio --market uk` sizes a real
book against it. **Japan's snapshot run is byte-identical to before.**

- **Canonical severity levels.** The engine keeps `carry_on…fiscal_crisis` as
  severity 0–3 — they are hardcoded in 34 modules and renaming them buys
  nothing. Profiles carry a display ladder of equal length, translated only at
  the boundary (`severity` / `to_display` / `to_canonical`).
- **Pillars moved into the profile**, out of `investment_engine.py`. Activation
  now resolves by **ladder position**, not by name.
- **`DriverLabels`**, **`fx_benefits_from_stress`**, **profile-scoped
  `signal_tickers`**, **`propose_overlay(profile=)`**, **`src/markets/canon.py`**
  and **market-scoped memory** (`MemoryEpisode.market`, `recall(market=)`).

### ⚠ A documented claim was wrong, and measurement caught it

Stages 0–2 recorded that the classifier's crisis test — literally named the
**"Truss pattern"** — transferred to the UK unmodified. **It did not.** The test
requires the currency to *appreciate* while long yields rise. For Japan that is
the yen depreciating (the yen is a **funding currency**: it appreciates in a
carry unwind, depreciates in a fiscal break — two directions). Sterling has no
funding role and falls in **both**, so the condition read "sterling rallying".

| | Before | After |
|---|---|---|
| Truss driver, Sep–Nov 2022 | **1 day** | **16 days** |
| 23 Sep mini-budget · 28 Sep BoE intervention | `carry_unwind`, silent | **`fiscal_crisis`** |
| `fiscal_crisis` days in window | 9 | **24** |

The 16 days it *did* fire on were sterling rallying into rising gilt yields. The
decisive test had been passing **despite** this, on the unwind path alone. Fixed
via `fx_credibility_sign` (+1 Japan, −1 UK); Japan falls through unchanged.

**A second sign inversion, same family:** `build_macro_frame` negated Japan's FX
series, because `fx_falls_when_home_weakens` describes the currency weakening,
not the market being stressed — and Japan's stress direction is the yen
*strengthening*. Nothing called it with Japan yet, but **Stage 5 parameterises
the backtest by profile and would have**, silently inverting Japan's entire
regime history.

---

## 2026-07-31 — UK market port, stages 0–2 ([UK_PORT.md](UK_PORT.md)) — IN PROGRESS

Re-pointing UFIS from Japan-primary to a **UK boutique hedge fund**, with Japan
kept as a contagion channel rather than the subject. Stages 0–2 complete and
verified; **stages 3–6 open — see UK_PORT.md §6 for the continuation list.**

- **`src/markets/`** — `MarketProfile` abstraction (`profile.py`) plus a generic
  macro frame builder (`frame.py`). The engine was already generic; only the
  bindings were Japanese, and those now live in a profile. Japan is preserved
  verbatim, so every validated result stands. `classify_regime()` gained
  optional `thresholds=` / `regime_ladder=`, both defaulting to today's
  behaviour.
- **UK profile** — gilts de-staled via `IGLT.L`, **SONIA** for the policy rate,
  `GBPUSD=X` with an explicit inverted-sign convention, `^FTSE` vs `^FTMC` for
  the domestic/international split, ladder
  `stable → funding_stress → gilt_stress → fiscal_crisis`, and **rolling
  percentile thresholds** rather than absolute ones — the fix for the staleness
  failure the monitor found, and a clean A/B against Japan's absolute levels.
- **Decisive test passes:** `tools/test_uk_ldi_2022.py` — the September 2022
  LDI / mini-budget crisis. **35/54 crisis days flagged severe (65%), 0% false
  positives in calm 2021.** BoE-intervention day: GBPUSD 1.073, 30-day −11.3%.
  The classifier's crisis test — written for Japan and literally named the
  *"Truss pattern"* after this UK event — transferred unmodified.

### ⚠ Two real bugs this port uncovered

1. **`BOERUKM` has been dead since 2017-01**, frozen at 0.25% (actual BoE rate
   ~4%). It has been in `configs/config.yaml` since the first blueprint. Building
   the UK classifier on it would have fed a nine-year-old constant into every
   decision, invisibly. Replaced with SONIA (`IUDSOIA`, daily, live).
2. **Historical de-staling was a month stale.** The proxy rolled forward only
   from the *last* monthly anchor, so all history sat ~1 month behind: during
   Sep-2022 the frame read gilts at **2.33%** while they traded near **4.5%**,
   blinding the long-rate dimension in the exact crisis it exists to catch. Fixed
   in `markets/frame.py` by rolling from every anchor (no lookahead).
   **This bug also affects Japan** — `ingestion/japan_macro.py::_destale_jgb`
   still has the tail-only logic, so every prior Japan backtest read month-stale
   JGB yields. Fix not yet ported back.

**Honest caveat on the test:** the first run passed on **sterling alone** with
the gilt dimension blind (bug 2). After the fix the gilt dimension fires, but at
2.91% it still understates the true ~4.5% spike — the gilt proxy correlates at
−0.578 versus the JGB proxy's −0.91.

---

## 2026-07-31 — Full-system backtest, 19.5 years of real data ([SYSTEM_BACKTEST.md](SYSTEM_BACKTEST.md))

New `src/system_backtest.py`. First test of the **integrated** stack (regime →
pillars → risk-based sizing → costed execution → overlay), 2007-02 to 2026-07,
5,078 days, spanning the GFC, taper, COVID, the 2022 rate shock and the 2024
carry unwind.

**The product works — as a hedge.** Applying the overlay to a representative
book: stress-period drawdown **−39.9% → −24.3%** (−15.6 pp), volatility −19%,
annual return −1.6 pp, Sharpe 0.43 → 0.40. You buy 15.6 points of crisis
protection for 1.6% a year at unchanged Sharpe. Insurance, not alpha — the same
verdict the returns backtest and AlphaSphere replication reached, now confirmed
on the whole stack.

**The concentration haircut validated in portfolio context.** `sized_conc` beat
`sized` on *every* risk metric (vol, max DD, stress DD, Sharpe, turnover) — small
but consistent margins, which is what a risk control should look like.

**⚠ Two honest findings recorded, not tuned away:**
- **The standalone sized strategy is not investable as configured** — Sharpe
  0.09–0.12, 4.4% realised vol against a 10% target, 0.17 average gross. The
  scalars compound multiplicatively (vol × regime × concentration ≈ 0.09 of
  intended gross). Partly a framing issue: the stack sizes a book *at a point in
  time*, and running it always-on measures it at its most defensive across a
  90%-non-crisis period. Deliberately **not** loosened — that would be
  curve-fitting toward a result we know is not alpha.
- **The system's own posture is 1.31 effective bets.** Short EM, long yen, long
  gold, short global risk is nearly one bet in four costumes. The concentration
  detector, pointed at the system that produced it, says the diversification is
  largely illusory.

---

## 2026-07-31 — Scheduled drift/calibration runner (last governance gap closed)

New `src/monitoring/runner.py`. `drift_check_frequency_days: 7` had been
configured since the beginning and read by nothing; the health check honestly
reported `NOT SCHEDULED`. It now reports **OK**.

- **Scheduling without a scheduler.** No cron, no daemon: every `python -m src`
  run asks whether a check is due and performs one if so, with `--force` for
  manual runs. State in `artifacts/monitoring/last_run.json`.
- **Four separated checks**, because they fail for different reasons — data
  quality (pipeline health), drift (distributions moved), **threshold staleness**
  (do the thresholds still discriminate?), calibration (confidence vs outcomes).
- **Drift is not reported as an alarm on its own.** A PSI of 12.4 on the JGB
  yield reflects yields genuinely rising from a ~1.5% to a ~2.6% average — the
  world moved, nothing broke. Reporting that as MAJOR in isolation trains a
  reader to ignore alarms, so drift carries an explicit interpretation note and
  the *operational consequence* is reported separately.
- **Calibration reports INSUFFICIENT** below 20 matured episodes rather than
  drawing a curve through a handful of points.

### ⚠ What the first run found — an open issue

All four checked regime thresholds are **stale**: `jgb_10yr_crisis_pct` (2.5) and
`jgb_10yr_spike_pct` (1.5) fire on **100%** of recent days, `vix_stress` (25) and
`vix_unwind` (35) on **0%**. The JGB dimension of the classifier is saturated and
the VIX dimension is silent, leaving it effectively running on FX and
rate-differential alone. A threshold that always fires carries no information.

Not yet actioned: fixing it changes regime behaviour and deserves the same
pre-registered treatment the last calibration received. Options are recalibrating
the absolute levels, or making them **relative** (rolling percentile) so they age
with the market rather than against it.

---

## 2026-07-31 — Position sizing + portfolio overlay ([PORTFOLIO.md](PORTFOLIO.md))

New `src/portfolio/` package. UFIS now emits a *quantity*, not just a direction —
the last structural gap to a fund-usable tool.

- **No Kelly, deliberately.** Kelly sizes from an expected-edge estimate; the
  AlphaSphere replication failed to establish one (ΔSharpe +0.595 → +0.061).
  Sizing is therefore **risk-based**: volatility targeting sets base size, the
  validated regime signal scales gross exposure, and the replicated H4 finding
  applies a concentration haircut. Conviction tilts positions relative to one
  another and never raises gross.
- **Concentration haircut `√(N_eff / n)`** — derived, not tuned: with `N_eff`
  effective bets, realised vol is ≈ σ/√N_eff, so sizing that assumed *n*
  independent bets overshoots by √(n/N_eff). Uses the same eigenvalue
  participation ratio as the memory layer, so risk lens and sizer cannot
  disagree.
- **Portfolio overlay** (`overlay.py`) — regresses the book on a carry factor
  (0.5·EEM + 0.5·USD/JPY), scales the hedge by regime (0/25/60/80%), and emits
  concrete trades. **Refuses to trade** when `|beta| < 1 s.e.` (exposure
  indistinguishable from noise) and flags low R².
- **Honest under-shooting.** The sizer reports when it *cannot* reach its vol
  target rather than silently under-risking.
- **Validated:** `tools/validate_sizing.py` — **15/15**. Vol targets hit within
  4.3%; regime scaling monotone (0.653 > 0.522 > 0.327 > 0.196); haircut gives
  0.99 for 4.9 effective bets and 0.46 for 1.1; constraints never breached;
  degenerate inputs fail safe. No return claim is tested because none is made.
- Open gateways **7 → 6**; `system_map.py` updated and visuals regenerated.

---

## 2026-07-31 — Tempo cost model fixed (the bug profiling found)

`src/tempo.py` gated lanes on `LANE_COST_MS`, a flat compute-flavoured number
per lane that profiling showed wrong by up to **1,440×** — it modelled
computation while live lane cost is dominated by network I/O, inverting the cost
hierarchy so Tempo treated its two most expensive lanes as "free" and gated its
cheapest as expensive.

- **`LANE_COSTS` replaces `LANE_COST_MS`** — a `LaneCost` record splitting
  `compute_ms` from `io_cold_ms` / `io_warm_ms`, varying by data mode and cache
  state. (`LANE_COST_MS` kept as a deprecated alias so existing imports work.)
- **Cacheability made explicit — found by testing the fix.** The first version
  assumed a warm parquet cache helps every lane; it doesn't. `numerical_regime`
  caches to parquet, but `macro_surprise` (direct FRED API) and
  `narrative_friction` (RSS) consult no cache at all. Before that correction the
  fix still estimated 36 ms for a run measuring 3,457 ms.
- **Runtime measurement.** Each lane is timed and recorded in `tempo_plan` as
  `per_lane_measured_ms` beside `per_lane_estimated_ms`, plus an
  `estimate_vs_measured_ratio` — the model can no longer drift unobserved, and
  this is the data a Value-of-Information layer would learn from.
- **Feasibility check.** Evaluated against the TIER-0 lanes actually booked. When
  the unconditional lanes alone exceed the budget the plan reports
  `budget_feasible: false` and raises a mindful ask instead of silently
  overrunning.

**Verified:** a 150 ms live budget now reports `BUDGET INFEASIBLE` with a 2,916 ms
estimate against 3,548 ms measured; the normal DEEP path estimates 4,796 ms
against 3,700 ms measured (**ratio 0.77**, conservative). Error reduced from
1,440× to ~1.1×. Details: [PERFORMANCE.md §4.1](PERFORMANCE.md).

---

## 2026-07-31 — Performance profiled ([PERFORMANCE.md](PERFORMANCE.md))

Measured rather than assumed, via new `tools/profile_run.py` (raw output at
`artifacts/profile.json`).

- **Latency verdict: comfortably within industry standard.** UFIS is a
  daily-briefing / regime-analytics system (seconds-to-minutes band); a live run
  is 10.5 s.
- **Actual computation is ~2% of wall time (~0.2 s).** The rest is library import
  (~5 s) and network I/O (~5.3 s). Fusion costs 0.1 ms; memory recall 0.4 ms; the
  six IFL engines 26 ms.
- **A C++/Rust rewrite of the product path would yield ~2%** (Amdahl). Not
  recommended. Parallelising the three sequential network fetches, deferring
  imports and running as a service reaches ~1–2 s in pure Python.
- **Space is a non-issue:** ~7 KB per run; 10 years of daily runs ≈ 26 MB.
- **⚠ Real finding — `tempo.py::LANE_COST_MS` is wrong by up to 1,440×.** It
  models *computation*, but live lane cost is dominated by *network I/O*:
  `numerical_regime` modelled 2 ms / measured 1,130 ms (565×); `macro_surprise`
  2 ms / 2,881 ms (1,440×); `narrative_friction` 25 ms / 26 ms (correct). The
  cost hierarchy is inverted — Tempo gates the cheapest lane and treats the two
  most expensive as free. **Not yet fixed**; see PERFORMANCE.md §4.
- Where a faster language *would* pay: the research path (the AlphaSphere
  walk-forward manifold takes ~20 min for 108 refits), via `numba` first and
  Rust + PyO3 only if needed.

---

## 2026-07-31 — Observability wired + all records brought current

Three practices the docs claimed were in place were **not actually running**.
Verified on disk, fixed, and now checkable by one command.

### Observability (implementation, not documentation)
- **File logging wired.** `bootstrap_logging()` reads `configs/config.yaml ::
  logging` and configures the root logger; every entry point calls it.
  Rotating at 10 MB × 3. *Root cause of the old failure:* `configure_logging()`
  was only ever called with no arguments from `get_logger()`, so
  `log_to_file: true` silently wrote nowhere and `logs/` stayed empty. A second
  ordering bug surfaced during verification — module-level `get_logger` calls run
  at *import* time and locked in a stdout-only config before `main()` could
  bootstrap — fixed by allowing a file handler to attach retroactively.
- **Audit log covers the live path.** `artifacts/audit/audit_log.db` did not
  exist: `AuditLogger` was wired into the API, dashboard and the *old v4*
  pipeline, but never into `python -m src`. Now one row per briefing run and one
  per memory episode write, both fail-safe.
- **Per-run manifest.** `artifacts/ufis_run_<ts>/manifest.json` ties run id,
  version, mode, provenance, regime, tempo plan, memory episode + concentration
  figures, log path and audit row id into one index.
- **Health command.** `python -m src.monitoring.status` reports logging / audit /
  runs / memory / all three ratchet ledgers / monitoring, and exits non-zero on
  hard failures so it works as a smoke test. It honestly reports drift and
  calibration as `NOT SCHEDULED` rather than implying coverage.

### Visuals now generated, not hand-maintained
- **`tools/system_map.py`** — one declarative source of truth for layers,
  components and build status. **`tools/generate_visuals.py`** renders the
  blueprint, flowchart and architecture-flow HTML from it. The memory layer had
  been live for a day while all four diagrams still showed it as an unbuilt
  dashed box; that class of drift is now structurally impossible.
- Edges touching an open gateway render **dashed** — a prospective connection is
  not a live data path, and drawing it solid overstates the system.
- Current map: **8 layers, 30 built components, 7 open gateways.**

### Documentation
- **New [ARCHITECTURE.md](ARCHITECTURE.md)** covering all seven layers as they
  run, stating the narrowed thesis plainly. The v4 file moved to
  `docs/legacy/ARCHITECTURE_v4.md`.
- **[HANDOVER.md](HANDOVER.md) rewritten** as a true START-HERE: what's proven vs
  unproven with evidence, how to run it, where every record lives, and the
  working conventions. The user's three sacred ideas (ACL / IFL / Tempo) are
  preserved verbatim.
- Dated historical banners on `WHITEPAPER.md`, `PROJECT_PLAN.md` and the legacy
  architecture doc — content preserved, currency made unambiguous.
- **[LOGGING_AND_MONITORING.md](LOGGING_AND_MONITORING.md) rewritten** against
  the new reality, including a documented remaining-gaps section.
- `MODEL_CARDS.md` gains a fifth card for the memory layer; `PHASE_STATUS.md`
  gains AlphaSphere, memory, observability and generated-visuals rows;
  `README.md` docs index rebuilt around HANDOVER.

---

## 2026-07-30 — Memory layer built (geometry as risk coordinate)

New `src/memory/` package. Full documentation: [MEMORY_LAYER.md](MEMORY_LAYER.md).
The briefing is no longer stateless — it recalls what happened last time the
world looked like this, and warns when a "diversified" posture is really one bet.

- **Episode schema** (`episode.py`) — binds world snapshot + decision + outcome.
- **Coordinates** (`coordinates.py`) — AlphaSphere scheme, with
  **`concentration_risk`** as the geometric coordinate: effective number of
  independent bets via the participation ratio of the correlation-matrix
  eigenvalues. This is the *only* geometric claim with replicated evidence (H4,
  −0.39 then −0.47). Falls back to a labelled regime prior when prices are
  unavailable — present, never silently fabricated.
- **Store + recall** (`store.py`) — `macro similarity × regime adjacency ×
  recency × outcome bonus`, reusing `CaseLayer` similarity and `REGIME_ADJACENCY`.
  **Core-tier episodes do not decay** — 2008 stays relevant to a carry unwind.
- **Permanence tiers** (`tiering.py`) — core / mid / outer; eviction keeps the
  connectors (reconstruction recipe) + summary and drops the bulk;
  `reconstruct()` re-derives from foundations.
- **Learning loop** (`outcomes.py`) — fills outcomes from realised prices once a
  forward window closes; leaves unknown outcomes unknown.
- **Live sphere** (`visualise.py` → `docs/memory_sphere_live.html`) — real
  episodes on their shells, colour = concentration risk, lines = recipes.
- **Wired into the briefing** — `run_briefing(use_memory=True)` (default) appends
  analogue lines and the `[RISK]` concentration alert, and records each run.

**Verified.** Recall gate **recall@3 = 1.0, MRR = 1.0** across five frozen
fixtures (2008-shaped world → returns 2008, etc.). Eviction → reconstruct proven
on a stale probe with **no recall regression** (1.0 → 1.0). Perf gate locked
(no-regression; the layer is additive by design). Live run measured
concentration 0.45 = **3.2 effective bets from 5 instruments**, basis
`measured:5_instruments`. Outcome mechanism proven against history: the Aug-2024
de-risk posture entered on the crash day returned **−0.72% over 60 days** —
because the market recovered in ~4 weeks, independently confirming the curated
case file's own account.

---

## 2026-07-30 — AlphaSphere validation experiment (pre-registered) → verdict

Ran a fully pre-registered test of the AlphaSphere manifold-geometry hypothesis
before allowing it into UFIS. Standalone repo: `Aphasphere/`; full report at
`Aphasphere/reports/VERDICT.md`; audit trail at `Aphasphere/eval/ledger.md`.

**Design.** S&P 100, 2019→2026, walk-forward UMAP (monthly refit, trailing
window only), KMeans clusters, projection-stability score (PSS = kNN
neighbourhood overlap across 100 random 3D projections). All tuning confined to
TRAIN (2019–2023); HOLDOUT (2024→2026-06) opened exactly once, guarded by the
ratchet. Costs 5 bps/turnover, 1-day execution lag.

**Hypothesis outcomes.**
- **H1 (stocks cluster naturally) — FAIL.** Silhouette beat the permutation null
  (0.403 vs null p95 0.390) but only marginally; ARI vs GICS sectors was 0.093
  against a 0.20 gate. Structure exists but is *not sector-shaped*.
- **H2 (clusters persist) — PASS, decisively.** Month-over-month cluster ARI
  0.266 vs null p95 0.023 (**11.7×**). The behavioural groupings hold their shape.
- **H4 (stability warns of hidden concentration) — PASS.** Spearman(mean PSS,
  realised pairwise correlation) = **−0.39, p = 0.0001**. Low-stability baskets
  really are secretly concentrated.
- **H3 (geometry pays) — passed as pre-registered, narrowly.** Holdout Sharpe:
  B 1.58 vs A 0.99; ΔSharpe +0.595, 90% CI [+0.035, +1.110], excludes zero.

> **SUPERSEDED by the 2010–2018 replication (same date).** H3 did not reproduce:
> ΔSharpe(B−A) fell from +0.595 to **+0.061** (CI [−0.52,+0.60]) on 2016–2018 with
> identical parameters. H1/H2/H4 replicated exactly (FAIL/PASS/PASS), with H4
> *strengthening* to −0.47 (p<0.0001). **Operative verdict: RISK_LENS_ONLY** —
> see `Aphasphere/reports/REPLICATION.md`. Root cause of the divergence: in
> 2024–26 momentum was impaired (Sharpe 0.99 vs equal-weight 1.33) so the cluster
> cap's diversification had much to repair; in 2016–18 momentum worked (1.31 vs
> 1.07) and the same machinery added ~nothing. The primary "edge" was a
> **repair of a broken baseline**, not an independent alpha source. Also
> corrected during replication: the primary holdout used geometry frozen at
> 2023-12-01 instead of the pre-registered monthly refit.

**Verdict (primary run): FULL_INTEGRATION** by the pre-registered tiered rule — *with recorded
caveats* (VERDICT.md §2.3): the CI clears zero by 0.035; the momentum baseline
was weak (equal-weight scored 1.33, beating A's 0.99); B's 1.58 sits just past
the random ten-name 95th percentile (1.506); and PSS's *own* marginal
contribution is unestablished (B−ablation: +0.016 TRAIN, +0.334 holdout, CI
containing zero in both).

**Integrity controls all clean.** Scrambled-PSS control (`B_null`) scored 1.03 vs
B's 1.58 — the harness does not manufacture edge from fake geometry. Forward-shift
verified on 200 cells; permutation canary at 0.99× the theoretical noise floor;
fixed-seed embedding reproducible. A mis-specified leakage gate found and
corrected at Stage 2 is logged as Amendment 1 in the pre-registration.

**Consequence for UFIS.** The defensible claim is narrower than the tier label:
most measured benefit comes from the **structural cluster cap** (forced
diversification over persistent behavioural clusters), and the geometry's
clearest validated role is **diagnostic (risk) rather than predictive (alpha)**.
Recommended integration is therefore the diversification overlay + the memory
layer's correlational-confidence coordinate, with any alpha claim held back
pending replication.

---

## 2026-06-14 — Live data, regime calibration, and JGB de-staling

Focused on the **Two-Brain + Tempo** pipeline (`python -m src`) and the macro
engine that feeds it. Full scientific write-up:
[REGIME_CALIBRATION_STUDY.md](REGIME_CALIBRATION_STUDY.md).

### Data provenance — from synthetic to genuinely live
- **`.env` is now auto-loaded.** A previously missing loader meant the
  `FRED_API_KEY` in `.env` was never read, so every "live" run silently degraded
  to synthetic macro data. Added `_load_dotenv` in `src/utils/config.py`
  (zero-dependency; existing env vars win).
- **All lanes wired to real sources in live mode.** `tempo.run` now pulls
  structured releases/yields and the narrative corpus from `live_feeds`
  (real FRED + free RSS) and uses the real clock — previously only the numerical
  brain went live while releases and the corpus stayed canned.
- **Live is the CLI default.** `python -m src` now runs live;
  `--mode snapshot` is the deterministic offline path (fixed Aug-2024 episode).
- **Honest per-lane provenance.** The briefing reports
  `Data: live — macro: …, narrative: …, macro_surprise: …`, and the standalone
  `src.live` provenance label no longer claims "all live" when macro is synthetic.

### Robustness
- **Windows UTF-8 fix.** The CLI forces UTF-8 on stdout/stderr at startup; runs
  no longer crash on `←`/`→`/`•` before writing artifacts. `thesis_ab.json` is
  now reliably written.
- **Non-silent regime nudge.** When the narrative brain escalates the numerical
  regime, the briefing now raises an explicit alert.

### Regime classifier calibration (`src/macro_engine/regime_classifier.py`)
- **Corroboration gating.** An elevated JGB *level* alone no longer triggers
  `fiscal_crisis` — it scores +1 and requires a second corroborating signal
  (rising JGB velocity, VIX ≥ 35, rate-differential collapse, or yen in unwind).
  An extreme-but-uncorroborated level routes to `carry_unwind`, never to calm
  `carry_on`.
- **Velocity bug fixed.** `jgb_velocity` read a structural `0.0` (a daily
  `.diff(30)` over a monthly forward-filled series); it now reflects current
  momentum.

### JGB feed de-staling (`src/ingestion/japan_macro.py`)
- **Real-time nowcast.** The lagged monthly OECD JGB yield
  (`IRLTLT01JPM156N`, ~2.5-month lag) is rolled forward to today via a Tokyo
  JGB ETF price proxy (`2561.T`), under the duration identity
  `ΔP/P ≈ −D·Δy` with an empirically-calibrated modified duration
  (corr −0.91, D ≈ 11.6y). A **correlation guard** falls back to the monthly
  series plus a staleness warning when offline/synthetic.

### Net effect
- The first live regime read of `fiscal_crisis` (0.85) was shown to be an
  artefact of a hairline threshold breach propped up by *stale* momentum. With
  the fixes, the system resolves the current state to **`carry_unwind`** (0.75).
  Spurious crisis classifications across a two-year history fell **63 → 56 → 19**.

### Documentation
- New: [REGIME_CALIBRATION_STUDY.md](REGIME_CALIBRATION_STUDY.md),
  [LOGGING_AND_MONITORING.md](LOGGING_AND_MONITORING.md), this changelog.
- Updated: `README.md`, `QUICKSTART.md`, `PHASE_STATUS.md`, `MODEL_CARDS.md`.

### Returns backtest — the commercial-profitability test
- New `src/returns_backtest.py`: trades the regime signal (de-risk / short in
  `carry_unwind` & `fiscal_crisis`, long otherwise) on real prices, anti-lookahead
  (position lagged one day) and costed, vs buy-and-hold. Window ~2023-08 → 2026-06
  (~700 days, including the Aug-2024 unwind).
- **Finding:** the regime signal is a *defensive overlay, not an alpha source*.
  The `de_risk`-to-cash variant cut max drawdown (SPY −19.0% → −14.9%; Nikkei
  −26.3% → −19.4%) and volatility while roughly matching Sharpe (SPY 1.09 = 1.09;
  EEM 0.91 vs 0.96; N225 0.95 vs 1.05). The literal `flip`-to-short instruction
  consistently *lost* value (Sharpe 0.46–0.88). No standalone money-machine on
  this sample; the genuine value is drawdown control. **Caveat:** the window is a
  strong equity bull market that structurally penalises any defensive overlay —
  protective value would show most in a sustained bear (2008/2022), which this
  sample lacks.

- **Out-of-sample bear test (GFC 2008 & rate-shock 2022, with a short-borrow cost).**
  The signal is *specific to Japan carry-unwinds*, not a universal risk-off timer.
  Its clean triumph is the **Nikkei in 2008**: `de_risk` turned a −35% loss into
  −0.7%, and `flip` (short) made **+26%** through the crash. But on SPY/EEM the
  lagged overlay *underperformed* buy-and-hold (whipsaw + sitting out the 2009
  recovery), and in 2022 — a rate-shock, not a carry unwind — the regime barely
  flagged stress (~10% risk-off) and added little. **Verdict:** a regime-specific
  hedge for Japan-correlated risk, demonstrably protective in genuine carry
  unwinds; not an all-weather market timer or standalone alpha.

### Open
- Optional refinements: a crash-only window to isolate downside capture from
  recovery whipsaw; signal smoothing to cut whipsaw; restricting the overlay to
  the Japan-correlated assets where it is best justified.

---

## Earlier — v4 blueprint (Phases 1–9)

The v4 "phases" platform (`python -m src.main`) — macro engine, adaptive context
layer, retail banking, investment management, private equity, investment banking,
financial-AI + RAG, governance/observability, and deployment. See
[PHASE_STATUS.md](PHASE_STATUS.md).

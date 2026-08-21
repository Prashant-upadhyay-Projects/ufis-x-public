# UFIS — UK Market Port (COMPLETE)

**Started 2026-07-31, completed 2026-08-01. Stages 0–6, all verified.**
**All historical claims run walk-forward and strict — see §8bis.**

This is the **engineering record**: design decisions, the five bugs it uncovered,
and stage-by-stage evidence. For running the system against a UK book, see
**[UK_DEPLOYMENT.md](UK_DEPLOYMENT.md)** — and read its §6 before quoting any
number.

Re-points UFIS from Japan-primary to a **UK boutique hedge fund**, with Japan
retained as a *contagion channel into* the UK book rather than the subject.

---

## 1. Approved design decisions

| Decision | Choice |
|---|---|
| Institution | **Boutique hedge fund** — trading book: drawdown, leverage, financing, crowded positioning |
| Architecture | **Market profile abstraction** — UK and Japan side by side, engine parameterised. *Not* a replacement, so every validated Japan result stands |
| Japan's role | **Contagion input** to the UK regime — gated off until an A/B earns it |
| Thresholds | UK uses **rolling percentiles**, Japan keeps absolute — deliberately, as the fix for the staleness failure the monitor found, and as a clean A/B |

## 2. What the abstraction looks like

`src/markets/` is the single binding point. The engine was always generic —
`classify_single`, `compute_stress_indicators`, `fusion`, `tempo`, `acl`,
`portfolio`, `memory` all consume a `MacroState` and never mention a country.
Only instruments, thresholds, pillars, hedge factor and crisis canon were
Japanese, and those now live in a profile.

- `profile.py` — `MarketProfile`, `JAPAN`, `UK`, `get_profile(id)`
- `frame.py` — `build_macro_frame()`, `destale_long_rate()`, `percentile_thresholds()`

`frame.py` writes **market-neutral column names** (`long_rate`, `fx_30d_chg`, …)
*and* the Japan-named aliases (`jp_10yr`, `jpy_30d_chg`, …), so the existing
classifier and stress code read either without modification.
`classify_regime()` gained optional `thresholds=` and `regime_ladder=`; both
default to today's behaviour, so no existing caller changed.

## 3. UK bindings

| Input | Source | Note |
|---|---|---|
| Long rate | `IRLTLT01GBM156N` → de-staled via **`IGLT.L`** | corr −0.578, D≈15y — weaker than the JGB proxy's −0.91 |
| FX | **`GBPUSD=X`** | ⚠ quoted **opposite** to `JPY=X`. Both markets' *unwind* direction is the raw pair change (negative = stress), but their *credibility-break* direction differs — see §4.3 |
| Policy rate | **`IUDSOIA` (SONIA)** | daily and live — no staleness at all |
| Equity | `^FTSE` (international earners) + `^FTMC` (domestic) | the split is a real UK signal |
| Vol | `VIXCLS` | global proxy |

**Regime ladder:** `stable → funding_stress → gilt_stress → fiscal_crisis`.

**Pillars (hedge-fund oriented):** gilt dislocation · sterling stress · BoE–Fed
divergence · **FTSE 100 vs FTSE 250** (weak sterling flatters overseas earners,
squeezes domestics — a genuinely UK expression with no Japan analogue) · global
risk-off contagion.

**Hedge factor:** `^FTMC` + `GBPUSD=X` — the UK home-risk proxy that
`propose_overlay` will regress a book against.

## 4. Four real bugs this port uncovered

### 4.1 `BOERUKM` has been dead since 2017

The UK policy rate carried in `configs/config.yaml` from the very first
blueprint. Its last observation is **2017-01, frozen at 0.25%**; the actual BoE
Bank Rate is ~4%. Replaced with SONIA (`IUDSOIA`, daily, live).

> **Correction (2026-08-01).** This entry originally claimed the dead series
> "would have fed the classifier a nine-year-old constant into every decision."
> **That overstates it.** Tracing the consumers shows `policy_rate` is fetched
> into the frame (`frame.py`) and **read by nothing**: `classify_single` uses
> `jp_10yr`, `fx_30d_chg`, `vix`, `rate_diff_velocity`, `jpy_vol_30d`,
> `jgb_velocity`, `fx_credibility_move`; `compute_stress_indicators` uses a
> subset of the same; and `rate_diff_bps` is built from **long** rates, not
> policy rates. Replacing it was correct hygiene and matters the moment anything
> reads it — but it was not, on its own, feeding wrong numbers into decisions.

*This is still what Stage 0 exists for.* The cost of checking was ten minutes.

### 4.2 Historical de-staling was a month stale — and this affects Japan too

`destale_long_rate` originally rolled the ETF proxy forward only from the **last**
monthly anchor. Everything before that sat on the raw forward-filled monthly
series, so all history was ~1 month behind.

During September 2022 the frame read gilts at **2.33%** while they traded near
**4.5%** — the long-rate dimension was blind in the exact crisis it exists to
catch. The OECD prints run Aug 2.33% → Sep 3.50% → Oct 4.11%, and September's
value only becomes available at month-end.

Fixed by rolling forward from **every** anchor (still no lookahead — each segment
sees only its own anchor and prices up to that day).

> **✅ Ported back to `ingestion/japan_macro.py::_destale_jgb` on 2026-08-01**,
> together with the walk-forward duration fit. Japan's affected results were
> re-run — see below.

**What the stale input actually cost Japan, measured.** The regime path moved
materially:

| | before | after |
|---|---|---|
| `fiscal_crisis` days | 28 | **60** |
| `carry_stress` days | 2,062 | **2,010** |
| `carry_on` days | 2,470 | **2,498** |

**And the headline product claim did not move at all:**

| arm | stress DD before → after | maxDD |
|---|---|---|
| `book_unhedged` | −39.85% → **−39.85%** | unchanged |
| `book_hedged` | −24.26% → **−24.26%** | unchanged |

Cost of the hedge: −1.63%/yr → **−1.59%/yr**. `book_hedged` Sharpe 0.40 → 0.41.
The `ew_derisk`, `sized` and `sized_conc` arms moved by tenths of a point.

That is a **robustness result worth having**: the overlay's protection does not
depend on the JGB level being precisely right, which suggests it comes through
the FX / carry-factor dimension rather than the bond dimension. Contrast the UK,
where a ~1% regime-path change swung its headline by 55% (§8bis.3) — Japan
absorbed a **32-day** reclassification with no headline movement at all. That is
what a 19.5-year, multi-crisis window buys you.

**Remaining limitation, and it is real.** The proxy `2561.T` only lists from
**2020-02-21**, so de-staling can only reach back that far. Everything before
2020 — including the 2008 GFC and the 2013 taper tantrum — has **no proxy** and
still sits on the forward-filled monthly series. Roughly 13 of the 19.5 years
remain month-stale, and no fix to this function can change that; it needs a
longer-history JGB proxy.

### 4.3 The "Truss pattern" did not actually transfer — it was sign-inverted

Stages 0–2 recorded that the classifier's crisis test "transferred without
modification", on the strength of it being *named* after this very event. That
claim was **wrong**, and measurement caught it.

The test's literal condition is `fx_30d_chg >= +0.05 AND long yields rising`.
For Japan that reads "the yen is **depreciating** while JGBs sell off" — correct,
because the yen is a **funding currency**: it *appreciates* in a carry unwind and
*depreciates* in a fiscal-credibility break. Two opposite directions.

Sterling has no funding role. It falls in **both** cases. So `GBPUSD >= +5%`
means sterling **strengthening** — the opposite of a credibility break.

What that cost, measured before the fix:

| | Before | After |
|---|---|---|
| Truss driver fires, Sep–Nov 2022 | **1 day** | **16 days** |
| 23 Sep, mini-budget (GBP −7.6%, gilts +0.37pp/21d) | `carry_unwind`, test silent | **`fiscal_crisis`** |
| 28 Sep, BoE intervention (GBP −11.3%, gilts +0.34pp) | `carry_unwind`, test silent | **`fiscal_crisis`** |
| `fiscal_crisis` days in the window | 9 (all via gilt level) | **24** |

The 16 days it *did* fire on were sterling **rallying** into rising gilt yields —
a hawkish repricing, not a credibility break. The port passed its decisive test
**despite** this, entirely on the unwind path.

**Fix:** `MarketProfile.fx_credibility_sign` (+1 Japan, −1 UK) and a new
`fx_credibility_move` column. `classify_single` falls back to the unwind feature
when the column is absent, so **Japan is untouched**. The structural difference
between a funding currency and a non-funding one is now stated in the profile
instead of being implicit in a shared sign.

### 4.4 `build_macro_frame` was sign-inverted for Japan

Same family, found while fixing 4.3. `frame.py` negated the FX series when
`fx_falls_when_home_weakens` was False — which is Japan. But that flag describes
the currency *weakening*, not the market being *stressed*, and Japan's stress
direction is the yen **strengthening**. The result: `build_macro_frame(JAPAN, …)`
produced `jpy_30d_chg` with the **opposite sign** to the live `japan_macro.py`
pipeline.

Harmless so far only because nothing called it with Japan — and **Stage 5
parameterises the backtest by profile, which would have called it**, silently
inverting Japan's entire regime history. Both markets' unwind direction is now
simply the raw pair change, with the cancellation explained in the code.

## 5. The decisive test — September 2022 LDI

`python tools/test_uk_ldi_2022.py` — **PASSING.**

| | Result |
|---|---|
| Crisis window (Sep 1 – Nov 15 2022) | **32/54 days flagged severe (59%)** |
| — of which `fiscal_crisis` | **22** (was 9 before §4.3) |
| Calm 2021 control | **0% false positives** |
| BoE intervention day (28 Sep) | `fiscal_crisis` · GBPUSD **1.073** · 30-day **−11.3%** |

Both conditions that matter are met: it detects its own canonical crisis, and it
stays quiet when nothing is happening. The classifier's crisis test — written for
Japan and literally named the **"Truss pattern"** after this UK event — transferred
in *structure*, but **not in sign**: it had to be corrected before it fired on the
event it is named after (§4.3).

**Honest caveat:** the first run passed on **sterling alone**, with the gilt
dimension blind (§4.2) *and* the credibility test inverted (§4.3). After both
fixes the gilt dimension fires (2.91%) and the Truss test fires on the right
days, but the gilt level still understates the true ~4.5% spike because the
proxy correlates at −0.578 versus the JGB proxy's −0.91.

## 6. Stage 3 — what shipped

The single binding point held: **no engine module gained a market branch.**

| Piece | How |
|---|---|
| **Canonical severity levels** | The engine keeps `carry_on…fiscal_crisis` as severity 0–3 (they are hardcoded in 34 modules; renaming buys nothing and risks everything). Profiles supply a display ladder of the same length, translated at the boundary by `severity()` / `to_display()` / `to_canonical()` |
| **Pillars** | Moved out of `investment_engine.py` into `MarketProfile.pillars`. Japan's are carried over verbatim. Activation resolves by **ladder position**, not by string — a name lookup silently returned 0.0 for every UK pillar, which is a briefing where nothing fires and nothing errors |
| **Driver wording** | `DriverLabels` per profile — "Gilt 10yr" / "GBP 30d move" / "Sterling depreciating" instead of the Japanese nouns. Japan's defaults reproduce its strings byte-for-byte |
| **FX-directional pillars** | New `fx_benefits_from_stress`. Japan's exporter thesis *dies* when the yen bids; the UK's FTSE-100-over-250 thesis *is* a weak-sterling trade. Inherited unchanged, pillar 4 went dormant exactly when its thesis was playing out |
| **Hedge factor** | `propose_overlay(..., profile=)` takes legs from `profile.hedge_factor` and the fraction from `hedge_fraction_for(regime)`. Defaults to Japan's, so existing callers are untouched |
| **Crisis canon** | `src/markets/canon.py`. UK: Sep-2022 LDI (anchor), Mar-2020 dash-for-cash, Jun-2016 Brexit, 2008 GFC, 2013 taper, a 2015 calm reference. Stored with **canonical** regimes — `REGIME_ADJACENCY` only knows those, so a UK-labelled episode would score 0 against everything |
| **Memory scoping** | `MemoryEpisode.market` (defaults `japan`, so the existing store loads unchanged) + `recall(market=)`. Without it a UK briefing is answered with Japanese analogues — worse than no analogue, because it is confident |
| **Episode ids** | UK cases carry real event dates, so `make_id(regime, asof)` no longer collides with Japan's year-dated 2008 and 2020 cases. Seeding both canons would have silently dropped episodes |
| **Sizer** | `SIGNAL_TICKERS` moved onto the profile. It was Japan-only, so every UK signal failed to resolve and the sized book came back **empty** while three pillars were active |

### Verified

| Gate | Result |
|---|---|
| Japan regression, `-m src --mode snapshot` | **byte-identical** to the pre-Stage-3 baseline |
| Japan sized book | tickers, directions and weights unchanged |
| Sep-2022 LDI test | **PASS** — 35/54 severe, 24 `fiscal_crisis`, 0% false positives in 2021 |
| `tools/validate_sizing.py` | **15/15** |
| Memory recall gate | **1.0** with the UK canon seeded |
| 2022-shaped world → Sep-2022 LDI | **1.150**, next 0.315; market scoping holds |
| `python -m src.monitoring.status` | all hard checks pass |

## 7. Stage 4 — Japan contagion: built, measured, **left off**

`src/markets/contagion.py` maps a source market's regime to a 0–1 pressure
scalar and escalates the target one step past `CONTAGION_THRESHOLD` — the same
shape and the same 0.60 threshold as `fusion.narrative_nudge`, and never into
`fiscal_crisis`, which still requires the target's own trigger.

Two independent switches, on purpose: `market.contagion_enabled` (operator) and
`MarketProfile.contagion_inputs` (modelling). Turning the flag on cannot couple
a market that never declared a source.

**The one-step cap is global.** Narrative and contagion each escalate one step;
applied naively they compound, and a calm market reaches `carry_unwind` on two
soft signals with no numerical trigger. The cap is measured against the
*numerical* regime, so their combination still moves at most one step. When
narrative has already used the step, contagion is recorded `redundant` rather
than dropped — the A/B needs to tell "changed the answer" from "agreed with
something already firing".

### The A/B — `python tools/contagion_ab.py`

Ground truth is the UK canon's own event windows, written down before this test
existed. Contagion can only *escalate*, so Arm B is a superset of Arm A's severe
days; the only question is the trade.

| | Arm A (UK only) | Arm B (+ contagion) |
|---|---|---|
| Crisis recall | 97/154 = **63.0%** | 102/154 = **66.2%** |
| Calm false positives | 72/782 = **9.2%** | 79/782 = **10.1%** |

**+5 crisis days for +7 false positives — 1.40 false positives per day gained.**

### ❌ Verdict: DO NOT ENABLE. `contagion_enabled` stays `false`.

The decision rule was fixed before measuring: contagion must gain crisis days
and must not cost more calm days than it gains. It failed.

A post-hoc sweep (diagnostic only — it did not decide the verdict) shows the
result is **not a tuning problem**:

| threshold | fires | gained | cost | per gain |
|---|---|---|---|---|
| 0.30 | 1315 | +54 | +61 | 1.13 |
| **0.60** | 317 | **+5** | **+7** | **1.40** |
| 0.80 | 50 | +0 | +0 | n/a |
| 1.00 | 50 | +0 | +0 | n/a |

No threshold pays. At 0.80/1.00 it fires 50 times and changes **nothing** — those
days were already severe in the UK arm.

**Why, mechanically.** In the LDI window Japan *was* in `fiscal_crisis` for 13 of
54 days — and contributed **+0**, because the UK's own indicators had already
flagged them. September 2022 was a UK-specific fiscal event; the delta for that
window is **+0** at every threshold. Japan's stress is **concurrent with UK
stress, not leading it**, so it carries no information the UK book does not
already have.

That is a real finding, not a failed feature: the mechanism is built, gated and
reproducible, and the honest answer is that this particular channel does not
earn its place. Pillar 5 still *watches* Japan — a human reading "Japan carry
regime" as context is different from the classifier acting on it automatically.

## 8. Stage 5 — the UK backtest and the threshold verdict

`system_backtest.py` is now parameterised by profile: `pillar_trades`,
`default_book`, `risk_asset`, `hedge_factor` and `hedge_fraction` all come from
`MarketProfile`, and `STRESS_REGIMES` is derived from the canonical ladder. The
three constants it used to re-declare locally are gone.

### 8.1 A lookahead bug found in the process

`percentile_thresholds` resolves against `df.tail(lookback)` — the **end** of the
frame. That is correct for a live read, where the end of the frame is today. In a
backtest it judges every historical date against **its own future**.

New `frame.classify_walk_forward()` + `rolling_thresholds()` resolve a threshold
per date from a strictly trailing window (`shift(1)`), so the UK backtest below
contains no lookahead. Absolute markets return their fixed levels broadcast, so
callers do not branch.

### 8.2 Japan regression — the 19.5-year result is intact

`python -m src.system_backtest --market japan --start 2007-01-01`

**All six arms reproduce bit-identically** against the pre-refactor artifact
(`ann_return`, `ann_vol`, `sharpe`, `max_drawdown`, `stress_drawdown` all to 1e-9),
including the headline stress DD **−39.9% → −24.3%** for **−1.6%/yr**, and the
same regime-day counts.

### 8.3 The UK backtest

`python -m src.system_backtest --market uk --start 2015-01-01`
Benchmark `^FTSE`; book `^FTSE 4.0m · ^FTMC 2.5m · IGLT.L 2.0m · SPY 1.5m`.

| arm | annRet | annVol | Sharpe | maxDD | stressDD |
|---|---|---|---|---|---|
| buy_hold | 4.0% | 15.0% | 0.27 | −36.6% | −26.7% |
| ew_derisk | 1.6% | 12.6% | 0.13 | −34.3% | −23.8% |
| sized | 0.4% | 3.7% | 0.11 | −8.7% | −3.6% |
| sized_conc | 0.2% | 3.5% | 0.05 | −8.6% | −3.3% |
| **book_unhedged** | 4.0% | 11.2% | 0.36 | −29.2% | −24.2% |
| **book_hedged** | 4.2% | 9.3% | **0.45** | **−22.8%** | **−22.6%** |

**The overlay cut drawdown 6.5pp for +0.1%/yr, and Sharpe rose 0.36 → 0.45.**

> These are the **corrected, walk-forward** figures. The first run of this table
> carried the de-staling lookahead described in §8bis.2 and read 0.40 / −25.0% /
> 4.2pp. See §8bis.3 — the size of that revision is itself the main result.

That looks like a *better* trade than Japan's, where the same overlay cost
1.6%/yr and Sharpe fell 0.43 → 0.41. Plausible — the UK hedge factor (`^FTMC` +
`GBPUSD=X`) is the book's own home risk, whereas Japan's carry factor is a proxy
for a risk the book carries indirectly.

**Do not over-read it, and the fragility comparison is why.** The UK window holds
**one** major UK crisis plus COVID and Brexit, against Japan's 19.5 years; the
gilt proxy is measurably weaker (−0.58 vs −0.91); and a Sharpe difference of 0.04
over 11 years is not significant. Decisively: when Japan's regime path was later
corrected by **32 days** (§4.2), its headline moved by *zero*; a ~30-day change
moved the UK's by **55%**. Japan's number is the robust one even though it is the
worse one. The honest claim is *the overlay behaves sensibly on a UK book*,
not that it is better than the Japan version.

### 8.4 Threshold health — the relative design is vindicated

`python -m src.monitoring.runner --force --market uk|japan`

| | Japan (absolute) | UK (percentile) |
|---|---|---|
| Verdict | **STALE** | **OK** |
| `long_rate_crisis` | fires **100%** of recent days | 2.2% over its window vs **2.0% design** |
| `long_rate_spike` | fires **100%** | 10.1% vs **10.0%** |
| `vix_stress` | fires **0%** | 20.0% vs **20.0%** |
| `vix_unwind` | fires **0%** | 5.2% vs **5.0%** |

Japan's four thresholds are completely non-discriminating. The UK's are
calibrated to within **0.2pp** of design. That contrast is the evidence the
relative-threshold decision was right.

**The check had to be corrected first, and this is worth recording.** Run naively
the UK also read STALE, because `vix_unwind` fired on 0% of the last 90 days. But
a 95th-percentile threshold *should* be silent through a calm quarter (VIX
averaged 17.4) — scoring that as "never firing" measures the weather, not the
instrument. A percentile threshold cannot drift out of its own distribution, so
the meaningful question is **calibration**: over the window it is drawn from,
does it fire at its designed rate? Absolute thresholds keep the original
recent-window test; both figures are reported for either mode.

### 8.5 The cost of relative thresholds, stated plainly

Percentile thresholds cannot go stale — and by construction they cannot say *"this
decade was calm"*. They fire a roughly fixed fraction of the time by design.

| | Japan (absolute) | UK (percentile) |
|---|---|---|
| `fiscal_crisis` days | 28 / 5078 = **0.55%** | 265 / 2988 = **8.9%** |
| severe days (top two states) | **10.8%** | **20.4%** |

A regime that reads "crisis" on 9% of days carries less information per firing
than one that reads it on 0.55%. Neither design is free: absolute thresholds
decay as the world moves, relative thresholds guarantee a base rate. The UK
chose the second because a silent failure (§4.2, and the monitor's ~100% finding)
is worse than a known base rate — but it is a trade, not a free win.

## 8bis. Data provenance and the rest of the lookahead

Prompted by the right question: *the ingestion layer was built when Japan was
the only market — is the data underneath the UK actually sound?*

### 8bis.1 The fabrication path was unmarked, and Japan-shaped

Both fetchers fall back to synthetic data on failure, and both wrote that
fabrication to **the same cache path as a real series, with nothing to
distinguish them**. Once written it was indistinguishable from a genuine
observation for every later run.

Survivable while Japan was the only market, because the synthetic presets were
written for Japan's series. Not survivable now — the UK's have no presets:

| series | real | synthetic fallback |
|---|---|---|
| `IRLTLT01GBM156N` (gilts) | ~4.80% | random walk around **1.0** |
| `IUDSOIA` (SONIA) | ~3.73% | random walk around **1.0** |
| `^FTMC` (FTSE 250) | ~24,000 | base **100** |
| `GBPUSD=X` | ~1.34 | base **100** |

None of those raise. All of them silently invalidate every regime, threshold and
backtest downstream.

**Audited: every series both markets use is REAL** — gilts 4.796, SONIA 3.731,
FTSE 250 23,975, GBPUSD 1.346, VIX max 82.69 (the COVID spike). Nothing was
contaminated. But nothing *would have told us* if it were, and that is the
defect.

**Fixed:**
- `ingestion/provenance.py` — synthetic cache entries now carry a sidecar marker
  and stay marked; `DataProvenanceError`; coarse order-of-magnitude ranges.
- `strict=True` on both fetchers **refuses** to fabricate. The backtest and the
  LDI test now pass it, so the house rule ("fail loudly on validation paths") is
  enforced rather than aspirational.
- `tools/audit_data_provenance.py` — per profile, checks every series it depends
  on for realness, order of magnitude, history depth and staleness. **13/13
  Japan, 11/11 UK.**

The audit also caught its own Japan-shaped assumption: it asserted policy rates
were daily, which flagged Japan's OECD **monthly** `IRSTCI01JPM156N` as broken.
Cadence is now inferred from the data. And the real asymmetry it exposed is
worth keeping in view: **the UK's policy rate is daily and live, Japan's is
monthly and ~60 days stale.**

### 8bis.2 Two more lookahead sites — and the UK numbers moved

§8.1 fixed the threshold lookahead. It was not the only one.

1. **`destale_long_rate` fitted the proxy's duration on the whole sample**, then
   used it to roll *every* historical anchor — a 2015 anchor rolled with a
   duration estimated through 2026. The correlation guard deciding whether the
   proxy was trustworthy at all was also full-sample.
2. **`bfill()`** seeds the head of a series from its first *future* observation.

Both now sit behind `walk_forward=True`: duration is fitted only on prints
preceding each anchor, stretches without enough history stay on the raw monthly
series rather than borrowing from the future, and nothing is back-filled. The
backtest and LDI test use it.

**The results changed, so the previously reported UK figures were contaminated:**

| | reported (lookahead) | corrected |
|---|---|---|
| LDI severe days | 35/54 (65%) | **32/54 (59%)** — still PASS, still 0% FP |
| UK `book_hedged` Sharpe | 0.40 | **0.45** |
| UK `book_hedged` maxDD | −25.0% | **−22.8%** |
| drawdown saved | 4.2pp for −0.3%/yr | **6.5pp for +0.1%/yr** |

Japan is unaffected — it runs the `MacroEngine` path.

### 8bis.3 The finding that matters more than the numbers

Removing lookahead made the UK result **better**, which is the opposite of the
usual direction and should not be read as good news. Only **~1% of days** were
reclassified (`fiscal_crisis` 265→261, `gilt_stress` 344→334), and that moved
drawdown-saved from 4.2pp to 6.5pp — a **55% relative swing** on the headline.

**The UK backtest is fragile.** A result that moves that much on a 1% change in
the regime path is not a measurement of the overlay's value; it is one draw from
a distribution with one crisis in it. This is much harder evidence for the
"illustrative, not proven" caveat than the caveat itself, and it is the reason
the UK overlay must not be quoted as *better* than Japan's despite the
better-looking numbers.

## 9. Open — the continuation list

| # | Work |
|---|---|
**All six stages are complete.** What remains are data-quality limits and one
housekeeping item — none of them block using the system.

| # | Work | Why it matters |
|---|---|---|
| **#41** | **Longer-history JGB proxy.** `2561.T` lists only from 2020-02, so ~13 of the 19.5 backtest years cannot be de-staled at all and remain month-stale | **Largest remaining data gap.** Not fixable in code — needs a different instrument |
| **#39** | Gilt proxy under-tracks (`IGLT.L` corr −0.58 vs the JGB proxy's −0.91) — try a longer-duration gilt ETF or a blend | The UK long-rate dimension is measurably weaker than Japan's |
| **#42** | **The UK result is fragile** — a ~1% regime-path change swings the headline 55% (§8bis.3). More UK crisis history, or a wider sensitivity band, before anyone treats it as measured | Governs how the UK number may be quoted |
| **#40** | Same-day repeat runs crowd the analogue list — each run writes an episode the next recalls at match 1.00, pushing real crisis analogues off the top-k. Both markets | Cosmetic-ish, but it degrades the memory layer's actual output |

### Closed during the port

| | |
|---|---|
| ~~Stage 6~~ | market layer in `system_map.py`, visuals regenerated, `UK_DEPLOYMENT.md` written |
| ~~Japan de-staling~~ | **done** — ported back to `japan_macro.py`; regime path moved (`fiscal_crisis` 28 → 60) but the headline did not (§4.2) |
| ~~Config~~ | **done** — `configs/config.yaml` carries `market.default: japan` and `market.contagion_enabled: false` |
| ~~#38~~ | **done**, and it was not cosmetic: profile activation keyed on display names would have left every UK pillar permanently dormant |

## 10. Commands

```bash
python tools/probe_uk_data.py        # Stage 0 — data availability + proxy selection
python tools/test_uk_ldi_2022.py     # the decisive Sept-2022 test
python tools/contagion_ab.py         # the Japan->UK contagion A/B (verdict: leave it off)
python -m src --market uk            # the UK briefing
python -m src --market japan --mode snapshot   # the Japan regression baseline
python -m src.portfolio --market uk --json     # UK sized book + overlay
python -m src.system_backtest --market uk --start 2015-01-01     # the UK backtest
python -m src.system_backtest --market japan --start 2007-01-01  # the 19.5y regression
python -m src.monitoring.runner --force --market uk    # OK   (relative thresholds)
python -m src.monitoring.runner --force --market japan # STALE (absolute, known)
```

```python
from src.markets import get_profile
from src.markets.frame import build_macro_frame, percentile_thresholds
uk = get_profile("uk")
df = build_macro_frame(uk, "2015-01-01", "2026-07-31")
```

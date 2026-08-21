# Corroboration-Gated Regime Classification and Real-Time De-Staling of a Lagged Sovereign-Yield Signal

### A Calibration Study within the UFIS-X Macro Intelligence Engine

**Author:** Prashant Upadhyay
**Project:** UFIS-X — Unified Financial Intelligence System (Two-Brain + Tempo architecture)
**Document type:** Session working paper / technical report
**Date:** 14 June 2026
**Subject system:** `src/macro_engine/regime_classifier.py`, `src/ingestion/japan_macro.py`

---

## Abstract

This working paper documents a calibration study undertaken on the Japan macro-regime classifier at the core of the UFIS-X platform. Following the migration of the platform from synthetic to genuinely live data in a preceding session, the first real-data execution produced an anomalous classification: the system assigned the most severe regime label, `fiscal_crisis`, to the prevailing market state. This study investigates whether that classification reflected a genuine signal or an artefact of model and data deficiencies. A structured diagnostic procedure was applied, decomposing the classifier's decision into its constituent drivers and tracing each driver back to its underlying market input. Three distinct deficiencies were identified: a single-indicator sufficiency flaw whereby a hairline breach of one threshold alone triggered the top alarm; a velocity-degeneracy bug whereby the bond-yield momentum feature read structurally zero; and a data-staleness condition whereby the governing sovereign-yield series lagged the present by approximately two and a half months. Three corresponding interventions were designed, implemented, and verified: a corroboration-gating rule that renders an elevated yield level necessary but not sufficient for a crisis classification; a reconstruction of the velocity feature on its native monthly cadence; and a real-time de-staling mechanism that rolls the lagged monthly sovereign-yield print forward to the present using an exchange-traded fund (ETF) as a calibrated price proxy. Verification through a counterfactual battery and a historical-distribution comparison confirmed that the interventions behave as intended. The de-staled real-time read revealed that the corroborating momentum which had sustained the crisis classification was itself stale; once the input was refreshed, the system correctly resolved the regime to `carry_unwind`. The incidence of crisis classifications across a two-year history fell from 63 to 19 days. The study concludes that the original crisis label was an artefact of stale momentum acting upon an under-gated classifier, and that the elevated Japanese sovereign yield, while real and material, constitutes an unwind environment rather than a fiscal crisis. Implications for the regime engine, its limitations, and directions for further research are discussed.

---

## Table of Contents

1. **Background and Problem Statement**
   1.1 Introduction
   1.2 The UFIS-X regime engine and the four-state Japan stress taxonomy
   1.3 The data-provenance foundation: from synthetic fallback to live feeds
   1.4 The anomalous observation
   1.5 Problem statement and objectives
2. **Methodology**
   2.1 The classifier under examination
   2.2 Diagnostic procedure
   2.3 Root-cause analysis
   2.4 Intervention design
   2.5 Verification design
3. **Analysis and Research Findings**
   3.1 Evaluation quantities defined
   3.2 Diagnostic findings
   3.3 Empirical proxy selection and duration calibration
   3.4 Effect of corroboration gating
   3.5 Effect of real-time de-staling
   3.6 End-to-end product effect
   3.7 Conclusion
4. **Discussion**
   4.1 Interpretation of findings
   4.2 Implications for the regime engine and downstream modules
   4.3 Potential limitations of the study
   4.4 Suggestions for further research and improvement
5. **Conclusion and Future Prospects**
6. **References**
7. **Appendix A — Reproducibility notes**
8. **Appendix B — Selected code listings**

---

## Chapter 1 — Background and Problem Statement

### 1.1 Introduction

This study concerns the macroeconomic regime classifier that sits at the head of the UFIS-X decision pipeline. The classifier consumes a small set of Japan-specific market indicators and emits a single categorical regime label, together with a confidence score and a list of human-readable drivers. Every downstream module — the adaptive context layer, the credit-decision logic, and the five-pillar investment briefing — conditions its behaviour on this label. Consequently, the correctness and calibration of the classifier are of disproportionate importance: an error at this stage propagates, unmitigated, into every product surface the platform exposes. The objective of this chapter is to situate the present investigation within the recent development history of the platform and to articulate precisely the problem that motivated it.

### 1.2 The UFIS-X regime engine and the four-state Japan stress taxonomy

The regime engine classifies the prevailing Japanese macro-financial environment into one of four ordered states, reflecting an escalating thesis of carry-trade stress and fiscal-credibility risk. The four states are `carry_on` (baseline; the carry trade is profitable and the yen stable), `carry_stress` (early warning; the rate differential narrows and yen volatility rises), `carry_unwind` (active unwind; sharp yen appreciation and equity drawdown), and `fiscal_crisis` (the Japanese Government Bond, or JGB, market breaks down; a Bank of Japan intervention environment). The classifier is deliberately rule-based rather than learned, on the grounds that a fully interpretable decision is a prerequisite for institutional trust and for the auditability the platform's governance layer requires. Each rule contributes an integer score to one of three severity accumulators (`crisis`, `unwind`, `stress`), and a decision waterfall resolves the final label from the most severe accumulator that clears its activation threshold. The confidence score is derived from the magnitude of the firing accumulator, encoding the principle that a regime corroborated by multiple signals warrants greater confidence than one resting on a solitary indicator.

### 1.3 The data-provenance foundation: from synthetic fallback to live feeds

The present study would not have been possible without a foundation established in the immediately preceding session, which is recorded here for completeness. The platform had, until that point, executed almost exclusively on synthetic or canned data: a fixed point-in-time snapshot of the August 2024 yen-carry unwind served as the default input, and the nominally "live" execution path silently fell back to synthetically generated macro series. A root-cause investigation established that the application read its credentials solely from the process environment and that no mechanism existed to load the project's `.env` file; the consequence was that the Federal Reserve Economic Data (FRED) application key, though present in the file, was never seen, and every live execution therefore degraded to synthetic macro data without surfacing the degradation. The remediation introduced a minimal environment-file loader, wired all data lanes — structured releases, sovereign yields, and the unstructured narrative corpus — to their genuine live sources, corrected a console-encoding fault that had been truncating runs on the host platform, and instituted an honest per-lane provenance label. With these changes in place, the platform's first genuinely live execution became possible, and it is the output of that execution which this study takes as its point of departure.

### 1.4 The anomalous observation

The first genuinely live execution returned a regime classification of `fiscal_crisis` with a confidence of 0.85 — the single most severe label in the taxonomy, ordinarily reserved for an environment of bond-market breakdown and emergency central-bank intervention. This classification was unexpected. The accompanying market context did not, on cursory inspection, resemble a crisis: the CBOE Volatility Index (VIX) stood at 19.4, well within calm territory; the yen had depreciated, not appreciated, by two per cent over the trailing thirty days; and realised currency volatility was low. The discordance between the severity of the label and the apparent calm of the corroborating indicators motivated the investigation documented in the remainder of this report.

### 1.5 Problem statement and objectives

The central question of this study is whether the `fiscal_crisis` classification constituted a genuine signal worthy of action or an artefact of deficiencies in the classifier and its data supply. Three subsidiary objectives were defined. The first objective was to diagnose the precise mechanism by which the classification arose, attributing it to specific rules and specific market inputs. The second objective was to assess the validity and currency of those inputs, with particular attention to the possibility of data staleness. The third objective was to design, implement, and verify interventions that would render the classifier robust to the identified deficiencies without discarding its interpretability or its genuine sensitivity to fiscal-credibility risk.

---

## Chapter 2 — Methodology

### 2.1 The classifier under examination

The unit of analysis is the function `classify_single`, which receives a single point-in-time row of market indicators and returns a regime label, a confidence, and a driver list. Prior to intervention, the crisis accumulator was incremented under three conditions: by two points if the JGB ten-year yield met or exceeded the crisis threshold of 2.5 per cent; by two points under the "Truss pattern" of a depreciating yen coincident with rising JGB yields; and by one point if the VIX exceeded fifty. A crisis label was emitted whenever the accumulator reached two. The critical structural feature, and the one this study scrutinises, is that the yield-level condition alone contributed the full two points required for a crisis classification, rendering an elevated level *sufficient* in isolation.

### 2.2 Diagnostic procedure

The objective of this step was to attribute the anomalous classification to its precise causes by inspecting the classifier's own recorded reasoning and the raw market inputs upon which it operated. A diagnostic script was constructed to execute the live macro engine, extract the most recent classified row, and print both the firing drivers and the underlying indicator values. The same script independently retrieved the raw upstream series — the OECD monthly JGB yield, the FRED United States ten-year yield, and the Yahoo Finance USD/JPY spot rate — together with their observation dates, in order to verify the provenance and currency of each input rather than relying on the engine's forward-filled representation. This separation of the engine's internal state from the raw source data was essential, because it is precisely at the boundary between a lagged source and a forward-filled internal frame that a staleness artefact would be expected to manifest.

### 2.3 Root-cause analysis

The diagnostic established three distinct and compounding deficiencies, which are stated here and quantified in Chapter 3.

**Single-indicator sufficiency.** The recorded driver attributed the classification solely to the JGB yield breaching its crisis threshold. The breach margin was 0.015 percentage points (2.515 against 2.500). No other crisis or stress indicator was firing. The classifier had therefore assigned its most severe label on the strength of a single, hairline threshold crossing — a behaviour in direct tension with the engine's own stated design principle that confidence should reflect the number of corroborating signals.

**Velocity degeneracy.** The bond-yield momentum feature, `jgb_velocity`, read exactly zero. Inspection of its construction revealed the cause: the feature was computed as a thirty-row difference over a daily frame into which a *monthly* source series had been forward-filled. Because the most recent monthly observation had been held constant across all intervening daily rows, the thirty-row difference fell entirely within a flat region and evaluated to zero. The feature was thus structurally incapable of registering the rate of change it was intended to measure, and the classifier was effectively blind to JGB momentum.

**Source staleness.** The governing JGB series, the OECD Main Economic Indicators ten-year government-bond yield for Japan, is published at monthly cadence and with material lag. The most recent genuine observation was dated 1 April 2026, whereas the analysis date was 12 June 2026 — a staleness of seventy-four days. The "current" yield consumed by the classifier was therefore a value that was, at the time of execution, approximately two and a half months old.

### 2.4 Intervention design

#### 2.4.1 Corroboration gating

The objective of this intervention was to render an elevated yield level necessary but not sufficient for a crisis classification, thereby eliminating the single-indicator sufficiency flaw while preserving genuine sensitivity to corroborated fiscal stress. The yield-level condition was reduced from a two-point to a one-point contribution. A corroboration test was introduced whereby an elevated yield contributes a second point only if accompanied by at least one of four independent corroborating signals: rising JGB momentum, an elevated VIX, a rapidly collapsing rate differential, or a yen entering unwind territory. The Truss pattern, being inherently a two-signal condition, was retained as an independent route to a crisis classification. To ensure that an elevated yield never reverts to a falsely calm baseline when uncorroborated, an additional unwind-accumulator contribution was introduced so that an extreme yield, even in isolation, elevates the regime to at least `carry_unwind`.

#### 2.4.2 Velocity reconstruction

The objective of this intervention was to restore the JGB momentum feature to a meaningful state. The feature was reconstructed so as to follow the native cadence of its source. In the post-de-staling design (Section 2.4.3), the JGB series is rendered as a genuinely daily quantity, and the velocity is accordingly computed as a twenty-one-trading-day difference of that daily series, which corresponds to approximately one calendar month and recovers the current, rather than stale, momentum.

#### 2.4.3 Real-time de-staling via an ETF price proxy

The objective of this intervention was to roll the lagged monthly sovereign-yield print forward to the present without recourse to a paid real-time yield feed. An empirical survey of freely available instruments established that no direct, free, real-time JGB ten-year yield ticker exists in the manner that the symbol `^TNX` provides for the United States ten-year yield. However, several Tokyo-listed JGB exchange-traded funds were found to be live and current. The de-staling mechanism therefore adopts an anchor-and-nowcast design. The authoritative monthly OECD print serves as the anchor. The change in the JGB yield since the anchor date is *nowcast* from the price movement of a JGB ETF, exploiting the inverse relationship between bond price and yield. The conversion from price return to yield change is governed by the standard first-order bond-pricing identity,

    ΔP / P ≈ −D · Δy,

where `P` is the bond (or fund) price, `y` is the yield, and `D` is the modified duration. Rearranged for the yield change and expressed in percentage points, the nowcast is

    y_nowcast = y_anchor − ( P_t / P_anchor − 1 ) × 100 / D.

The modified duration `D` is not assumed but estimated empirically from the historical overlap between the monthly yield series and the ETF's monthly returns, with a fallback to a default value where the overlap is insufficient. Critically, the mechanism is protected by a correlation guard: the proxy is trusted only if its monthly returns exhibit a sufficiently strong *negative* correlation with monthly yield changes, as a genuine bond proxy must. Where this condition fails — most importantly when the environment is offline and the ETF series has degraded to synthetic data — the mechanism falls back to the raw monthly series and re-raises the staleness warning, ensuring that the de-staling never silently fabricates a yield path.

### 2.5 Verification design

The objective of this step was to confirm that the interventions behave as intended, both in isolation and end-to-end. Two complementary verification instruments were designed. The first was a counterfactual battery: a set of synthetic indicator rows constructed to probe the corroboration logic at its decision boundaries, including the critical case of a high but flat yield amid calm markets. The second was a historical-distribution comparison: the incidence of each regime across a two-year reconstructed history was recorded before and after each intervention, on the principle that a reduction in spurious crisis classifications, without the elimination of genuine ones, would evidence improved specificity. A final end-to-end execution of the full investment briefing confirmed that the corrected regime propagated correctly to the product surface.

---

## Chapter 3 — Analysis and Research Findings

### 3.1 Evaluation quantities defined

The following quantities provide the basis for the findings reported in this chapter.

**Regime label and confidence.** The categorical output of the classifier and its associated confidence, the latter computed as a monotone function of the firing severity accumulator. A confidence of 0.85 corresponds to a crisis accumulator of exactly two; a confidence of 0.75 corresponds to an unwind accumulator of exactly two.

**Driver attribution.** The ordered list of human-readable conditions that fired during a classification, recorded by the classifier itself. This quantity renders every decision auditable and is the primary instrument of the diagnostic.

**Implied modified duration.** The estimated sensitivity of the JGB ETF's price return to a change in the underlying yield, obtained by ordinary-least-squares regression of monthly returns on monthly yield changes over the overlap. A higher value indicates a longer-duration, more yield-sensitive instrument.

**Proxy correlation.** The Pearson correlation between the ETF's monthly returns and the monthly yield changes. A strongly negative value confirms that the instrument behaves as a bond; it serves as the gate that admits or rejects the proxy.

**Nowcast yield.** The de-staled estimate of the present JGB yield, produced by the anchor-and-nowcast mechanism of Section 2.4.3.

### 3.2 Diagnostic findings

The diagnostic confirmed that the `fiscal_crisis` classification rested upon a single hairline threshold crossing, uncorroborated by any other dimension of stress. The state of each indicator relative to its threshold is summarised in Table 3.2-i.

**Table 3.2-i — Corroboration scorecard for the anomalous live classification (as-of 12 June 2026).**

| Indicator | Live value | Threshold | Status |
|---|---|---|---|
| JGB 10-year level | 2.52 % | ≥ 2.50 % (crisis) | Fired (by 0.015 pp) |
| VIX | 19.4 | ≥ 50 (crisis) / ≥ 25 (stress) | Calm |
| Yen, 30-day change | +2.0 % (depreciating) | ≤ −4 % (unwind) | Calm |
| JPY realised volatility | 3.4 % | > 10 % (stress) | Calm |
| Rate-differential velocity | +6 bps | < −75 bps | Calm |
| JGB velocity | 0.0 pp | ≥ 0.15 pp (corroboration) | Blind (degenerate) |

The raw upstream inspection further confirmed the staleness condition. The OECD JGB series exhibited a genuine and material rise — 1.81 per cent in November 2025, rising monotonically through 2.06, 2.24, 2.11, and 2.35 per cent, to 2.515 per cent in April 2026 — but its most recent observation was dated 1 April 2026, seventy-four days prior to the analysis date. The momentum feature, computed over the forward-filled daily frame, read zero, confirming the velocity-degeneracy diagnosis.

### 3.3 Empirical proxy selection and duration calibration

The objective of this step was to select, from among the candidate JGB ETFs, the instrument most suitable as a yield proxy, and to calibrate its modified duration. Four Tokyo-listed candidates were evaluated against the OECD overlap. The results are reported in Table 3.3-i.

**Table 3.3-i — Candidate JGB ETF proxies: correlation and implied duration against the monthly OECD yield overlap.**

| Ticker | Proxy correlation | Implied modified duration | Return since anchor |
|---|---|---|---|
| `1482.T` | −0.42 | 16.4 | −0.19 % |
| `2510.T` | −0.84 | 14.8 | −0.26 % |
| `2561.T` | **−0.91** | **11.6** | −0.74 % |
| `1496.T` | −0.39 | 18.3 | +0.54 % |

The instrument `2561.T` was selected on the strength of its correlation of −0.91, which provides the clearest evidence of genuine bond-like behaviour, and its implied modified duration of 11.6 years, which is consistent with a long-dated Japanese government-bond index. This instrument was adopted as the default proxy, with its implied duration clamped to a plausible range and a fallback value applied where the overlap is insufficient or the correlation guard fails.

### 3.4 Effect of corroboration gating

The objective of this step was to verify that the corroboration logic resolves the decision boundaries correctly. The counterfactual battery, evaluated against the revised classifier, produced the results in Table 3.4-i.

**Table 3.4-i — Counterfactual battery: classifier response before and after corroboration gating.**

| Scenario | Prior logic | Revised logic |
|---|---|---|
| JGB 2.60 %, flat, calm markets | `fiscal_crisis` | **`carry_unwind`** (0.75) |
| JGB 2.60 %, rising +0.17 pp | `fiscal_crisis` | `fiscal_crisis` (0.85, corroborated) |
| JGB 2.60 %, VIX 40 | `fiscal_crisis` | `fiscal_crisis` (0.85, corroborated) |
| JGB 2.60 %, yen unwinding −5 % | `fiscal_crisis` | `fiscal_crisis` (0.85, corroborated) |
| JGB 1.20 %, calm | `carry_on` | `carry_on` (0.80) |

The decisive row is the first. Under the revised logic, an elevated but static yield amid calm markets no longer triggers the top alarm; it resolves instead to `carry_unwind`, and — by virtue of the additional unwind contribution — it does not revert to a falsely calm `carry_on`. Where genuine corroboration is present (rows two through four), the crisis classification is correctly retained.

### 3.5 Effect of real-time de-staling

The objective of this step was to quantify the effect of refreshing the JGB input on the present classification and on the historical distribution. The de-staling mechanism rolled the April anchor of 2.515 per cent forward to a nowcast of 2.578 per cent as-of 12 June 2026, via `2561.T`, at the calibrated duration of 11.6 years and correlation of −0.91. The reconstructed velocity feature read −0.013 percentage points, indicating that the yield, while elevated, had been approximately flat to marginally easing over the preceding month — in direct contrast to the stale +0.17-percentage-point reading that the prior, monthly-cadence reconstruction had reported. The effect on the present classification is reported in Table 3.5-i.

**Table 3.5-i — Latest-state indicators and classification, before and after de-staling.**

| Quantity | Before de-staling | After de-staling |
|---|---|---|
| JGB 10-year (as-of) | 2.515 % (1 April) | 2.578 % (12 June) |
| JGB velocity | +0.17 pp (stale) | −0.013 pp (current) |
| Corroboration | "rising fast" present | none (yield flat) |
| Regime | `fiscal_crisis` (0.85) | **`carry_unwind`** (0.75) |

The historical-distribution comparison provides the summary evidence of improved specificity. The incidence of `fiscal_crisis` classifications across the two-year reconstructed history fell progressively as each intervention was applied: from 63 days under the original classifier, to 56 days following corroboration gating and velocity reconstruction, to 19 days following de-staling. The monotone reduction, achieved without the elimination of genuinely corroborated crisis episodes, evidences that the interventions removed spurious classifications rather than suppressing the signal indiscriminately.

### 3.6 End-to-end product effect

A final execution of the full investment briefing confirmed that the corrected regime propagated faithfully to the product surface. The briefing reported a regime of `carry_unwind`, an honest provenance string confirming live FRED, yfinance, and RSS sources with the macro-surprise lane active, and a high-severity — rather than critical — alert advising a defensive, haven-favouring posture. The de-staling provenance was logged explicitly: *"JGB de-staled: OECD 2.515 % (as-of 30 April) → nowcast 2.578 % (as-of 12 June) via 2561.T [D = 11.6, corr = −0.91]."*

### 3.7 Conclusion

The findings establish that the original `fiscal_crisis` classification was an artefact of three compounding deficiencies. The elevated JGB yield is real and material — Japanese ten-year yields at 2.5 per cent represent a historically significant repricing — but it is a static elevation amid otherwise calm markets, and the momentum that had appeared to corroborate a crisis was a stale echo of a March-to-April move rather than a present condition. Once the classifier was gated for corroboration and the input refreshed to the present, the system correctly resolved the state to `carry_unwind`.

---

## Chapter 4 — Discussion

### 4.1 Interpretation of findings

The most instructive aspect of this study is the interaction between its three findings. The corroboration-gating intervention, applied in isolation, did not overturn the crisis classification, because the velocity-reconstruction intervention supplied a corroborating momentum signal of +0.17 percentage points. That signal, however, was itself an artefact of the staleness condition: it measured the March-to-April move, the most recent transition available in the lagged monthly series, and presented it as though it were current. Only when the third intervention refreshed the input to the present did the spurious corroboration dissolve, revealing a yield that was elevated but no longer rising. The episode is therefore a cautionary illustration of how a stale input can masquerade not merely as a stale *level* but as a stale *momentum*, and how such an artefact can survive an otherwise sound logical correction. It is also a vindication of the data-provenance work that preceded it: the deficiency was observable only because the system had been moved onto genuinely live data, and would have remained permanently hidden under the synthetic or snapshot regimes.

### 4.2 Implications for the regime engine and downstream modules

**Specificity without loss of sensitivity.** The corroboration-gating principle generalises beyond the JGB dimension. The engine's confidence semantics already encode the notion that corroborated states are more trustworthy; the intervention brings the *classification* rule into alignment with that pre-existing *confidence* philosophy, and the same necessary-but-not-sufficient structure could profitably be applied to the other accumulators.

**Provenance as a first-class output.** The explicit de-staling log and the per-lane provenance string demonstrate the value of treating data provenance as a reported quantity rather than an implementation detail. A regime label accompanied by its as-of date and its data lineage is materially more actionable, and more auditable, than the label alone.

**Propagation discipline.** Because every downstream module conditions on the regime label, the correction from `fiscal_crisis` to `carry_unwind` altered the entire briefing — its alert severity, its pillar activations, and its recommended posture. This sensitivity underscores that calibration effort is most efficiently spent at the head of the pipeline.

### 4.3 Potential limitations of the study

#### 4.3.1 Data limitations

**Residual lag in the anchor.** The de-staling mechanism refreshes the *change* in yield since the anchor, but the anchor itself remains a monthly OECD print. The mechanism is therefore only as accurate as the proxy's tracking of the true yield path, and a structural break in that relationship between monthly anchors would not be captured until the next print.

**Proxy fidelity.** A broad JGB ETF is an imperfect substitute for the specific ten-year point of the curve. Its duration reflects the whole of its holdings rather than the ten-year tenor alone, and its price incorporates accrued coupon and roll effects that introduce drift unrelated to yield. Over short horizons these effects are second-order, but they are not zero.

**Narrative supply.** The unstructured narrative lane is sourced from free really-simple-syndication feeds, which provide genuine but comparatively thin coverage relative to curated institutional transcripts, and whose camp attribution is approximate.

#### 4.3.2 Model limitations

**Rule-based thresholds.** The classifier remains a hand-specified rule system with fixed thresholds. Its interpretability is a deliberate and defensible choice, but its thresholds are not learned from labelled regime-transition data and may require periodic recalibration as the structural level of Japanese yields evolves.

**Single-name proxy and linear duration.** The de-staling relies on a single ETF and a first-order, linear duration approximation. The approximation neglects convexity, which becomes material for large yield moves, and the single-name dependence introduces an idiosyncratic-tracking risk that an ensemble of proxies would mitigate.

**Equal-weighted aggregation.** The broader engine continues to aggregate its components by equal weighting, a structure that is transparent but unoptimised, and which a fitted attention layer over the components could improve once labelled data are available.

#### 4.3.3 Contextual factors

**Cadence and calendar.** The analysis operates on daily business-day data and does not capture intraday dislocations. Differences between the United States, Japanese, and exchange-traded-fund trading calendars are reconciled by forward-filling, which is adequate for a regime read but introduces minor alignment noise.

**Absence of intervention signals.** The taxonomy reserves `fiscal_crisis` for a Bank of Japan intervention environment, yet no direct observation of central-bank operations enters the classifier. The crisis label is inferred entirely from market indicators, and a genuine intervention signal would strengthen the most severe classification.

### 4.4 Suggestions for further research and improvement

**A real-time sovereign-yield feed.** The cleanest resolution of the residual-lag limitation would be the incorporation of a JGB futures or direct-yield feed, which would supplant the anchor-and-nowcast approximation entirely and eliminate the dependence on a duration assumption.

**A proxy ensemble.** Combining several JGB ETFs, weighted by their proxy correlation, would reduce the idiosyncratic-tracking risk of the single-name approach and yield a more robust nowcast.

**Learned thresholds and weights.** With a labelled history of regime transitions, the fixed thresholds and equal weights could be replaced by fitted parameters, retaining the interpretable structure while improving calibration.

**Convexity correction.** Extending the price-to-yield conversion to second order would improve the nowcast's accuracy during large yield moves, at modest additional complexity.

**The outstanding profitability question.** This study has established that the system now produces an honest and defensible *regime read*. It has not addressed whether trading the resulting signals is *commercially profitable* — a question that requires a returns-based backtest with transaction costs, position sizing, and drawdown accounting, and which remains the principal open item for the platform as a whole.

---

## Chapter 5 — Conclusion and Future Prospects

This study set out to determine whether a live `fiscal_crisis` classification reflected a genuine signal or an artefact, and to remediate any deficiencies it exposed. A structured diagnostic attributed the classification to three compounding causes: a classifier that treated a single elevated indicator as sufficient for its most severe label; a momentum feature rendered degenerate by a cadence mismatch between a monthly source and a daily frame; and a sovereign-yield input lagging the present by approximately two and a half months. Three interventions were designed and verified in response: corroboration gating, which makes an elevated yield necessary but not sufficient for a crisis; velocity reconstruction, which restores the momentum feature to currency; and a calibrated ETF-proxy de-staling, which rolls the lagged anchor forward to the present under a correlation-guarded, duration-based nowcast. The combined effect was decisive. The de-staled read revealed that the corroborating momentum had itself been stale, and the corrected system resolved the regime to `carry_unwind`, reducing spurious crisis classifications across a two-year history from 63 to 19 days. The Japanese ten-year yield, at approximately 2.58 per cent, is confirmed to be genuinely and materially elevated, but the prevailing environment is one of carry unwind rather than fiscal crisis. The work both corrected a specific miscalibration and demonstrated, in microcosm, the value of genuine data provenance: the defect was visible only because the platform had been placed on live data, and its resolution has left the regime engine producing an honest, current, and auditable read of the world. The foremost prospect for future work is to advance from an honest *read* to a tested *edge* — to subject the platform's signals to a rigorous returns-based backtest and so address the question of commercial profitability that this and prior sessions have deliberately left open.

---

## Chapter 6 — References

The following sources, both external and internal to the project, were relied upon in the conduct of this study.

1. Federal Reserve Bank of St. Louis, *FRED Economic Data*. Series `DGS10` (Market Yield on U.S. Treasury Securities at 10-Year Constant Maturity) and `VIXCLS` (CBOE Volatility Index).
2. Organisation for Economic Co-operation and Development, *Main Economic Indicators*, series `IRLTLT01JPM156N` (Long-Term Government Bond Yields: 10-Year for Japan), distributed via FRED. Monthly cadence; the source of the staleness condition central to this study.
3. Yahoo Finance, accessed via the `yfinance` library. Instruments: `^TNX` (CBOE 10-Year U.S. Treasury Yield Index); `JPY=X` (USD/JPY spot); and the candidate JGB exchange-traded funds `1482.T`, `2510.T`, `2561.T`, and `1496.T`.
4. Standard fixed-income duration relationship, ΔP/P ≈ −D·Δy, as presented in F. J. Fabozzi, *Fixed Income Analysis* (CFA Institute Investment Series).
5. Bank of Japan monetary-policy normalisation and the yen-carry unwind of 5 August 2024 (Nikkei 225 decline of approximately 12.4 per cent), as referenced in the project's historical snapshot provenance.
6. Pedregosa et al., *Scikit-learn: Machine Learning in Python*, JMLR 12 (2011), for the logistic-regression and metric implementations used elsewhere in the platform's backtest harness.
7. Harris et al., *Array programming with NumPy*, Nature 585 (2020), for the regression and numerical routines underlying the duration calibration.
8. Internal project artefacts: `src/macro_engine/regime_classifier.py`; `src/ingestion/japan_macro.py`; `src/ingestion/fred_client.py`; `src/ingestion/market_data.py`; and the project's prior-session inspection record (memory store) documenting the data-provenance remediation summarised in Section 1.3.

---

## Appendix A — Reproducibility notes

The objective of this appendix is to record the conditions necessary to reproduce the findings.

- **Environment.** Python 3.13.5; NumPy 2.4.6; pandas 3.0.3; scikit-learn 1.8.0; `fredapi` and `yfinance` installed; executed from the project virtual environment with the working directory set to the `ufis/` package root.
- **Credentials.** A FRED application key present in `ufis/.env`, loaded by the environment-file shim in `src/utils/config.py`.
- **Invocation.** The live pipeline is executed as `python -m src`; the regime diagnostic and de-staling verification were conducted through short scripts driving `MacroEngine().run(persist=False)` and `classify_single`.
- **Caching caveat.** The ingestion layer caches each fetched series to `data/raw/` keyed by series identifier and date range. After a change of credentials — for example, the introduction of the FRED key — the `data/raw/fred` and `data/raw/market` caches must be cleared, or the prior synthetic series will be silently reused.
- **As-of dating.** All results are as-of the analysis date of 12 June 2026 (the latest available business day in the reconstructed frame); the OECD anchor is as-of 1 April 2026; the ETF proxy is current to 12 June 2026.

---

## Appendix B — Selected code listings

**Listing B-i — Corroboration-gated crisis test (`regime_classifier.py`).** An elevated yield contributes a single point and requires one of four corroborators to reach the crisis threshold; an extreme yield independently elevates the unwind accumulator so that it never reverts to a calm baseline.

```python
jgb_extreme = jgb >= float(thresholds.jgb_10yr_crisis_pct)
jgb_rising = jgb_vel >= 0.15
if jgb_extreme:
    score_crisis += 1
    drivers.append(f"JGB 10yr at {jgb:.2f}% breaches crisis threshold")
    corroborators = [
        ("JGB still rising fast", jgb_rising),
        ("VIX elevated", vix >= float(thresholds.vix_unwind)),
        ("rate differential collapsing", rate_diff_vel < -75),
        ("yen in unwind", jpy_chg <= float(thresholds.jpy_appreciation_30d)),
    ]
    fired = [name for name, cond in corroborators if cond]
    if fired:
        score_crisis += 1
        drivers.append("corroborated by: " + ", ".join(fired))
```

**Listing B-ii — Anchor-and-nowcast de-staling (`japan_macro.py`, abridged).** The monthly anchor is rolled forward via the ETF proxy under an empirically estimated duration, gated by a correlation guard that falls back to the monthly series on failure.

```python
overlap = pd.concat(
    [raw.diff().rename("dy"), etf.resample("ME").last().pct_change().rename("ret")],
    axis=1,
).dropna()
corr = float(overlap["dy"].corr(overlap["ret"])) if len(overlap) >= 6 else 0.0
if len(overlap) < 6 or corr > -JGB_PROXY_MIN_ABS_CORR:
    raise ValueError(f"proxy unreliable (corr={corr:.2f}, n={len(overlap)})")
slope = float(np.polyfit(overlap["dy"], overlap["ret"], 1)[0])   # ret ~= -D*dy
D = float(np.clip(-1.0 / slope if slope < 0 else JGB_PROXY_FALLBACK_DURATION, 6.0, 18.0))
# dP/P = -D*dy  ->  dy(pp) = -(dP/P)*100/D
destaled.loc[tail] = anchor_yield - (etf_tail / etf_anchor - 1.0) * 100.0 / D
```

---

*End of report.*

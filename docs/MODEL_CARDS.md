# UFIS — Model Cards (governance)

Governance documentation for the Two-Brain + Tempo layers, in the spirit of
SR 11-7. Every output in UFIS is traceable to its inputs; these cards record
purpose, method, calibration, and **limitations** for each component.

> Status: MVP demonstrator. Calibration is on the canonical Aug-2024 yen-carry
> episode + a synthetic corpus. Not validated for production lending/trading.

---

## 1. Numerical Brain — Japan Macro Regime Classifier
- **File:** `src/numerical_brain.py`, `src/macro_engine/regime_classifier.py`
- **Purpose:** Classify the Japan macro regime — `carry_on / carry_stress / carry_unwind / fiscal_crisis` — plus stress sub-indices.
- **Inputs:** USD/JPY (+30d change, vol), US/JP 10Y yields (rate differential + velocity), JGB level + velocity, VIX.
- **Method:** Interpretable rule waterfall (most-severe-first) with a confidence from corroborating-signal count. No black box.
- **Calibration (key thresholds, in `configs/config.yaml`):** JPY −4%/30d → unwind, −8% → *severe* unwind; JGB ≥ 2.5% → crisis level; VIX 25/35/50.
- **Calibration note (v6):** `fiscal_crisis` requires the **fiscal/JGB** dimension — JGB-driven, or the *Truss pattern* (yen **depreciating** while JGB yields rise). Extreme yen **appreciation** routes to a high-confidence `carry_unwind`, not crisis.
- **Calibration note (v7 — corroboration gating):** an elevated JGB *level alone is no longer sufficient* for `fiscal_crisis` — it scores +1 and requires a second corroborating signal (rising JGB velocity, VIX ≥ 35, rate-diff collapse, or yen in unwind); an extreme-but-uncorroborated level routes to `carry_unwind`. The `jgb_velocity` cadence bug (daily diff over a monthly forward-filled series → structural 0) was fixed. See [REGIME_CALIBRATION_STUDY.md](REGIME_CALIBRATION_STUDY.md).
- **Real-time JGB (v7 — de-staling):** the lagged monthly OECD JGB print is rolled forward to today via a JGB ETF price proxy (`2561.T`, corr −0.91, modified duration ≈ 11.6y) under a correlation guard (`japan_macro._destale_jgb`); falls back to monthly + staleness warning when offline.
- **Limitations:** Thresholds are event-calibrated, not statistically fitted. With a FRED key (auto-loaded from `.env`) macro is genuinely live; without it, rates/VIX fall back to a deterministic synthetic series. The de-staling anchor remains a monthly print between OECD releases.

## 2. Narrative Brain — Information Friction Layer (IFL)
- **File:** `src/narrative_brain.py`, `src/information_friction/*`
- **Purpose:** Turn narrative material (filings, calls, news, social) into quantitative friction signals.
- **Engines:** Narrative Drift, Executive Confidence, Narrative Cohesion, Contradiction, Macro Surprise, Information Decay.
- **Method:** TF-IDF cosine, lexicon densities, Jensen-Shannon divergence, sigmoid z-scores — all auditable; every score lists its matched terms. *No* embeddings/LLMs at this tier (deliberate cost choice).
- **Outputs:** `information_friction_index`, `institutional_alignment_index`, `macro_stress_index`, per-engine detail.
- **Limitations:** Lexicons are small (~40-80 terms) for auditability; TF-IDF ≠ semantic similarity; results scale with corpus quality/size. Sample corpus is illustrative.

## 3. Fusion — Adaptive Context Layer (ACL)
- **File:** `src/fusion.py`, `src/acl/adaptive_context.py`
- **Purpose:** Fuse `(MacroState, IFLState)` into `ACLAdjustments` → decision. The single point where the two brains meet.
- **Method:** Base regime tightening + friction tightening; divergence → retail-signal weight; macro-stress → surprise alert. **Narrative-aware nudge:** high narrative pressure can escalate the regime one step (max `carry_unwind`; never into `fiscal_crisis`, which needs the numerical fiscal trigger). Every adjustment carries a rationale string.
- **Limitations:** Fusion weights (friction→tightening 0.10, divergence→trust 0.50, etc.) are hand-set defaults; a fitted layer is future work once labelled regime-transition data exists.

## 4. Tempo Layer — Stakes-Aware Execution (v6 capstone)
- **File:** `src/tempo.py`
- **Purpose:** Decide *how much to think* per decision — which lanes run, how deep, how fast — scaled to stakes × time-sensitivity.
- **Method:** Tiered cascade. `classify(stakes × time)` → FAST / STANDARD / DEEP; cheap-first lanes within a latency budget; escalate to the expensive tier only when near a decision boundary at material stakes; anytime cutoff returns best-so-far; **mindful-ask** flags consequential skips on high-stakes decisions. Execution plan logged (`tempo_plan`).
- **Limitations:** Lane costs are an explicit *model* (placeholders for measured costs); the FinBERT/LLM lane is a **deferred execution hook** — the cascade *decision* is real, the heavy execution is wired later. Value-of-Information weighting is the planned upgrade (cascade logs are its training data).

## 5. Memory Layer — Regime Episodes, Recall & Concentration Risk
- **File:** `src/memory/` (`episode.py`, `coordinates.py`, `store.py`, `tiering.py`, `outcomes.py`, `integration.py`)
- **Purpose:** give the system experience rather than a log — recall what happened last time the world looked like this, and flag when a posture that appears diversified is really one bet.
- **Unit:** a *regime episode* binding world snapshot (`MacroState` + IFL indices), the decision taken (posture, active pillars, signals), and the realised outcome (filled later from prices, never guessed).
- **Recall method:** `macro similarity × regime adjacency × recency × outcome bonus`, reusing `CaseLayer`'s similarity shape and `REGIME_ADJACENCY` from the Information Decay engine. **Core-tier episodes are exempt from recency decay** — 2008 does not become less relevant to a carry unwind for being old.
- **Permanence tiers:** `core` (curated crisis canon, never evicted) / `mid` (consolidated through repeated recall) / `outer` (recent, decays). Eviction keeps the *connectors* (reconstruction recipe) plus a compressed summary and discards the bulk; `reconstruct()` re-derives from foundations.
- **Geometric coordinate — `concentration_risk`:** effective number of independent bets among the recommended instruments, via the participation ratio of the correlation-matrix eigenvalues, `(Σλ)²/Σλ²`, normalised to [0,1]; ≥0.65 raises a `[RISK]` alert. Falls back to a **labelled** regime prior when prices are unavailable (`concentration_basis` records which).
- **Calibration:** recall gate `recall@3 = 1.0`, MRR = 1.0 across five frozen fixtures (a 2008-shaped world returns 2008, etc.). Eviction verified to cause no recall regression. Live run measured 3.2 effective bets from 5 instruments.
- **Evidence basis:** geometry is admitted **only** as a risk coordinate. The pre-registered AlphaSphere study and its 2010–2018 replication agreed that projection stability detects hidden concentration (H4: ρ = −0.39 then −0.47) and disagreed on return generation (ΔSharpe +0.595 → +0.061). See `../Aphasphere/reports/REPLICATION.md`.
- **Limitations:** the layer is **additive** — it supplies context and warnings and does not move positions; that restraint follows directly from the failed return replication. Pillar 4's themes (robotics, eldercare) have no clean ticker and are excluded from the concentration measure rather than proxied badly. Outcomes need ~60 days to mature.

---

## Audit trail
Each `python -m src` run writes `artifacts/ufis_run_<ts>/{briefing,tempo_plan,thesis_ab}.json` —
a reproducible record of what fired, what was skipped and why, and how every decision was reached.
v4's `AuditLogger` / MLflow tracker can be wired in for persistent run history.
See [LOGGING_AND_MONITORING.md](LOGGING_AND_MONITORING.md) for the full observability
surface (logging, audit DB, drift & calibration, provenance).

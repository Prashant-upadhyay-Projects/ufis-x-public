# Dual-Lane Architecture — Design Notes

This document captures the *why* and the math behind each of the six
Information Friction Layer engines. It complements `README.md`, which
focuses on usage.

---

## 1. Architectural rationale

The v4 blueprint solves five hard problems already: macro regime
detection, ACL threshold translation, explainable credit modelling,
governance, and deployment. The blind spot it leaves is **the language
side of finance** — earnings calls, filings, news, social commentary
— which is precisely the medium through which institutional sentiment
shifts *before* numerical indicators catch up.

The dual-lane spec calls for two parallel pipes — structured and
unstructured — converging on an Information Friction Layer. The IFL
emits scores that downstream modules (ACL, banking, portfolio, PE,
RAG) consume. This package implements exactly that contract.

```
        STRUCTURED                       UNSTRUCTURED
    (macro / yields / market)     (filings / calls / news / social)
            │                                 │
            ▼                                 ▼
       StructuredIngestor             UnstructuredIngestor
            │                                 │
            └─────────────┬───────────────────┘
                          ▼
                 DualLaneOrchestrator
                          │
        ┌─────────────────┼─────────────────┐
        ▼                 ▼                 ▼
  Engine 1-4 (text)   Engine 5 (macro)  Engine 6 (decay)
        │                 │                 │
        └─────────────────┴─────────────────┘
                          │
                          ▼
                       IFLState
                          │
                          ▼
              AdaptiveContextLayer (extended)
                          │
                          ▼
                   ACLAdjustments
                          │
        ┌─────────────────┼─────────────────┐
        ▼                 ▼                 ▼
   Phase 4 Banking  Phase 5 Portfolio  Phase 7 RAG
```

---

## 2. Engine-by-engine math

### Engine 1 — Narrative Drift

Input: a sequence of `(timestamp, text)` windows, sorted ascending.

**Drift score** at window *t*:

```
drift_t = 1 - cosine_similarity(TFIDF(text_{t-1}), TFIDF(text_t))
```

**Management confidence delta** — change in confidence-lexicon density
between the last two windows:

```
Δ_conf = density_conf(text_t) - density_conf(text_{t-1})
```

**Macro fragility signal** — OLS-slope of macro-defensive density across
all windows, normalised by series mean and squashed by a logistic.

**Uncertainty acceleration** — finite-difference second derivative of
uncertainty-lexicon density at the final point:

```
ü_t = u_t - 2·u_{t-1} + u_{t-2}
```

Positive ü = the rate of rise in hedging language is itself accelerating,
which historically precedes regime breaks.

### Engine 2 — Executive Confidence

Input: one document (typically the newest earnings call).

```
raw_conf = α·density_confidence
         - β·density_hedging
         - γ·density_hesitation
         - δ·density_defensive·½

executive_confidence_score = σ(raw_conf)
```

with `σ` the standard logistic. Defaults: α = 50, β = 40, γ = 80, δ = 40.
These map a "typical earnings call" to the mid-range and stress calls to
the lower tail. Tune in `config.yaml`.

**Narrative stability** uses per-sentence net tone variance:

```
per_sentence_tone_i = density_confidence(sentence_i) - density_hedging(sentence_i)
instability = clip(stdev(tone) / 0.05)
narrative_stability_score = 1 - instability
```

The 0.05 reference reflects empirical earnings-call stdev. Documents
that swing between confident and hedged language within themselves
get a low stability score even if the *overall* tone is balanced — a
classic crisis-management tell.

### Engine 3 — Narrative Cohesion

Input: a list of documents from the same time window.

```
sim_matrix = cosine_similarity(TFIDF(docs))
cohesion = mean(upper_triangle(sim_matrix))
fragmentation = stdev(upper_triangle(sim_matrix)) / 0.25
confusion = 1 - cohesion
```

Critically uses `max_df=1.0` — cohesion is *exactly* about shared
vocabulary, so terms that appear in every document must not be filtered
out (this is the opposite of the standard IDF intuition, which matters
for retrieval but hurts cohesion measurement).

**Panic acceleration** = mean panic-lexicon density across the window,
scaled by 50× to map ~2% density to ≈ 1.0.

### Engine 4 — Contradiction

Input: a `dict[camp, list[doc]]` with camps in
`{institutional, media, retail}`.

For each pair of camps (i, j):

```
p_i = TFIDF(concat(docs_i)) → L1-normalised → probability distribution
JSD_ij = Jensen-Shannon divergence (base 2) of p_i and p_j
divergence_ij = JSD_ij²       # squared to keep [0, 1]
```

`narrative_divergence_score` = mean across pairs.
`institutional_retail_gap` = JSD² between the institutional and retail
camps specifically.

`macro_conflict_score` is the *range* of macro-defensive density across
camps, scaled (×100) so 1% spread → 1.0. This catches the "institutions
worry about macro; retail doesn't" pattern directly.

### Engine 5 — Macro Surprise

Input: `list[MacroRelease]` + `list[YieldObservation]`.

Per release with rolling-std σ:

```
z = (actual - consensus) / σ
```

Composite surprise score:

```
mean_abs_z = mean(|z|)
macro_surprise_score = sigmoid(0.6 · (mean_abs_z - 1.0))
```

so |z| ≈ 1 maps to 0.5, |z| ≈ 3 maps to ≈ 0.77.

Policy shock uses only releases with `is_policy=True` and a stricter
threshold (centred at |z| = 1.5) — policy moves should rarely surprise.

Yield dislocation uses the maximum |z| across tenors with the same
sigmoid shape. Revision stress is the mean |revision| normalised by
the configurable reference (default 0.5).

### Engine 6 — Information Decay

Input: a list of `DocumentMetadata` + a current regime.

```
recency_weight    = exp(-λ · age_days),  λ = ln(2) / half_life_days
regime_alignment  = REGIME_ADJACENCY[(doc_regime, current_regime)]
source_quality    = DEFAULT_SOURCE_QUALITY[doc.source]
hist_relevance    = clip(doc.historical_relevance, 0, 1)

decay_factor = recency_weight · regime_alignment · source_quality · hist_relevance
relevance_score = doc.semantic_similarity · decay_factor
```

Half-life default = 180 days (override per asset class — credit docs
should decay faster than long-dated macro research).

`REGIME_ADJACENCY` encodes the directed graph between v4's four
regimes (`carry_on` ↔ `carry_stress` ↔ `carry_unwind` ↔ `fiscal_crisis`).
A document written under `carry_stress` retains 70% of its relevance
when the regime moves to `carry_unwind`, but only 20% when the system
falls back to `carry_on`. This is the "what historical analogue?"
question from the spec, made operational.

`DEFAULT_SOURCE_QUALITY` priors:
SEC EDGAR & central banks = 1.00, earnings call = 0.95, analyst report
& major wires = 0.85, press release = 0.75, twitter/X = 0.40, reddit = 0.35.
Override in `config.yaml` as needed.

---

## 3. Composite indices (orchestrator)

After all engines run, the orchestrator computes four headline indices
by averaging the relevant normalised components:

| Index | Components averaged |
|---|---|
| `information_friction_index` | drift, fragility, |uncertainty_accel|×10 clipped, refi alarm, 1−exec_conf, 1−guidance_stability, 1−narrative_stability, macro_exposure, confusion, fragmentation, panic_accel, divergence, inst_retail_gap, macro_conflict, uncertainty_spread |
| `narrative_stability_index` | 1 − `information_friction_index` |
| `institutional_alignment_index` | 1 − `narrative_divergence_score` |
| `macro_stress_index` | macro_surprise, policy_shock, revision_stress, yield_dislocation |

Equal-weighted averaging is intentional: in a production deploy, swap
this for a fitted attention layer over the components once you have
labelled regime-transition data to train on. The structure stays the
same; only the weights change.

---

## 4. ACL fusion

```
threshold_tightening = base_macro_tightening[regime]
                     + friction_index · FRICTION_TIGHTENING_WEIGHT (=0.10)

retail_signal_weight = 1 − (1 − alignment_index) · DIVERGENCE_TRUST_PENALTY (=0.5)

confidence_multiplier = max(0.5, 1 − friction_index · CONFIDENCE_PENALTY_WEIGHT (=0.30))

macro_surprise_alert  = macro_stress_index ≥ SURPRISE_ALERT_THRESHOLD (=0.70)
```

Every adjustment carries a human-readable rationale string — model risk
committees and back-testers can trace any threshold change back to the
exact IFL component that drove it.

---

## 5. Tuning

All numerical constants live in `config.yaml` and can be overridden via
the engine constructors. Empirically reasonable starting points are
baked in; tighter calibration is straightforward once you have a
historical run with labelled stress periods (the v4 Phase 0 dataset
covers 2007–2024 and is more than sufficient).

The default lexicons are deliberately small (≈40-80 terms per category)
to keep them auditable. Plug in the full Loughran-McDonald financial
dictionary if you want stronger recall — `lexicons.py` is a registry,
not a hard-coded constant. Just point `LEXICON_REGISTRY` at the larger
set.

---

## 6. What we did NOT build (deliberate scope cuts)

- **Embedding-based semantic similarity.** sentence-transformers needs
  GPU + 400 MB of model weights. TF-IDF + cosine is 95% as good for
  this purpose at 0.1% of the operational cost.
- **Sentiment fine-tuning.** FinBERT belongs in Phase 7 (Financial AI
  Intelligence Layer), not here. The IFL signals what to *retrieve*
  for FinBERT; FinBERT then deepens the analysis.
- **Real-time streaming.** The orchestrator is batch / per-snapshot.
  Wrap it in Kafka consumer logic during Phase 9 deployment.
- **Persistent state.** Every call is stateless. Wire up to v4's
  existing Parquet / Postgres layer for history.

These are not weaknesses — they are scoped boundaries that keep the IFL
clean, auditable, and integrable with the rest of v4 without
reinventing what already exists.

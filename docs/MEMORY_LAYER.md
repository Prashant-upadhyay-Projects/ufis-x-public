# UFIS — Memory Layer

Turns a stateless briefing into a system that can say *"we have been here
before, and here is what happened last time."*

Built after — and shaped by — the AlphaSphere validation programme. Geometry
enters as a **risk coordinate**, not an alpha signal, because that is what the
pre-registered experiment and its 2010-2018 replication actually established
(`Aphasphere/reports/REPLICATION.md`).

---

## 1. The unit: a regime episode

`src/memory/episode.py` — a `MemoryEpisode` binds three things usually kept
apart:

| | |
|---|---|
| **what the world looked like** | `macro` snapshot + `ifl` indices |
| **what the system decided** | `posture`, `active_pillars`, `signals` |
| **what actually happened** | `outcome` — filled later, never guessed |

Only when all three live in one record can the system learn from its history
rather than merely log it.

## 2. Coordinates

`src/memory/coordinates.py` — the AlphaSphere scheme:

| Coordinate | Meaning | Status |
|---|---|---|
| longitude — `correlational_confidence` | breadth of independent agreement | confidence coord |
| latitude — `causal_confidence` | mechanistic corroboration | confidence coord |
| size — `conviction` | signal strength × participation | confidence coord |
| **colour — `concentration_risk`** | **hidden concentration in the posture** | **validated (H4)** |
| shell — `tier` | permanence: core / mid / outer | lifecycle |

**`concentration_risk` is the geometric contribution**, and the only one with
replicated evidence behind it. It answers the question H4 validated: when the
book looks diversified, is it actually one bet in several costumes? A
`carry_unwind` briefing reading SHORT EEM / LONG JPY / LONG gold / SHORT global
risk is not four positions — it is one risk-off position expressed four ways.

Method: the effective number of independent bets among the recommended
instruments, from the participation ratio of the correlation-matrix eigenvalues,

    effective_bets = (Σλ)² / Σλ²

which equals *n* for *n* uncorrelated positions and 1 when they collapse onto a
single factor. Normalised to [0,1]; ≥ 0.65 raises a `[RISK]` alert. When prices
are unavailable it falls back to a regime prior **labelled as such** in
`concentration_basis` — the coordinate is always present, never fabricated
silently.

## 3. Permanence tiers

`src/memory/tiering.py` — the shells of the sphere:

- **core** — the curated crisis canon (2008, 1998 LTCM, 2020, Aug-2024, 2013,
  2019). Never evicted, and **exempt from recency decay**: 2008 does not become
  less relevant to a carry unwind because it was long ago.
- **mid** — consolidated; earned its place through repeated recall.
- **outer** — recent or situational; decays, and is eventually evicted.

Eviction keeps the **connectors** (pointers to the foundations an episode can be
rebuilt from) plus a compressed summary, and discards the bulk —
`reconstruct(episode_id)` re-derives an account from those foundations. Forget
the theorem, keep the axioms.

## 4. Recall

`src/memory/store.py`:

    score = macro similarity × regime adjacency × recency × outcome bonus

reusing `CaseLayer`'s similarity shape and `REGIME_ADJACENCY` from the
Information Decay engine. Core episodes take `recency = 1.0`.

## 5. Learning loop

`src/memory/outcomes.py` — `backfill()` fills `outcome` from realised prices
once a forward window has closed, and leaves it `None` when it has not. An
unknown outcome stays unknown.

## 6. Visualisation

`src/memory/visualise.py` → `docs/memory_sphere_live.html` (generated, not
shipped in the public build — it renders a real memory store). Real episodes on
their shells: latitude = causal confidence, longitude = correlational
confidence, size = conviction, **colour intensity = concentration risk**, lines
= reconstruction recipes. Hover for the episode.

## 7. Ratchet gates

`src/memory/eval.py` — memory-internal steps gate on **recall quality**
(`recall@k` over frozen fixtures: show it a 2008-shaped world, it must return
2008); agent/decision steps gate on **realised performance**. The ledger at
`artifacts/memory/ledger.md` refuses steps backwards.

Current: **recall@3 = 1.0, MRR = 1.0** across all five fixtures.

## Usage

```python
from src.memory import RegimeMemory
from src.memory.outcomes import backfill
from src.memory.visualise import render

mem = RegimeMemory(); mem.seed_core()      # pin the crisis canon
hits = mem.recall(macro_dict, "carry_unwind", k=3)
backfill(mem)                               # close the loop when windows mature
render(mem)                                 # refresh the live sphere
```

Recall and episode-writing are wired into `run_briefing(use_memory=True)`
(default), which appends analogue lines and the concentration warning to the
briefing alerts and records each run.

## Deliberate limits

- The layer is **additive**: it supplies context and warnings, and does not move
  positions. That follows directly from the replication — geometry earned the
  right to warn, not to trade.
- Pillar 4's themes (robotics, eldercare) have no clean single ticker and are
  excluded from the concentration measure rather than proxied badly.
- Outcomes need ~60 days to mature, so a fresh install has none until its first
  episodes age.

# UFIS — UK Deployment Guide

**For a UK boutique hedge fund. Current as of 2026-08-01.**

What the system does for a UK book, what it is entitled to claim, and what it is
not. If you read only one section, read §6.

Build state and the engineering record live in [UK_PORT.md](UK_PORT.md); this is
the operator's view.

---

## 1. What you get

A daily read on UK macro stress and a defensive posture for a sterling book.

```bash
.venv/Scripts/python.exe -m src --market uk              # the briefing
.venv/Scripts/python.exe -m src.portfolio --market uk --json   # sized book + hedge
```

The briefing gives a **regime**, five **pillars** with conviction and directional
signals, **alerts**, and **historical analogues** drawn from a UK crisis canon.
The portfolio command turns the active pillars into a vol-targeted, regime-scaled
book and — given your actual positions as CSV — proposes a hedge.

## 2. The regime ladder

`stable → funding_stress → gilt_stress → fiscal_crisis`

Driven by four dimensions: the **10-year gilt** (OECD monthly, de-staled daily
through `IGLT.L`), **sterling** (`GBPUSD=X`), the **US–UK rate differential**,
and **VIX** as a global risk proxy.

Escalation is **corroboration-gated**: a single breached threshold raises the
regime one step, but `fiscal_crisis` needs either a second confirming signal or
the credibility pattern — sterling selling off *while* gilt yields rise. That is
the September 2022 signature, and it is what the system is built to catch.

Thresholds are **rolling percentiles** of each feature's own trailing two years,
not fixed levels. See §6.3 for what that costs you.

## 3. The five pillars

| # | Pillar | Expression |
|---|---|---|
| 1 | **Gilt dislocation** | short `IGLT.L`, long gold — duration stress and LDI-style forced selling |
| 2 | **Sterling stress** | short `GBPUSD` — fiscal credibility and rate differentials |
| 3 | **BoE–Fed divergence** | long `TLT`, short the SONIA strip |
| 4 | **Domestic vs international earners** | long `^FTSE`, short `^FTMC` — weak sterling flatters overseas earnings and squeezes domestics |
| 5 | **Global risk-off contagion** | long gold, short `^FTMC` — watches Japan as context |

A pillar activates at conviction ≥ 0.45. Pillar 4 is direction-dependent: it is a
*weak-sterling* trade and goes dormant when sterling is firm or range-bound.

## 4. The hedge overlay

`propose_overlay` regresses your book against a **UK home-risk factor**
(`^FTMC` + `GBPUSD=X`) and proposes trades to neutralise part of that beta —
0% in `stable`, 25% / 60% / 80% up the ladder. Never 100%: a point estimate of
beta does not deserve full confidence.

It withholds a hedge when beta is within one standard error of zero, and says so
rather than trading on noise.

## 5. Operating it

```bash
# Before trusting any number — are all UK inputs real, current, in range?
.venv/Scripts/python.exe tools/audit_data_provenance.py --market uk --strict

# Threshold health (UK should read OK; Japan reads STALE by design — see 6.3)
.venv/Scripts/python.exe -m src.monitoring.runner --force --market uk

# System health, all hard checks
.venv/Scripts/python.exe -m src.monitoring.status

# The decisive historical test
.venv/Scripts/python.exe tools/test_uk_ldi_2022.py
```

A `FRED_API_KEY` in `ufis/.env` is required. Without one the system falls back to
synthetic series for anything it cannot fetch — **validation paths now refuse
this outright**, but the live briefing will still run and will say so. After
changing the key, clear `data/raw/fred` and `data/raw/market` or the cached
series is reused.

Records: rotating log `logs/ufis_x.log` · audit rows `artifacts/audit/audit_log.db`
· per-run artifacts `artifacts/ufis_run_<ts>/` · memory `data/embeddings/regime_memory.json`.

---

## 6. What this is entitled to claim — read before using it

### 6.1 It detects its own canonical crisis

`tools/test_uk_ldi_2022.py` — September 2022 LDI / mini-budget:

| | |
|---|---|
| Crisis window (1 Sep – 15 Nov 2022) | **32/54 days flagged severe (59%)** |
| Calm 2021 control | **0% false positives** |
| 23 Sep (mini-budget) · 28 Sep (BoE intervention) | both **`fiscal_crisis`**, via the credibility pattern |

Both conditions that matter are met: it sees the event, and it stays quiet when
nothing is happening.

### 6.2 The overlay result is ILLUSTRATIVE, not proven

Full backtest, 2015–2026, `^FTSE` benchmark, a £10m book:

| arm | annRet | annVol | Sharpe | maxDD |
|---|---|---|---|---|
| book_unhedged | 4.0% | 11.2% | 0.36 | −29.2% |
| **book_hedged** | 4.2% | 9.3% | **0.45** | **−22.8%** |

Drawdown cut 6.5pp at no return cost. **Do not present this as proven.**

- The window contains **one** major UK crisis. Japan's equivalent covers 19.5
  years and several.
- **The result is fragile.** Removing a lookahead bug reclassified ~1% of days
  and moved drawdown-saved from 4.2pp to 6.5pp — a **55% relative swing** on the
  headline. A number that sensitive is one draw from a distribution, not a
  measurement.
- The gilt proxy correlates **−0.58** with the OECD series, against the JGB
  proxy's −0.91. The UK long-rate dimension is measurably weaker than Japan's.
- No narrative in the backtest: historical RSS does not exist, so pillar
  activation is regime-only. The live system also uses narrative friction.

### 6.3 Relative thresholds — what they buy and what they cost

UK thresholds are rolling percentiles, and they are **calibrated**: each fires
within 0.2pp of its design rate over its own window. Japan's absolute thresholds
are **STALE** — two fire on 100% of recent days and two on 0%.

The cost is real and you should know it: a percentile threshold can never go
stale, and can never say *"this decade was calm."* It fires a roughly fixed
fraction of the time by construction.

| | Japan (absolute) | UK (percentile) |
|---|---|---|
| `fiscal_crisis` days | **0.55%** | **8.9%** |
| severe days | 10.8% | 20.4% |

**A UK `fiscal_crisis` reading is a weaker statement than a Japan one.** Treat
the regime as a relative stress ranking, not an absolute alarm.

### 6.4 Japan contagion is OFF, deliberately

The Japan→UK channel is built, tested and reproducible. An A/B gained **5 crisis
days for 7 false positives**, and no threshold setting pays. In the LDI window
Japan *was* in crisis for 13 of 54 days and contributed **nothing**, because UK
indicators had already flagged those days.

Japan's stress is **concurrent with** UK stress, not leading it. Pillar 5 still
*watches* Japan as human context; the classifier does not act on it.

Enable with `market.contagion_enabled: true` only if you re-run
`tools/contagion_ab.py` on new data and it earns it.

### 6.5 What it is not

- **Not an alpha source.** The standalone sized strategy has a Sharpe near zero.
  The value is the overlay and the regime read.
- **Not a general bear-market timer.** Validated on fiscal/funding stress, not on
  equity drawdowns generally.
- **Not a substitute for a risk system.** No intraday risk, no margin modelling,
  no capacity or market-impact limits. Costs are modelled, not incurred.
- **Not calibrated on outcomes yet.** The calibration check reports
  INSUFFICIENT until enough episodes mature.

### 6.6 Known open issues

| Issue | Impact |
|---|---|
| `japan_macro.py::_destale_jgb` still tail-only | Japan backtests read month-stale JGB yields. No UK impact |
| Gilt proxy under-tracks (−0.58) | UK long-rate dimension weaker than Japan's |
| Same-day repeat runs crowd analogues | Several runs in one day push real crisis analogues off the recall list |
| Japan policy rate monthly, ~60d stale | Not consumed by the classifier; matters if it is ever wired in |

---

## 7. The honest one-paragraph summary

UFIS-UK reads four UK macro dimensions and a narrative lane into a four-state
regime, and issues a defensive posture with sized positions, a home-risk hedge,
recalled historical analogues and a concentration warning. It reliably detects
September 2022 and stays quiet in calm periods. Its hedge overlay cut drawdown
6.5pp on an 11-year backtest — **on one crisis, with a result sensitive enough
to a 1% regime-path change that it should be read as directional evidence, not a
measured edge.** Use it to know what regime you are in and to size defensively.
Do not use it to predict returns.

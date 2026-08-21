# UFIS — Position Sizing & Portfolio Overlay

**Built 2026-07-31.** Turns a direction into a quantity, and a house view into a
hedge on the book you actually hold. This was the last structural gap between a
validated risk lens and something a fund can use.

```bash
python -m src.portfolio --capital 10000000
python -m src.portfolio --book data/sample_book.csv --capital 10000000
python tools/validate_sizing.py       # 15 falsifiable checks
```

---

## 1. The constraint that shapes everything: no Kelly

Kelly sizing — and every variant of it — sizes from an **expected-edge estimate**.
The AlphaSphere replication specifically failed to establish an edge out of
sample (ΔSharpe +0.595 → +0.061), and the returns backtest found the regime
signal to be defensive rather than return-generating.

Sizing off an edge we could not reproduce would smuggle back in exactly the claim
the evidence rejected, wearing the costume of rigour. So every lever here is
estimable **without** any edge claim:

| Lever | What entitles it | Effect |
|---|---|---|
| **Volatility targeting** | Needs only a vol estimate | Sets base size |
| **Regime scaling** | The validated defensive finding (Nikkei 2008: −35% → −0.7%) | Scales gross exposure |
| **Concentration haircut** | The replicated H4 finding (ρ −0.39, −0.47) | Cuts gross when bets aren't independent |

Conviction tilts positions *relative to one another*. It never raises gross.

## 2. The sizing stack

```
conviction → relative weights
   → inverse-vol weighting → portfolio vol scalar (to target)
   → regime scalar         → concentration haircut
   → position & leverage caps → sized book
```

### 2.1 Regime scaling

| Regime | Gross scalar |
|---|---|
| `carry_on` | 1.00 |
| `carry_stress` | 0.80 |
| `carry_unwind` | 0.50 |
| `fiscal_crisis` | 0.30 |

### 2.2 The concentration haircut — the derivation

For *n* equally-weighted positions of volatility σ, portfolio volatility is
≈ σ/√n when independent and ≈ σ when perfectly correlated. With `N_eff`
*effective* bets, realised volatility is ≈ σ/√N_eff — so sizing that assumed *n*
independent bets overshoots by √(n/N_eff). The correction is therefore

```
concentration_scalar = √(N_eff / n)
```

which is **1.00** for a genuinely diversified book and **0.45** for five
positions that are secretly one bet. `N_eff` is the participation ratio of the
correlation-matrix eigenvalues — the *same* measure the memory layer uses, so the
risk lens and the sizer cannot disagree with each other.

### 2.3 Constraints

Max position 25% of capital · max gross leverage 1.5× · max vol scalar 3.0× ·
minimum vol floor 2% (prevents dividing by a near-zero vol estimate).

### 2.4 Honest reporting

The sizer states when it **cannot** reach its target rather than quietly
under-risking:

```
· target vol NOT reached: 5.0x leverage would be needed but the cap is 3.0x
  — the instruments are too low-volatility for a 10% target at this gross
· expected vol 2.2% is well under the 10% target — deliberate: regime and
  concentration scalars cut gross by design
```

Under-shooting is the safe direction, but a silent miss is still a miss.

## 3. The portfolio overlay

Sizing answers *"how big should a fresh position be"*. The overlay answers the
question a fund actually asks: **given what I already own, how much
carry-unwind risk am I carrying, and what neutralises it?**

```
book returns → regress on the carry factor → beta
    → hedge ratio = −beta × hedge_fraction(regime)
    → concrete hedge trades in notional
```

**The carry factor** is `0.5·EEM + 0.5·USD/JPY` — long carry-funded risk, short
yen strength. `JPY=X` is yen per dollar, so it *falls* when the yen bids, which
is the move that hurts a carry book.

**Hedge fraction by regime:** `carry_on` 0%, `carry_stress` 25%,
`carry_unwind` 60%, `fiscal_crisis` 80%. Never 100% — a point estimate of beta
does not deserve full confidence, and over-hedging a noisy beta converts one risk
into another.

**Two refusals built in.** The overlay declines to trade when the exposure is not
real: if `|beta| < 1 standard error` it withholds the hedge and says the exposure
is indistinguishable from noise; if R² is below 0.10 it flags that the factor
explains little of the book's variance, so the hedge addresses only a small share
of total risk.

### Worked example

A £10m book (SPY, EEM, Toyota, MUFG, TLT) in `carry_unwind`:

```
book carry beta +0.77 (R² 0.59); hedging 60% leaves residual beta +0.31
  EEM    SHORT  2,322,380   short EM equities — the carry-funded leg
  JPY=X  SHORT  2,322,380   long yen (short USD/JPY) — the repatriation bid
```

## 4. Validation

`tools/validate_sizing.py` — **15/15 passing**. The claims are about *risk*, and
each is falsifiable. Notably absent is any claim about returns: a sizing layer
cannot manufacture an edge, and pretending otherwise is how risk systems become
marketing.

| Claim | Result |
|---|---|
| C1 Vol targeting delivers the target | 5%/10%/20% targets hit within 4.3% |
| C2 Regime scaling monotone in stress | 0.653 > 0.522 > 0.327 > 0.196 |
| C3 Haircut tracks real diversification | 4.9 eff bets → 0.99; 1.1 eff bets → 0.46 |
| C4 Constraints never breached | position ≤ 25%, gross ≤ 1.5× |
| C5 Degenerate inputs fail safe | no signals / zero capital → flat book |

## 5. Limitations

- **A hedge costs money in a rising market.** That is what a hedge is. The
  returns backtest found this signal defensive, not return-generating.
- **Beta is a trailing estimate**, not a guarantee. It is reported with its
  standard error and R² so the uncertainty travels with the number.
- **Instrument coverage is partial.** Pillar 4's themes (robotics, eldercare)
  have no clean single ticker and are excluded rather than proxied badly, so the
  sized book expresses less than the full briefing.
- **No transaction costs or market impact** in the sizing itself; the returns
  backtest models costs, the sizer does not.
- **Single-factor overlay.** It hedges carry exposure specifically — the risk
  this system has evidence about — not general market beta.

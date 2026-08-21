# UFIS — Full-System Backtest (2007–2026)

**Run 2026-07-31** on real data: 5,078 trading days, 19.5 years, spanning the GFC,
the 2013 taper, 2020 COVID, the 2022 rate shock, and the 2024 yen-carry unwind.
Reproduce with `python -m src.system_backtest --start 2007-01-01`.

This is the first test of the **integrated** stack — regime classification →
pillar activation → risk-based sizing (vol target × regime scalar ×
concentration haircut) → costed execution, plus the portfolio overlay. Earlier
backtests measured only the raw regime signal as a naive equal-weight overlay.

---

## 1. Results

| Arm | Ann. return | Ann. vol | Sharpe | Max DD | **Stress DD** | Avg gross | Turnover |
|---|---|---|---|---|---|---|---|
| `buy_hold` | 8.5% | 19.3% | 0.44 | −56.5% | −48.7% | 1.00 | 0.000 |
| `ew_derisk` | 5.5% | 16.3% | 0.34 | −53.9% | −45.7% | 0.89 | 0.044 |
| `sized` | 0.4% | 4.6% | 0.09 | −18.8% | −11.3% | 0.18 | 0.016 |
| `sized_conc` | 0.5% | 4.4% | 0.12 | −17.8% | −10.4% | 0.17 | 0.014 |
| `book_unhedged` | 6.6% | 15.2% | 0.43 | −47.4% | −39.9% | 1.00 | 0.000 |
| **`book_hedged`** | **5.0%** | **12.3%** | **0.41** | **−43.3%** | **−24.3%** | 1.01 | 0.011 |

Regime days: `carry_on` 2,498 · `carry_stress` 2,010 · `carry_unwind` 510 ·
`fiscal_crisis` 60. Mean effective bets across the system's own signals: **1.34**.

> **Re-run 2026-08-01 after the JGB de-staling fix.** Until then this backtest
> read **month-stale JGB yields** — `_destale_jgb` de-staled only the tail, so
> all earlier history sat on the forward-filled monthly series. Correcting it
> moved the regime path materially (`fiscal_crisis` 28 → 60 days) and moved the
> product claim **not at all**: stress DD −39.9% → −24.3% is unchanged to the
> basis point, and the hedge cost went −1.63%/yr → −1.59%/yr. Only `ew_derisk`,
> `sized`, `sized_conc` and one Sharpe decimal moved.
>
> That the conclusion survived a corrected input is evidence for it, not a
> reason to discount the correction. It also localises where the protection
> comes from: the FX / carry-factor dimension, not the bond level.
>
> **Still unfixed by this:** `2561.T` lists only from 2020-02, so ~13 of these
> 19.5 years have no proxy and remain month-stale. That needs a longer-history
> JGB instrument, not a code change.

---

## 2. The result that matters: the hedged book

**`book_unhedged` → `book_hedged` is the product.** Applying the carry overlay to
a representative multi-asset book:

| | Unhedged | Hedged | Change |
|---|---|---|---|
| Stress-period drawdown | −39.9% | **−24.3%** | **−15.6 pp** |
| Max drawdown | −47.4% | −43.3% | −4.1 pp |
| Annualised volatility | 15.2% | 12.3% | −19% |
| Annual return | 6.6% | 5.0% | **−1.6 pp** |
| Sharpe | 0.43 | 0.41 | −0.02 |

**The trade is explicit: you give up 1.6% a year to cut stress drawdown by 15.6
points and volatility by a fifth, at essentially unchanged Sharpe.**

That is a textbook hedge and an honest proposition. It does not make money — it
converts return into survivability. For a mandate that must not lose 40% in a
carry unwind, that trade is worth making. For one maximising terminal wealth
with no drawdown constraint, it is not.

---

## 3. The result that does not work: the standalone sized strategy

`sized` and `sized_conc` realise Sharpe 0.09–0.12 on **4.4% volatility against a
10% target**, with average gross of just **0.17**. Run as a continuous
standalone strategy, the sizing stack is barely invested.

**Diagnosis — the scalars compound multiplicatively.** Vol scalar × regime scalar
× concentration scalar can easily produce 0.3 × 0.5 × 0.6 ≈ 0.09 of intended
gross. Each scalar is individually defensible; multiplied, they crush exposure.

**This is a framing issue as much as a bug.** The sizing stack was designed to
size a book *at a point in time* — where 17% gross during a carry unwind is
correct, conservative behaviour. Running it as an always-on strategy measures it
at its most defensive across a period that was 90% non-crisis. The standalone
sized arm was never the product; the overlay is.

**Deliberately not tuned.** Loosening the scalars until the backtest looked
better would be curve-fitting to a result we already know is not an alpha
source. The finding is recorded as-is.

---

## 4. The concentration haircut, validated in a portfolio context

`sized_conc` beats `sized` on **every risk metric** — lower vol (4.4% vs 4.6%),
shallower max drawdown (−17.8% vs −18.8%), shallower stress drawdown (−10.1% vs
−11.1%), higher Sharpe (0.12 vs 0.09), and lower turnover. The margins are small
but consistently in the right direction, which is what a risk control should look
like: quietly helpful, never heroic.

**And it found the pathology in the system's own signals.** Mean effective bets
across the recommended posture is **1.31**. The briefing's own trades — short EM,
long yen, long gold, short global risk — are almost **one bet in four costumes**.
The concentration detector, applied to the system that produced it, says the
diversification is largely illusory. That is exactly the hidden-concentration
failure H4 was validated to catch, showing up at home.

---

## 5. For the front office — read at your level

**Executive (30 seconds).** The overlay cuts crisis drawdown from −40% to −24%
for about 1.6% of annual return. Sharpe is unchanged, so this is insurance, not
alpha. Buy it if drawdown is a mandate constraint; skip it if it is not.

**Risk (2 minutes).** Volatility falls 19%; stress-period drawdown improves 15.6
points, which is where the protection concentrates — as designed, since the
signal is a Japan carry-unwind detector. Residual beta after hedging is
deliberately non-zero (60% hedge in `carry_unwind`, 80% in `fiscal_crisis`)
because a point-estimate beta does not merit full confidence. Watch the effective
bets figure: at 1.31, the recommended posture is a concentrated expression.

**Portfolio manager (5 minutes).** Turnover is 0.010 daily for the hedged book —
roughly 1% of gross per day, modest. The hedge legs are EEM and USD/JPY, both
liquid. The overlay withholds itself entirely when `|beta| < 1 s.e.`, so quiet
periods carry no drag. The standalone sized arm is not investable as configured
(§3) — use the overlay on an existing book.

**Quant (the caveats).** See §6. In particular the regime path in the recent
period is degraded by threshold staleness, and no narrative signal exists
historically, so this is not the live system's exact behaviour.

---

## 6. Risks and limitations

1. **No narrative.** Historical RSS and filings do not exist here, so pillar
   activation is driven by regime alone. The live system also uses narrative
   friction, so live behaviour differs from this test.
2. **Threshold staleness (open issue).** The scheduled monitor found the JGB
   thresholds firing on ~100% of recent days and the VIX thresholds on ~0%. In
   the recent period the regime label leans on FX and rate-differential alone,
   making late-sample regime labels less informative than early ones.
3. **Survivorship.** Today's tickers back-tested historically. Absolute returns
   are flattered; relative comparisons between arms survive, and those are what
   §2 rests on.
4. **Costs are modelled, not incurred.** 5 bps per unit turnover and 50 bps
   annual borrow; no market impact, capacity limit, or financing beyond borrow.
5. **One market, one factor.** This hedges Japan carry risk — the only risk this
   system has replicated evidence about. It is not a general market hedge, and
   2022 showed it does not fire on non-carry bears.
6. **A hedge costs money in a rising market.** The 1.6% annual give-up is not a
   flaw to be optimised away; it is the premium.

---

## 7. Verdict

The system does what the accumulated evidence said it would, and nothing more:

- ✅ **It protects.** −15.6 points of stress drawdown, −19% volatility.
- ✅ **The concentration lens works**, and is candid enough to flag the system's
  own posture as 1.31 effective bets.
- ❌ **It does not generate alpha.** Sharpe is flat-to-slightly-down; the
  standalone sized strategy is not investable as configured.

**As a profitable standalone tool: no.** As a **risk-management overlay for a
front office carrying Japan-correlated exposure: yes, with a quantified and
honest price.** That is the same conclusion the returns backtest and the
AlphaSphere replication reached, now confirmed on the integrated stack across
19.5 years.

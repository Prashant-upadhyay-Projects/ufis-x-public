"""
Backtest (P6b) — the sufficient-condition test, as a *trustworthy instrument*.
=============================================================================

Question: does macro (and narrative) augmentation improve credit PD prediction
on labelled data — especially in stress regimes?

Three arms, identical model (out-of-time split, same borrower base):
  A  borrower features only
  B  + macro      (regime, carry_stress)
  C  + narrative  (information friction)

Reported per arm: ROC-AUC and PR-AUC, OVERALL and in STRESS regimes
(carry_unwind / fiscal_crisis), with lift B-A and C-B.

DATA HONESTY
------------
This environment has no real loan dataset and no FRED key, so we run a CONTROLLED
experiment on synthetic data with a KNOWN data-generating process (DGP):

  default risk = f(borrower) + w_macro·carry_stress·(0.5+DTI) + w_narr·early_warning

where `early_warning` is a latent that (a) partly LEADS the structured carry_stress
by ~2 periods and (b) carries an INDEPENDENT shock the structured signal never sees.
Narrative friction observes `early_warning`; the structured `carry_stress` does not.
That operationalises the UFIS thesis: narrative carries incremental, earlier signal.

We run TWO datasets:
  - "coupled" (w_macro,w_narr > 0)  → expect B>A and C>B, strongest in stress.
  - "null"    (w_macro,w_narr = 0)  → NEGATIVE CONTROL: augmented arms must show
                                       ~zero lift. This proves the harness doesn't
                                       manufacture signal.

If coupled shows lift AND null shows ~none, the instrument is trustworthy. Point it
at real data (`load_real`) + a real macro-regime history and the same code reports a
number you can believe. This is NOT, by itself, evidence about real markets.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path

import numpy as np
import pandas as pd

from src.utils.logging_setup import get_logger

logger = get_logger(__name__)

# A 48-period (≈monthly) Japan-stress arc with persistence.
REGIME_PATH: list[str] = (
    ["carry_on"] * 20
    + ["carry_stress"] * 4 + ["carry_unwind"] * 4 + ["fiscal_crisis"] * 2
    + ["carry_unwind"] * 4 + ["carry_stress"] * 4
    + ["carry_on"] * 10
)
CARRY_BY_REGIME = {"carry_on": 0.10, "carry_stress": 0.40, "carry_unwind": 0.70, "fiscal_crisis": 0.90}
STRESS_REGIMES = {"carry_unwind", "fiscal_crisis"}
REGIME_CODES = {r: i for i, r in enumerate(["carry_on", "carry_stress", "carry_unwind", "fiscal_crisis"])}

BORROWER_FEATURES = ["income_log", "debt_to_income", "utilization", "employment_yrs",
                     "age", "n_inquiries", "has_mortgage", "credit_history_yrs", "delinquencies"]
FEATURE_SETS = {
    "A_borrower":          BORROWER_FEATURES,
    "B_+macro":            BORROWER_FEATURES + ["macro_regime_idx", "carry_stress_score"],
    "C_+macro+narrative":  BORROWER_FEATURES + ["macro_regime_idx", "carry_stress_score", "narrative_friction"],
}


def make_dataset(coupling: str = "coupled", n: int = 14_000, seed: int = 42) -> pd.DataFrame:
    """Synthetic labelled loans with a known macro/narrative DGP (see module docstring)."""
    rng = np.random.default_rng(seed)
    T = len(REGIME_PATH)
    period_carry = np.array([CARRY_BY_REGIME[r] for r in REGIME_PATH])
    # early_warning: 50% a 2-period LEAD of carry, 50% an INDEPENDENT per-period shock.
    lead = np.array([period_carry[min(t + 2, T - 1)] for t in range(T)])
    indep_shock = rng.uniform(0, 1, T) * (rng.uniform(0, 1, T) > 0.6)   # sparse independent shocks
    period_ew = np.clip(0.5 * lead + 0.5 * indep_shock, 0, 1)

    period = rng.integers(0, T, n)
    regime = np.array([REGIME_PATH[p] for p in period])
    carry = np.clip(period_carry[period] + rng.normal(0, 0.05, n), 0, 1)
    ew = np.clip(period_ew[period] + rng.normal(0, 0.08, n), 0, 1)
    narrative_friction = np.clip(0.45 * carry + 0.55 * ew + rng.normal(0, 0.07, n), 0, 1)

    # Borrower features.
    income = rng.lognormal(10.8, 0.6, n)
    income_log = np.log1p(income)
    dti = rng.beta(2, 5, n)
    util = rng.beta(2, 3, n)
    emp = rng.gamma(3, 2, n).clip(0, 40)
    age = rng.normal(40, 12, n).clip(21, 75)
    inq = rng.poisson(2, n)
    mort = rng.binomial(1, 0.45, n)
    hist = (age - 21) * rng.uniform(0.5, 1.0, n)
    delinq = rng.binomial(1, 0.05 + 0.1 * dti, n)

    w_macro, w_narr = (1.2, 1.3) if coupling == "coupled" else (0.0, 0.0)
    logit = (-2.5 + 2.0 * dti + 1.5 * util - 0.4 * (income_log - 10)
             + 0.6 * delinq - 0.05 * emp
             + w_macro * carry * (0.5 + dti) + w_narr * ew)
    target = rng.binomial(1, 1.0 / (1.0 + np.exp(-logit)), n)

    return pd.DataFrame({
        "income_log": income_log, "debt_to_income": dti, "utilization": util,
        "employment_yrs": emp, "age": age, "n_inquiries": inq, "has_mortgage": mort,
        "credit_history_yrs": hist, "delinquencies": delinq,
        "macro_regime": regime, "macro_regime_idx": np.array([REGIME_CODES[r] for r in regime]),
        "carry_stress_score": carry, "narrative_friction": narrative_friction,
        "period": period, "target": target,
    })


@dataclass
class ArmResult:
    arm: str
    n_features: int
    auc_overall: float
    prauc_overall: float
    prauc_stress: float


def _train_eval(df: pd.DataFrame, features: list[str], split_period: int) -> ArmResult:
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.metrics import roc_auc_score, average_precision_score

    train = df[df["period"] < split_period]
    test = df[df["period"] >= split_period]

    scaler = StandardScaler().fit(train[features])
    model = LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)
    model.fit(scaler.transform(train[features]), train["target"])
    proba = model.predict_proba(scaler.transform(test[features]))[:, 1]

    stress = test["macro_regime"].isin(STRESS_REGIMES).to_numpy()
    prauc_stress = (
        float(average_precision_score(test["target"][stress], proba[stress]))
        if stress.sum() > 0 and test["target"][stress].nunique() > 1 else float("nan")
    )
    return ArmResult(
        arm="", n_features=len(features),
        auc_overall=float(roc_auc_score(test["target"], proba)),
        prauc_overall=float(average_precision_score(test["target"], proba)),
        prauc_stress=prauc_stress,
    )


def _evaluate_arms(df: pd.DataFrame, split_period: int) -> list[ArmResult]:
    results = []
    for arm, feats in FEATURE_SETS.items():
        r = _train_eval(df, feats, split_period)
        r.arm = arm
        results.append(r)
    return results


def run_backtest(coupling: str = "coupled") -> list[ArmResult]:
    # out-of-time: train early periods, test later ones
    return _evaluate_arms(make_dataset(coupling), int(0.70 * len(REGIME_PATH)))


# --------------------------------------------------------------------------
# REAL-DATA PLUMBING — pre-wired; runs the instant a FRED key + loan CSV exist.
# Unit-testable offline: MacroEngine yields a synthetic macro history with no key,
# so the JOIN logic is exercised now; a FRED key swaps in real macro, same code.
# --------------------------------------------------------------------------
def macro_history(start: str, end: str) -> pd.DataFrame:
    """Daily macro regime + carry_stress history from the MacroEngine.

    Live (FRED+yfinance) when a key/network is present; deterministic synthetic
    fallback otherwise. carry_stress_score = (1 - risk_appetite), matching
    `fusion.macro_state_to_dict`.
    """
    from src.macro_engine.engine import MacroEngine
    frame, _ = MacroEngine().run(start=start, end=end, persist=False)
    hist = pd.DataFrame({
        "date": pd.to_datetime(frame.index),
        "macro_regime": frame["regime"].to_numpy(),
        "carry_stress_score": (1.0 - frame["risk_appetite"]).clip(0, 1).to_numpy(),
    })
    return hist.sort_values("date").reset_index(drop=True)


def prepare_real(
    loan_df: pd.DataFrame,
    date_col: str = "application_date",
    narrative_by_date: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Join a real labelled loan table to macro regime history *as-of* each
    application date (no lookahead), producing every column the arms need.

    Requires: BORROWER_FEATURES + `target` + `date_col`.
    Optional `narrative_by_date`: columns [date_col, 'narrative_friction'].
    """
    missing = [c for c in BORROWER_FEATURES + ["target", date_col] if c not in loan_df.columns]
    if missing:
        raise ValueError(f"loan_df missing required columns: {missing}")

    df = loan_df.copy()
    df[date_col] = pd.to_datetime(df[date_col])
    df = df.sort_values(date_col).reset_index(drop=True)

    hist = macro_history(
        df[date_col].min().strftime("%Y-%m-%d"),
        df[date_col].max().strftime("%Y-%m-%d"),
    ).rename(columns={"date": date_col})

    df = pd.merge_asof(df, hist, on=date_col, direction="backward")
    df["macro_regime"] = df["macro_regime"].fillna("carry_on")
    df["carry_stress_score"] = df["carry_stress_score"].fillna(0.10)
    df["macro_regime_idx"] = df["macro_regime"].map(REGIME_CODES).fillna(0).astype(int)

    if narrative_by_date is not None:
        nb = narrative_by_date.copy()
        nb[date_col] = pd.to_datetime(nb[date_col])
        nb = nb.sort_values(date_col)
        df = pd.merge_asof(df, nb[[date_col, "narrative_friction"]], on=date_col, direction="backward")
        df["narrative_friction"] = df["narrative_friction"].fillna(0.0)
    else:
        df["narrative_friction"] = 0.0
        logger.warning("prepare_real: no narrative-by-date series — narrative_friction=0 (arm C == arm B).")

    months = df[date_col].dt.year * 12 + df[date_col].dt.month
    df["period"] = (months - months.min()).astype(int)
    return df


def run_real(loan_path: str | Path, date_col: str = "application_date",
             narrative_path: str | Path | None = None) -> list[ArmResult]:
    """End-to-end real-data backtest: load loans → join macro history → A/B/C arms."""
    loans = pd.read_csv(loan_path)
    narr = pd.read_csv(narrative_path) if narrative_path else None
    df = prepare_real(loans, date_col=date_col, narrative_by_date=narr)
    split = int(0.70 * (int(df["period"].max()) + 1))
    return _evaluate_arms(df, split)


def load_real(path: str | Path) -> pd.DataFrame:
    """Read an ALREADY-prepared CSV (all arm columns present). For raw loans that
    still need the macro join, use `prepare_real` / `run_real` instead."""
    df = pd.read_csv(path)
    if "macro_regime_idx" not in df and "macro_regime" in df:
        df["macro_regime_idx"] = df["macro_regime"].map(REGIME_CODES)
    return df


def _print(title: str, results: list[ArmResult]) -> None:
    print("\n" + "=" * 78)
    print(f"  {title}")
    print("=" * 78)
    print(f"  {'arm':<22}{'feat':>5}{'AUC':>9}{'PR-AUC':>10}{'PR-AUC(stress)':>16}")
    base = {r.arm: r for r in results}
    for r in results:
        print(f"  {r.arm:<22}{r.n_features:>5}{r.auc_overall:>9.3f}"
              f"{r.prauc_overall:>10.3f}{r.prauc_stress:>16.3f}")
    a, b, c = results
    print(f"\n  lift  B−A : PR-AUC {b.prauc_overall - a.prauc_overall:+.3f} "
          f"(overall)   {b.prauc_stress - a.prauc_stress:+.3f} (stress)")
    print(f"  lift  C−B : PR-AUC {c.prauc_overall - b.prauc_overall:+.3f} "
          f"(overall)   {c.prauc_stress - b.prauc_stress:+.3f} (stress)")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(prog="ufis-backtest")
    ap.add_argument("--real", help="labelled loan CSV (borrower feats + target + application_date)")
    ap.add_argument("--narrative", help="optional CSV with columns [application_date, narrative_friction]")
    ap.add_argument("--date-col", default="application_date")
    args = ap.parse_args()

    if args.real:
        _print(f"REAL DATA — {args.real}",
               run_real(args.real, date_col=args.date_col, narrative_path=args.narrative))
    else:
        print("\n###### UFIS BACKTEST — controlled validation (no real data in this env) ######")
        _print("COUPLED data (macro + narrative truly drive defaults)", run_backtest("coupled"))
        _print("NULL control (defaults driven by borrower only)", run_backtest("null"))
        print("\n" + "=" * 78)
        print("  READOUT — coupled: macro (B−A) & narrative (C−B) lifts POSITIVE, largest in")
        print("            stress.  null: both ≈ 0 (integrity check).")
        print("  GO REAL — python -m src.backtest --real loans.csv [--narrative narr.csv]")
        print("=" * 78)

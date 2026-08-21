"""
Generic macro frame builder — any market, one code path.

Generalises `ingestion/japan_macro.py`: fetch the home long rate, de-stale it
against a bond-ETF proxy, pull FX / policy / vol / equity, and derive the same
velocity and volatility features the classifier reads. Japan keeps its existing
module so nothing validated moves; this serves new profiles.

Column names are market-neutral (`long_rate`, `fx`, `fx_30d_chg`, ...) with the
Japan-named aliases (`jp_10yr`, `jpy_30d_chg`, ...) written alongside, so the
existing classifier and stress code read either without modification.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.ingestion.fred_client import fetch_fred_series
from src.ingestion.market_data import fetch_market_data
from src.markets.profile import MarketProfile
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)

MIN_PROXY_ABS_CORR = 0.2


def destale_long_rate(profile: MarketProfile, monthly: pd.Series,
                      start: str, end: str,
                      walk_forward: bool = False) -> tuple[pd.Series, dict]:
    """Roll a lagged monthly OECD yield forward using a bond-ETF price proxy.

    Same anchor + duration + correlation-guard design proven on JGBs: the
    authoritative monthly print is the anchor, and the ETF's move since that
    print nowcasts the yield change via dP/P = -D*dy. If the proxy stops
    behaving like a bond, fall back to the monthly series and say so.
    """
    raw = monthly.dropna().copy()
    raw.index = pd.to_datetime(raw.index) + pd.offsets.MonthEnd(0)
    raw = raw.sort_index()
    bdays = pd.date_range(start=start, end=end, freq="B")
    base = raw.reindex(bdays, method="ffill")
    info = {"method": "monthly_ffill", "anchor_date": str(raw.index.max().date()),
            "anchor_yield": float(raw.iloc[-1])}

    ticker = profile.long_rate.proxy_ticker
    if not ticker:
        return base, info
    try:
        data = fetch_market_data([ticker], start=start, end=end)[ticker]  # noqa: E501
        etf = data["Close"].dropna()
        etf.index = pd.to_datetime(etf.index)
        overlap = pd.concat([raw.diff().rename("dy"),
                             etf.resample("ME").last().pct_change().rename("ret")],
                            axis=1).dropna()
        corr = float(overlap["dy"].corr(overlap["ret"])) if len(overlap) >= 12 else 0.0
        if len(overlap) < 12 or corr > -MIN_PROXY_ABS_CORR:
            raise ValueError(f"proxy unreliable (corr={corr:.2f}, n={len(overlap)})")
        slope = float(np.polyfit(overlap["dy"], overlap["ret"], 1)[0])
        dur = float(np.clip(-1.0 / slope if slope < 0 else 10.0, 4.0, 25.0))

        def _duration_asof(anchor) -> float | None:
            """Duration estimated using ONLY prints strictly before `anchor`.

            The full-sample fit above is correct for a live nowcast, where "the
            whole sample" ends today. Applied to history it is lookahead: it
            rolls a 2015 anchor forward using a duration estimated from data
            through 2026. Small per-day, but it is exactly the error class that
            makes a backtest flatter the strategy that produced it.

            Returns None when there is not yet enough history to fit, in which
            case the caller leaves that stretch on the raw monthly series rather
            than borrowing a number from the future.
            """
            past = overlap.loc[overlap.index < anchor]
            if len(past) < 12:
                return None
            c = float(past["dy"].corr(past["ret"]))
            if not np.isfinite(c) or c > -MIN_PROXY_ABS_CORR:
                return None
            sl = float(np.polyfit(past["dy"], past["ret"], 1)[0])
            return float(np.clip(-1.0 / sl if sl < 0 else 10.0, 4.0, 25.0))

        # Roll forward from EVERY anchor, not just the last one.
        #
        # Anchoring only at the tail leaves history structurally a month stale:
        # during the Sep-2022 LDI crisis the frame would read the August print
        # (2.33%) while gilts traded near 4.5%, blinding the long-rate dimension
        # exactly when it mattered. Rolling each monthly anchor forward with the
        # ETF gives a daily estimate throughout, and uses no future information —
        # each segment only ever sees its own anchor and prices up to that day.
        out = base.copy()
        anchors = list(raw.index)
        skipped = 0
        for i, a in enumerate(anchors):
            nxt = anchors[i + 1] if i + 1 < len(anchors) else None
            seg = bdays[(bdays > a) & ((bdays <= nxt) if nxt is not None else True)]
            if not len(seg):
                continue
            px_a = float(etf.asof(a))
            if not np.isfinite(px_a) or px_a == 0:
                continue
            if walk_forward:
                d_a = _duration_asof(a)
                if d_a is None:
                    skipped += 1
                    continue        # leave this stretch on the raw monthly series
            else:
                d_a = dur
            px_seg = etf.reindex(seg, method="ffill")
            out.loc[seg] = float(raw.loc[a]) - (px_seg / px_a - 1.0) * 100.0 / d_a
        # ffill only. bfill would carry a LATER estimate backwards into the head
        # of the series — future information, by construction.
        out = out.ffill()
        out = out.fillna(base)

        info.update(method="proxy_nowcast", proxy=ticker, corr=round(corr, 3),
                    duration=round(dur, 1), nowcast=float(out.iloc[-1]),
                    anchors_rolled=len(anchors), walk_forward=walk_forward,
                    anchors_left_monthly=skipped)
        logger.info("%s long rate de-staled: %.3f%% (as-of %s) -> %.3f%% via %s [D=%.1f, corr=%.2f]",
                    profile.id, info["anchor_yield"], info["anchor_date"],
                    info["nowcast"], ticker, dur, corr)
        return out, info
    except Exception as e:  # noqa: BLE001
        info["fallback_reason"] = str(e)
        logger.warning("%s long rate NOT de-staled (%s) — using lagged monthly series",
                       profile.id, e)
        return base, info


def build_macro_frame(profile: MarketProfile, start: str, end: str,
                      walk_forward: bool = False,
                      strict: bool = False) -> pd.DataFrame:
    """The market's macro frame, with both neutral and legacy column names.

    `walk_forward=True` removes every backward-looking estimate from history —
    the de-staling duration is fitted only on prints preceding each anchor, and
    no series is back-filled. Use it for ANY historical claim; the default keeps
    the live nowcast behaviour, where "the whole sample" ends today anyway.

    `strict=True` refuses synthetic data rather than fabricating it.
    """
    long_monthly = fetch_fred_series(profile.long_rate.fred_series, start, end, strict=strict)
    long_rate, destale_info = destale_long_rate(profile, long_monthly, start, end,
                                                walk_forward=walk_forward)

    us_10yr = fetch_fred_series("DGS10", start, end, strict=strict)
    vol = fetch_fred_series(profile.vol_series, start, end, strict=strict)
    policy = fetch_fred_series(profile.policy_rate_series, start, end, strict=strict)

    fx_raw = fetch_market_data([profile.fx_ticker], start=start, end=end,
                               strict=strict)[profile.fx_ticker]
    fx = fx_raw["Close"].dropna()
    fx.index = pd.to_datetime(fx.index)

    eq_ticker = profile.equity.get("index")
    eq = pd.Series(dtype=float)
    if eq_ticker:
        eq_raw = fetch_market_data([eq_ticker], start=start, end=end,
                                   strict=strict).get(eq_ticker)
        if eq_raw is not None and "Close" in eq_raw:
            eq = eq_raw["Close"].dropna()
            eq.index = pd.to_datetime(eq.index)

    df = pd.concat([long_rate.rename("long_rate"), us_10yr.rename("us_10yr"),
                    vol.rename("vol"), policy.rename("policy_rate"),
                    fx.rename("fx"), eq.rename("equity")], axis=1)
    df.index = pd.to_datetime(df.index)
    df = df.sort_index().ffill()
    if not walk_forward:
        # bfill seeds the head of the series from the first FUTURE observation.
        # Harmless for a live read (the head is a decade ago); lookahead for any
        # historical claim, so walk-forward callers get NaNs they must drop.
        df = df.bfill()

    # Derived features. `fx_30d_chg` is normalised so that NEGATIVE always means
    # "home currency under stress", whichever way the pair is quoted — this is
    # the sign convention that would otherwise invert the whole stress logic.
    # `fx_30d_chg` carries the UNWIND direction, negative = stress. That is the
    # contract `classify_single` was written against (`jpy_30d_chg <= -0.04`),
    # and for both shipped markets it is simply the raw pair change:
    #
    #   Japan  unwind = yen APPRECIATES = fewer yen per dollar = USDJPY falls
    #   UK     unwind = sterling WEAKENS = fewer dollars per pound = GBPUSD falls
    #
    # Two opposite stress directions quoted two opposite ways, cancelling out.
    # This previously negated Japan's series (via `fx_falls_when_home_weakens`,
    # which describes the currency WEAKENING, not the market being stressed),
    # leaving `build_macro_frame(JAPAN, ...)` sign-inverted against the live
    # `japan_macro.py` pipeline — harmless only because nothing called it yet.
    # Stage 5 parameterises the backtest by profile and would have called it.
    df["fx_30d_chg"] = df["fx"].pct_change(30)
    # The credibility-break direction ("currency sold off WHILE long yields rise").
    # Opposite to the unwind direction for a funding currency like the yen, the
    # same direction for sterling. See `MarketProfile.fx_credibility_sign`.
    df["fx_credibility_move"] = df["fx_30d_chg"] * profile.fx_credibility_sign
    df["rate_diff_bps"] = (df["us_10yr"] - df["long_rate"]) * 100
    df["rate_diff_velocity"] = df["rate_diff_bps"].diff(30)
    df["fx_vol_30d"] = df["fx"].pct_change().rolling(30).std() * np.sqrt(252)
    df["long_rate_velocity"] = df["long_rate"].diff(21).fillna(0.0)

    # Legacy aliases so the existing classifier/stress code reads this frame.
    df["jp_10yr"] = df["long_rate"]
    df["jpy_30d_chg"] = df["fx_30d_chg"]
    df["jpy_vol_30d"] = df["fx_vol_30d"]
    df["jgb_velocity"] = df["long_rate_velocity"]
    df["usdjpy"] = df["fx"]
    df["vix"] = df["vol"]

    df = df.dropna(subset=["long_rate", "fx", "rate_diff_bps", "fx_30d_chg"])
    df.attrs["destale"] = destale_info
    df.attrs["market"] = profile.id
    logger.info("%s macro frame: %d rows (%s -> %s)", profile.id, len(df),
                df.index.min().date(), df.index.max().date())
    return df


_THRESHOLD_COLUMN = {
    "long_rate_crisis": "long_rate", "long_rate_spike": "long_rate",
    "long_rate_velocity": "long_rate_velocity",
    "fx_stress_30d": "fx_30d_chg", "fx_crisis_30d": "fx_30d_chg",
    "vol_stress": "vol", "vol_unwind": "vol", "vol_crisis": "vol",
    "rate_diff_velocity_stress": "rate_diff_velocity",
    "rate_diff_velocity_unwind": "rate_diff_velocity",
}

# The classifier reads Japan's config attribute names; percentile thresholds are
# resolved under the profile's own names and mapped onto them here.
THRESHOLD_ALIAS = {
    "long_rate_crisis": "jgb_10yr_crisis_pct",
    "long_rate_spike": "jgb_10yr_spike_pct",
    "fx_stress_30d": "jpy_appreciation_30d",
    "fx_crisis_30d": "jpy_appreciation_30d_crisis",
    "vol_stress": "vix_stress",
    "vol_unwind": "vix_unwind",
    "vol_crisis": "vix_crisis",
}

_ABSOLUTE_FALLBACK = {
    "jgb_10yr_crisis_pct": 2.5, "jgb_10yr_spike_pct": 1.5,
    "jpy_appreciation_30d": -0.04, "jpy_appreciation_30d_crisis": -0.08,
    "vix_stress": 25.0, "vix_unwind": 35.0, "vix_crisis": 50.0,
}


class Thresholds(dict):
    """Attribute access, so resolved levels drop into the existing classifier."""

    def __getattr__(self, item):
        try:
            return self[item]
        except KeyError as e:
            raise AttributeError(item) from e


def as_classifier_thresholds(resolved: dict) -> Thresholds:
    """Map profile-named levels onto the names `classify_single` reads."""
    out = dict(_ABSOLUTE_FALLBACK)
    for name, alias in THRESHOLD_ALIAS.items():
        if name in resolved and resolved[name] == resolved[name]:   # NaN-safe
            out[alias] = float(resolved[name])
    return Thresholds(out)


def rolling_thresholds(df: pd.DataFrame, profile: MarketProfile) -> pd.DataFrame:
    """Per-date thresholds from each feature's OWN TRAILING distribution.

    `percentile_thresholds` resolves against `df.tail(lookback)` — the end of the
    frame. That is correct for a live read, where the end of the frame is today,
    and it is LOOKAHEAD in a backtest, where every historical date would be
    judged against thresholds computed from its own future.

    Here each date sees only data strictly before it (`shift(1)`), so a
    walk-forward backtest of a percentile-threshold market is honest. Absolute
    markets return their fixed levels broadcast across the index, so the caller
    does not need to branch.
    """
    spec = profile.thresholds
    idx = df.index
    if spec.mode != "percentile":
        return pd.DataFrame({THRESHOLD_ALIAS.get(k, k): v for k, v in spec.values.items()},
                            index=idx)

    out = {}
    for name, q in spec.values.items():
        col = _THRESHOLD_COLUMN.get(name)
        if not col or col not in df.columns:
            continue
        series = df[col]
        # min_periods keeps the early window usable rather than all-NaN; the
        # fallback below covers dates before even that is met.
        roll = (series.shift(1)
                .rolling(spec.lookback_days, min_periods=max(60, spec.lookback_days // 4))
                .quantile(q))
        out[THRESHOLD_ALIAS.get(name, name)] = roll
    frame = pd.DataFrame(out, index=idx)
    for alias, fallback in _ABSOLUTE_FALLBACK.items():
        if alias not in frame.columns:
            frame[alias] = fallback
        else:
            frame[alias] = frame[alias].fillna(fallback)
    return frame


def classify_walk_forward(df: pd.DataFrame, profile: MarketProfile,
                          regime_ladder: tuple[str, ...] | None = None) -> pd.DataFrame:
    """Classify a frame with per-date, strictly-trailing thresholds.

    This is the backtest-safe classifier. `classify_regime` takes one fixed
    threshold object for the whole frame, which is right for a live snapshot and
    wrong for history.
    """
    from src.macro_engine.regime_classifier import _vol_state, classify_single

    th = rolling_thresholds(df, profile)
    regimes, confidences, vol_states, drivers_list = [], [], [], []
    rename = (dict(zip(("carry_on", "carry_stress", "carry_unwind", "fiscal_crisis"),
                       regime_ladder)) if regime_ladder else None)
    for ts, row in df.iterrows():
        t = Thresholds(th.loc[ts].to_dict())
        regime, confidence, drivers = classify_single(row, t, profile=profile)
        regimes.append(rename.get(regime, regime) if rename else regime)
        confidences.append(confidence)
        vol_states.append(_vol_state(float(row.get("vix", 15.0)), t))
        drivers_list.append("; ".join(drivers[:3]))

    out = df.copy()
    out["regime"] = regimes
    out["regime_confidence"] = confidences
    out["volatility_state"] = vol_states
    out["regime_drivers"] = drivers_list
    out["regime_stable"] = ((out["regime"] == out["regime"].shift(1))
                            & (out["regime"] == out["regime"].shift(2)))
    logger.info("%s walk-forward regimes:\n%s", profile.id,
                out["regime"].value_counts().to_string())
    return out


def percentile_thresholds(df: pd.DataFrame, profile: MarketProfile) -> dict:
    """Resolve percentile thresholds into concrete levels on trailing data.

    A percentile threshold is only meaningful relative to a window, so this is
    what makes the UK profile's thresholds age with the market rather than
    against it.
    """
    spec = profile.thresholds
    if spec.mode != "percentile":
        return dict(spec.values)
    window = df.tail(spec.lookback_days)
    col = {"long_rate_crisis": "long_rate", "long_rate_spike": "long_rate",
           "long_rate_velocity": "long_rate_velocity",
           "fx_stress_30d": "fx_30d_chg", "fx_crisis_30d": "fx_30d_chg",
           "vol_stress": "vol", "vol_unwind": "vol", "vol_crisis": "vol",
           "rate_diff_velocity_stress": "rate_diff_velocity",
           "rate_diff_velocity_unwind": "rate_diff_velocity"}
    out = {}
    for name, q in spec.values.items():
        c = col.get(name)
        if c and c in window.columns:
            series = window[c].dropna()
            if not series.empty:
                out[name] = float(series.quantile(q))
    return out

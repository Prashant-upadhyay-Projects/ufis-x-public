"""
Japan-specific macro data aggregation.

This is the most institutionally-meaningful part of UFIS-X — the macro thesis
hinges on Japan-specific signals:
  - USD/JPY trajectory & velocity
  - US-Japan rate differential
  - JGB 10yr yield level & spikes
  - VIX (global risk proxy)
  - Japanese equity universe (correlation breakdown signal)

We compose live FRED + yfinance feeds into one clean Japan macro frame.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from src.ingestion.fred_client import fetch_fred_series
from src.ingestion.market_data import fetch_market_data
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)

# JGB real-time de-staling -----------------------------------------------------
# The OECD JGB 10y series (IRLTLT01JPM156N) is monthly and lags ~2 months. We
# roll its latest print forward to today using a Tokyo-listed JGB ETF as a price
# proxy (bond price up -> yield down), scaled by an empirically-calibrated
# modified duration. We fall back to the raw monthly series (with a staleness
# flag) whenever the proxy is unavailable or stops behaving like a bond (offline
# synthetic data), detected via the price/yield correlation over the overlap.
JGB_PROXY_ETF = "2561.T"
JGB_PROXY_FALLBACK_DURATION = 12.0
JGB_PROXY_MIN_ABS_CORR = 0.2


def _destale_jgb(jgb_monthly: pd.Series, start: str, end: str,
                 walk_forward: bool = False) -> tuple[pd.Series, dict]:
    """Roll the lagged monthly OECD JGB yield forward via a JGB ETF proxy.

    Returns (daily yield series over business days, info dict). On any problem the
    series is the monthly print forward-filled (method='monthly_ffill').

    ROLLS FROM EVERY ANCHOR, NOT JUST THE LAST
    ------------------------------------------
    This originally de-staled only the tail — the stretch after the final monthly
    print — leaving all earlier history on the raw forward-filled monthly series
    and therefore structurally about a month behind. Every Japan backtest ever
    run read month-stale JGB yields.

    The same bug was found and fixed in `markets/frame.py` during the UK port,
    where it was measurable: the frame read gilts at 2.33% through the September
    2022 crisis while they traded near 4.5%. This is that fix, ported back.

    No lookahead: each monthly anchor is rolled forward using only its own print
    and ETF prices up to the day being estimated.

    `walk_forward=True` additionally fits the duration using only prints STRICTLY
    BEFORE each anchor. The default full-sample fit is right for a live nowcast
    (the sample ends today) and is lookahead applied to history.
    """
    raw = jgb_monthly.dropna().copy()
    raw.index = pd.to_datetime(raw.index)
    raw = raw.sort_index()
    # Collapse to one print per month BEFORE anchoring to month-end.
    #
    # This function is named for a monthly series and the real OECD long-rate
    # print is monthly, but nothing upstream guarantees that cadence. Snapping
    # each date to month-end directly maps every day of a DAILY series onto the
    # same anchor, producing a duplicated index that makes the reindex below
    # raise "cannot reindex on an axis with duplicate labels" — which took out
    # every monitoring check whenever the series arrived daily, as the synthetic
    # fallback does when no FRED key is present.
    #
    # Resampling is a no-op for a genuinely monthly series (a print dated the
    # 1st still anchors to that month's end, exactly as the offset did) and
    # correct for a daily one. No lookahead: the value taken is the last
    # observation within the month the anchor itself closes.
    raw = raw.resample("ME").last().dropna()
    bdays = pd.date_range(start=start, end=end, freq="B")
    base_daily = raw.reindex(bdays, method="ffill")
    info: dict = {
        "method": "monthly_ffill",
        "anchor_date": raw.index[-1].date(),
        "anchor_yield": float(raw.iloc[-1]),
        "nowcast": float(raw.iloc[-1]),
    }
    try:
        etf = fetch_market_data([JGB_PROXY_ETF], start=start, end=end)[JGB_PROXY_ETF]["Close"].dropna()
        etf.index = pd.to_datetime(etf.index)
        # sort=True is the current pandas default for this concat and is
        # stated explicitly to silence its deprecation warning without
        # changing behaviour. It is also load-bearing rather than cosmetic:
        # `_duration_asof` slices this frame by date, which requires a
        # monotonic index.
        overlap = pd.concat(
            [raw.diff().rename("dy"), etf.resample("ME").last().pct_change().rename("ret")],
            axis=1,
            sort=True,
        ).dropna()
        corr = float(overlap["dy"].corr(overlap["ret"])) if len(overlap) >= 6 else 0.0
        if len(overlap) < 6 or corr > -JGB_PROXY_MIN_ABS_CORR:
            raise ValueError(f"proxy unreliable (corr={corr:.2f}, n={len(overlap)})")
        slope = float(np.polyfit(overlap["dy"], overlap["ret"], 1)[0])  # ret ~= -D*dy
        D = float(np.clip(-1.0 / slope if slope < 0 else JGB_PROXY_FALLBACK_DURATION, 6.0, 18.0))

        def _duration_asof(anchor) -> float | None:
            """Duration from prints strictly before `anchor`; None if too few."""
            past = overlap.loc[overlap.index < anchor]
            if len(past) < 6:
                return None
            c = float(past["dy"].corr(past["ret"]))
            if not np.isfinite(c) or c > -JGB_PROXY_MIN_ABS_CORR:
                return None
            sl = float(np.polyfit(past["dy"], past["ret"], 1)[0])
            return float(np.clip(-1.0 / sl if sl < 0 else JGB_PROXY_FALLBACK_DURATION, 6.0, 18.0))

        destaled = base_daily.copy()
        anchors = list(raw.index)
        skipped = 0
        for i, a in enumerate(anchors):
            nxt = anchors[i + 1] if i + 1 < len(anchors) else None
            seg = bdays[(bdays > a) & ((bdays <= nxt) if nxt is not None else True)]
            if not len(seg):
                continue
            etf_anchor = float(etf.asof(a))
            if not np.isfinite(etf_anchor) or etf_anchor == 0:
                continue
            d_a = _duration_asof(a) if walk_forward else D
            if d_a is None:
                skipped += 1
                continue          # leave this stretch on the monthly series
            etf_seg = etf.reindex(seg, method="ffill")
            # dP/P = -D*dy  ->  dy(pp) = -(dP/P)*100/D
            destaled.loc[seg] = float(raw.loc[a]) - (etf_seg / etf_anchor - 1.0) * 100.0 / d_a
        destaled = destaled.ffill().fillna(base_daily)

        info.update(
            method="proxy_nowcast", etf=JGB_PROXY_ETF, duration=round(D, 1),
            corr=round(corr, 2), etf_asof=etf.index[-1].date(),
            nowcast=float(destaled.iloc[-1]),
            anchors_rolled=len(anchors), walk_forward=walk_forward,
            anchors_left_monthly=skipped,
        )
        return destaled, info
    except Exception as e:  # noqa: BLE001 — any failure degrades to the monthly series
        info["fallback_reason"] = str(e)
        return base_daily, info


def fetch_japan_macro(
    start: str | None = None,
    end: str | None = None,
    walk_forward: bool = False,
) -> pd.DataFrame:
    """
    Build the Japan macro frame.

    Returns columns:
        usdjpy        — FX spot
        us_10yr       — US 10yr yield (%)
        jp_10yr       — Japan 10yr yield (%)
        rate_diff_bps — (us_10yr - jp_10yr) * 100
        vix           — equity vol
        jpy_30d_chg   — 30d pct change in USDJPY (negative = JPY appreciation)
        rate_diff_velocity — 30d change in rate_diff
        jpy_vol_30d   — 30d realised vol of USDJPY
        jgb_velocity  — 30d change in jp_10yr
        japan_equity_avg — average of selected Japan tickers (level)

    Index: daily business dates.
    """
    if end is None:
        end = datetime.today().strftime("%Y-%m-%d")
    if start is None:
        start = (datetime.today() - timedelta(days=730)).strftime("%Y-%m-%d")

    logger.info("Building Japan macro frame: %s → %s", start, end)

    # FRED series
    us_10yr = fetch_fred_series("DGS10", start, end)
    jp_10yr = fetch_fred_series("IRLTLT01JPM156N", start, end)
    vix = fetch_fred_series("VIXCLS", start, end)

    # Real-time JGB: roll the lagged monthly OECD print forward via an ETF proxy.
    jp_10yr_daily, jgb_info = _destale_jgb(jp_10yr, start, end, walk_forward=walk_forward)

    # yfinance series
    jpy_data = fetch_market_data(["JPY=X"], start=start, end=end)
    usdjpy = jpy_data["JPY=X"]["Close"]

    jp_eq = fetch_market_data(["7203.T", "6758.T", "9984.T"], start=start, end=end)
    jp_eq_avg = pd.concat(
        [df["Close"].rename(t) for t, df in jp_eq.items()], axis=1
    ).mean(axis=1)

    # Build wide frame, forward-fill across the merge gaps
    # sort=True is the current default; stated explicitly to silence the
    # deprecation warning without changing the frame's row order.
    df = pd.concat(
        [
            usdjpy.rename("usdjpy"),
            us_10yr.rename("us_10yr"),
            jp_10yr_daily.rename("jp_10yr"),
            vix.rename("vix"),
            jp_eq_avg.rename("japan_equity_avg"),
        ],
        axis=1,
        sort=True,
    )
    df.index = pd.to_datetime(df.index)
    df = df.sort_index().ffill().bfill()

    # Derived features
    df["rate_diff_bps"] = (df["us_10yr"] - df["jp_10yr"]) * 100
    df["jpy_30d_chg"] = df["usdjpy"].pct_change(30)
    df["rate_diff_velocity"] = df["rate_diff_bps"].diff(30)
    df["jpy_vol_30d"] = df["usdjpy"].pct_change().rolling(30).std() * np.sqrt(252)
    # JGB velocity from the (de-staled) daily yield over ~1 trading month. Because
    # jp_10yr is now rolled forward in real time via the ETF proxy, this reflects
    # CURRENT momentum, not a stale month-over-month step from the OECD print.
    df["jgb_velocity"] = df["jp_10yr"].diff(21).fillna(0.0)
    df["jpy_realized_vol_5d"] = df["usdjpy"].pct_change().rolling(5).std() * np.sqrt(252)

    # Drop rows where any derived feature is still NaN
    df = df.dropna(subset=["rate_diff_bps", "jpy_30d_chg", "jpy_vol_30d"])

    if jgb_info.get("method") == "proxy_nowcast":
        logger.info(
            "JGB de-staled: OECD %.3f%% (as-of %s) -> nowcast %.3f%% (as-of %s) "
            "via %s [D=%.1f, corr=%.2f]",
            jgb_info["anchor_yield"], jgb_info["anchor_date"], jgb_info["nowcast"],
            jgb_info["etf_asof"], jgb_info["etf"], jgb_info["duration"], jgb_info["corr"],
        )
    else:
        _age = (pd.Timestamp(end) - pd.Timestamp(jgb_info["anchor_date"])).days
        logger.warning(
            "STALE JGB: last real print %s (%d days old); proxy de-stale unavailable (%s).",
            jgb_info["anchor_date"], _age, jgb_info.get("fallback_reason", "n/a"),
        )

    logger.info(
        "Japan macro frame built: %d rows, %d columns (%s → %s)",
        len(df), df.shape[1], df.index.min().date(), df.index.max().date(),
    )
    return df

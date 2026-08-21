"""
Outcome write-back — the edge that turns a log into a memory.

An episode records what the world looked like and what the system decided. Only
when the consequence is written back does the record become something the system
can learn from. Until then it is a diary, not experience.

Outcomes are only computed once enough time has passed to know them, and they
are computed from real prices. An episode whose forward window has not closed is
left with `outcome = None` rather than filled with a guess.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from src.memory.store import RegimeMemory
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)

DEFAULT_HORIZON_DAYS = 60

# Maps a briefing instrument to (ticker, sign) where sign converts the quoted
# instrument into the direction actually taken. "long JPY" is short USD/JPY, so
# the JPY=X series (yen per dollar) carries a -1.
INSTRUMENT_TICKERS: dict[str, tuple[str, int]] = {
    "JPY (short USDJPY)": ("JPY=X", -1),
    "EEM (EM equities)": ("EEM", 1),
    "TLT (US Treasuries)": ("TLT", 1),
    "gold (GC=F)": ("GC=F", 1),
    "cash / short duration": ("SHY", 1),
    "global risk assets": ("SPY", 1),
    "8306.T (Japanese banks)": ("8306.T", 1),
    "7203.T / 6758.T (exporters)": ("7203.T", 1),
    "JGB 10y+ duration": ("2561.T", 1),
}


def _resolve(signals: list[dict]) -> list[tuple[str, float]]:
    """(ticker, weight) for the positions we can actually price."""
    out = []
    for s in signals:
        hit = INSTRUMENT_TICKERS.get(s.get("instrument", ""))
        if not hit:
            continue
        ticker, sign = hit
        side = 1.0 if s.get("direction") == "LONG" else -1.0
        out.append((ticker, side * sign))
    return out


def realised_outcome(signals: list[dict], asof: str,
                     horizon_days: int = DEFAULT_HORIZON_DAYS) -> dict | None:
    """Forward return of the posture over the horizon, from real prices.

    Returns None when the window has not closed or nothing is priceable — an
    unknown outcome must stay unknown.
    """
    positions = _resolve(signals)
    if not positions:
        return None
    try:
        start = pd.Timestamp(asof[:10])
    except (TypeError, ValueError):
        return None
    end = start + timedelta(days=int(horizon_days * 1.5))
    if end > pd.Timestamp.today():
        return None    # the future has not happened yet

    try:
        from src.ingestion.market_data import fetch_market_data
        data = fetch_market_data(sorted({t for t, _ in positions}),
                                 start=start.strftime("%Y-%m-%d"),
                                 end=end.strftime("%Y-%m-%d"))
    except Exception as e:  # noqa: BLE001
        logger.warning("outcome: price fetch failed (%s)", type(e).__name__)
        return None

    legs, contributions = [], {}
    for ticker, weight in positions:
        df = data.get(ticker)
        if df is None or "Close" not in df or len(df["Close"].dropna()) < 5:
            continue
        px = df["Close"].dropna()
        window = px.iloc[: min(horizon_days, len(px))]
        if len(window) < 5:
            continue
        r = float(window.iloc[-1] / window.iloc[0] - 1.0) * weight
        legs.append(r)
        contributions[ticker] = round(r, 4)

    if not legs:
        return None
    total = float(np.mean(legs))
    return {
        "forward_return": round(total, 4),
        "horizon_days": horizon_days,
        "n_legs": len(legs),
        "contributions": contributions,
        "computed_at": datetime.now().isoformat(timespec="seconds"),
        "source": "realised_prices",
        "note": (f"posture returned {total:+.2%} over the following "
                 f"~{horizon_days} trading days across {len(legs)} priceable legs"),
    }


def backfill(memory: RegimeMemory | None = None,
             horizon_days: int = DEFAULT_HORIZON_DAYS, persist: bool = True) -> dict:
    """Fill outcomes for every episode whose forward window has now closed."""
    memory = memory or RegimeMemory()
    filled, skipped = [], 0
    for ep in memory.episodes.values():
        if ep.outcome or not ep.signals:
            skipped += 1
            continue
        res = realised_outcome(ep.signals, ep.asof, horizon_days)
        if res:
            ep.outcome = res
            filled.append(ep.episode_id)
        else:
            skipped += 1
    if persist and filled:
        memory.persist()
    logger.info("outcome backfill: %d filled, %d skipped", len(filled), skipped)
    return {"n_filled": len(filled), "n_skipped": skipped, "filled": filled}

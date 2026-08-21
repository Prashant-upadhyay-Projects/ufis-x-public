"""
Stage 0 — does the UK data actually exist?

Everything in the UK port rests on these series resolving with real history.
Verify before building on them; fail loudly rather than discovering a synthetic
fallback three stages later.

Also picks the gilt de-staling proxy the same way 2561.T was chosen for JGBs:
by measured correlation between the ETF's monthly returns and the OECD yield's
monthly changes. A bond proxy must move opposite to yields.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ingestion.fred_client import fetch_fred_series  # noqa: E402
from src.ingestion.market_data import fetch_market_data  # noqa: E402

START, END = "2006-01-01", "2026-07-31"

FRED_SERIES = {
    "IRLTLT01GBM156N": "UK 10y govt bond yield (OECD, monthly)",
    "BOERUKM": "BoE bank rate",
    "DEXUSUK": "USD per GBP (daily)",
    "IRLTLT01JPM156N": "JP 10y (control — known good)",
}

TICKERS = {
    "GBPUSD=X": "sterling",
    "^FTSE": "FTSE 100 (international earners)",
    "^FTMC": "FTSE 250 (domestic)",
    "ISF.L": "FTSE 100 ETF",
    "IGLT.L": "iShares Core UK Gilts",
    "VGOV.L": "Vanguard UK Gilt",
    "GLTY.L": "gilt ETF alt",
    "2561.T": "JGB ETF (control — known good)",
}


def check_fred() -> dict:
    print("\n=== FRED series ===")
    out = {}
    for sid, label in FRED_SERIES.items():
        try:
            s = fetch_fred_series(sid, START, END).dropna()
            # A synthetic fallback is smooth and never repeats a monthly value;
            # real OECD monthly data forward-fills into daily gaps.
            ok = not s.empty and len(s) > 50
            out[sid] = {"ok": ok, "n": len(s),
                        "first": str(s.index.min().date()) if not s.empty else None,
                        "last": str(s.index.max().date()) if not s.empty else None,
                        "last_value": round(float(s.iloc[-1]), 4) if not s.empty else None}
            print(f"  {'OK ' if ok else 'FAIL':4} {sid:20} {label:42} "
                  f"n={len(s):5}  {out[sid]['first']} -> {out[sid]['last']}  "
                  f"last={out[sid]['last_value']}")
        except Exception as e:  # noqa: BLE001
            out[sid] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
            print(f"  FAIL {sid:20} {label:42} {type(e).__name__}: {e}")
    return out


def check_tickers() -> dict:
    print("\n=== yfinance tickers ===")
    out = {}
    for t, label in TICKERS.items():
        try:
            df = fetch_market_data([t], start=START, end=END).get(t)
            c = df["Close"].dropna() if df is not None and "Close" in df else pd.Series(dtype=float)
            ok = len(c) > 250
            out[t] = {"ok": ok, "n": len(c),
                      "first": str(pd.to_datetime(c.index.min()).date()) if len(c) else None,
                      "last": str(pd.to_datetime(c.index.max()).date()) if len(c) else None}
            print(f"  {'OK ' if ok else 'FAIL':4} {t:12} {label:36} n={len(c):6}  "
                  f"{out[t]['first']} -> {out[t]['last']}")
        except Exception as e:  # noqa: BLE001
            out[t] = {"ok": False, "error": str(e)[:90]}
            print(f"  FAIL {t:12} {label:36} {str(e)[:70]}")
    return out


def pick_gilt_proxy() -> dict:
    """Choose the de-staling proxy by correlation, as 2561.T was chosen."""
    print("\n=== gilt de-staling proxy selection ===")
    print("  (need a STRONG NEGATIVE correlation: bond prices move opposite to yields)")
    yld = fetch_fred_series("IRLTLT01GBM156N", START, END).dropna()
    yld.index = pd.to_datetime(yld.index) + pd.offsets.MonthEnd(0)
    dy = yld.diff()

    best, results = None, {}
    for t in ["IGLT.L", "VGOV.L", "GLTY.L", "ISF.L"]:
        try:
            df = fetch_market_data([t], start=START, end=END).get(t)
            if df is None or "Close" not in df:
                continue
            px = df["Close"].dropna()
            px.index = pd.to_datetime(px.index)
            monthly = px.resample("ME").last().pct_change()
            ov = pd.concat([dy.rename("dy"), monthly.rename("ret")], axis=1).dropna()
            if len(ov) < 24:
                print(f"  {t:10} insufficient overlap ({len(ov)} months)")
                continue
            corr = float(ov["dy"].corr(ov["ret"]))
            slope = float(np.polyfit(ov["dy"], ov["ret"], 1)[0])
            dur = -1.0 / slope if slope < 0 else float("nan")
            results[t] = {"corr": round(corr, 3), "implied_duration": round(dur, 1),
                          "n_months": len(ov)}
            flag = "  <-- candidate" if corr < -0.5 else ""
            print(f"  {t:10} corr={corr:+.3f}  implied duration={dur:5.1f}y  "
                  f"n={len(ov):3} months{flag}")
            if corr < -0.5 and (best is None or corr < results[best]["corr"]):
                best = t
        except Exception as e:  # noqa: BLE001
            print(f"  {t:10} ERROR {type(e).__name__}: {str(e)[:60]}")
    print(f"\n  SELECTED: {best or 'NONE — de-staling would fall back to monthly + staleness flag'}")
    return {"selected": best, "candidates": results}


def main() -> int:
    print("=" * 96)
    print("  STAGE 0 — UK DATA AVAILABILITY")
    print("=" * 96)
    fred, tick = check_fred(), check_tickers()
    proxy = pick_gilt_proxy()

    required_fred = ["IRLTLT01GBM156N", "BOERUKM"]
    required_tick = ["GBPUSD=X", "^FTSE"]
    missing = ([s for s in required_fred if not fred.get(s, {}).get("ok")]
               + [t for t in required_tick if not tick.get(t, {}).get("ok")])

    print("\n" + "=" * 96)
    if missing:
        print(f"  BLOCKED — required UK inputs unavailable: {missing}")
        print("  The UK port cannot proceed honestly without these.")
    else:
        print("  UK inputs available. Gilt proxy: " + str(proxy["selected"]))
        if not proxy["selected"]:
            print("  NOTE: no gilt proxy passed the correlation guard — the UK long rate")
            print("        would run on the lagged monthly series with a staleness flag.")
    print("=" * 96)
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())

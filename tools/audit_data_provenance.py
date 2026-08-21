"""
Is the data this market runs on actually real?

Every number UFIS reports rests on the ingestion layer, and that layer was built
when Japan was the only market. Its synthetic fallbacks carry presets for
Japan's series and none for the UK's, so a failed UK fetch does not produce an
error — it produces a plausible-looking series two orders of magnitude out:

    IRLTLT01GBM156N (gilts)  -> random walk around 1.0   (real: ~4.8)
    IUDSOIA (SONIA)          -> random walk around 1.0   (real: ~3.7)
    ^FTMC (FTSE 250)         -> base 100                 (real: ~24,000)
    GBPUSD=X                 -> base 100                 (real: ~1.34)

None of those would raise. All of them would silently invalidate every regime,
threshold and backtest downstream.

This audits, per market profile: does every series a profile needs resolve to
REAL data, of the right order of magnitude, with enough history and acceptable
staleness?

    python tools/audit_data_provenance.py            # every market
    python tools/audit_data_provenance.py --market uk
    python tools/audit_data_provenance.py --strict   # non-zero exit on any FAIL
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ingestion.fred_client import fetch_fred_series          # noqa: E402
from src.ingestion.market_data import fetch_market_data          # noqa: E402
from src.ingestion.provenance import check_range                 # noqa: E402
from src.markets import get_profile, list_profiles               # noqa: E402

# A monthly OECD series is ~2 months stale by design; daily series should not be.
MAX_STALE_DAYS = {"monthly": 95, "daily": 10}
MIN_ROWS = {"monthly": 24, "daily": 250}


def infer_cadence(index: pd.DatetimeIndex) -> str:
    """Read the cadence off the data instead of assuming it.

    A hardcoded map is precisely the Japan-shaped assumption this tool exists to
    catch: Japan's policy rate is an OECD MONTHLY series while the UK's (SONIA)
    is daily, and asserting "policy rates are daily" flags the wrong thing.
    """
    if len(index) < 3:
        return "monthly"
    gap = float(pd.Series(index).diff().dt.days.median())
    return "daily" if gap <= 7 else "monthly"


def _series_for(profile) -> list[tuple[str, str, str, str]]:
    """(kind, name, role, cadence) for everything this profile depends on."""
    out = [
        ("fred", profile.long_rate.fred_series, "long rate", "monthly"),
        ("fred", profile.policy_rate_series, "policy rate", "daily"),
        ("fred", profile.vol_series, "volatility", "daily"),
        ("fred", "DGS10", "US 10y (rate differential)", "daily"),
        ("market", profile.fx_ticker, "FX", "daily"),
    ]
    if profile.long_rate.proxy_ticker:
        out.append(("market", profile.long_rate.proxy_ticker, "de-staling proxy", "daily"))
    for role, ticker in profile.equity.items():
        out.append(("market", ticker, f"equity ({role})", "daily"))
    for ticker in profile.hedge_factor:
        out.append(("market", ticker, "hedge factor leg", "daily"))
    for ticker in profile.default_book:
        out.append(("market", ticker, "book holding", "daily"))
    for p in profile.pillars:
        for ticker, _ in p.trades:
            out.append(("market", ticker, f"pillar {p.id} trade", "daily"))
    # De-duplicate on (kind, name), keeping the first role seen.
    seen, uniq = set(), []
    for kind, name, role, cadence in out:
        if (kind, name) in seen:
            continue
        seen.add((kind, name))
        uniq.append((kind, name, role, cadence))
    return uniq


def audit(profile, start: str, end: str) -> tuple[list[dict], int]:
    rows, failures = [], 0
    for kind, name, role, cadence in _series_for(profile):  # cadence is a hint only
        rec = {"kind": kind, "name": name, "role": role, "status": "?", "detail": "",
               "declared_cadence": cadence}
        try:
            if kind == "fred":
                s = fetch_fred_series(name, start, end).dropna()
            else:
                d = fetch_market_data([name], start=start, end=end).get(name)
                s = (d["Close"].dropna() if d is not None and "Close" in d else pd.Series(dtype=float))
            if s.empty:
                rec.update(status="FAIL", detail="no data returned")
                failures += 1
                rows.append(rec)
                continue

            s.index = pd.to_datetime(s.index)
            last, last_dt = float(s.iloc[-1]), s.index.max()
            stale = (pd.Timestamp(end) - last_dt).days
            cadence = infer_cadence(s.index)
            rec.update(rows=len(s), last=round(last, 4), last_date=str(last_dt.date()),
                       stale_days=stale, cadence=cadence)

            ok_range, why = check_range(name, last)
            problems = []
            if not ok_range:
                problems.append(why)
            if len(s) < MIN_ROWS[cadence]:
                problems.append(f"only {len(s)} rows (< {MIN_ROWS[cadence]} expected for {cadence})")
            if stale > MAX_STALE_DAYS[cadence]:
                problems.append(f"{stale}d stale (> {MAX_STALE_DAYS[cadence]}d for {cadence})")

            if problems:
                rec.update(status="FAIL", detail="; ".join(problems))
                failures += 1
            else:
                rec.update(status="OK", detail=why)
        except Exception as e:  # noqa: BLE001
            rec.update(status="ERROR", detail=f"{type(e).__name__}: {e}")
            failures += 1
        rows.append(rec)
    return rows, failures


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="audit-data-provenance")
    ap.add_argument("--market", default=None, help="one market, or all if omitted")
    ap.add_argument("--start", default="2015-01-01")
    ap.add_argument("--end", default=pd.Timestamp.today().strftime("%Y-%m-%d"))
    ap.add_argument("--strict", action="store_true",
                    help="exit non-zero if any series fails")
    args = ap.parse_args(argv)

    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8")
            except Exception:
                pass

    markets = [args.market] if args.market else list_profiles()
    total_fail = 0
    for m in markets:
        profile = get_profile(m)
        rows, failures = audit(profile, args.start, args.end)
        total_fail += failures
        print("\n" + "=" * 100)
        print(f"  DATA PROVENANCE — {profile.name}   ({args.start} -> {args.end})")
        print("=" * 100)
        print(f"  {'status':8}{'series':18}{'role':26}{'rows':>7}{'last':>12}{'stale':>7}  note")
        print("  " + "-" * 96)
        for r in rows:
            print(f"  {r['status']:8}{r['name']:18}{r['role']:26}"
                  f"{r.get('rows', 0):>7}{r.get('last', float('nan')):>12.3f}"
                  f"{r.get('stale_days', -1):>6}d  {r['detail'][:34]}")
        print(f"\n  {len(rows) - failures}/{len(rows)} series OK"
              + (f"   ** {failures} FAILED **" if failures else ""))

    print("\n" + "=" * 100)
    if total_fail:
        print(f"  {total_fail} series failed. A silently-wrong input invalidates everything")
        print("  downstream of it — investigate before trusting any number from that market.")
    else:
        print("  All series real, in range, and current. Numbers downstream rest on")
        print("  measurements rather than fabrications.")
    print("=" * 100)
    return 1 if (args.strict and total_fail) else 0


if __name__ == "__main__":
    raise SystemExit(main())

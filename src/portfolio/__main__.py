"""
Portfolio CLI — sized positions and a hedge for a real book.

    python -m src.portfolio --capital 10000000
    python -m src.portfolio --book my_book.csv --capital 10000000
    python -m src.portfolio --book my_book.csv --mode snapshot

Runs the briefing, sizes its directional signals, and — if a book is supplied —
estimates that book's carry exposure and proposes the neutralising trade.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from src import investment_engine
from src.portfolio.book import Book
from src.portfolio.overlay import propose_overlay
from src.portfolio.sizing import DEFAULT_TARGET_VOL, size_positions
from src.utils.logging_setup import bootstrap_logging, get_logger

logger = get_logger("ufis.portfolio")

# Briefing instrument labels -> tradeable tickers. Themes without a clean single
# ticker (robotics, eldercare) are deliberately absent rather than proxied badly.
SIGNAL_TICKERS: dict[str, str] = {
    "JPY (short USDJPY)": "JPY=X",
    "EEM (EM equities)": "EEM",
    "TLT (US Treasuries)": "TLT",
    "gold (GC=F)": "GC=F",
    "cash / short duration": "SHY",
    "global risk assets": "SPY",
    "8306.T (Japanese banks)": "8306.T",
    "7203.T / 6758.T (exporters)": "7203.T",
}


def briefing_signals(briefing, profile=None) -> list[dict]:
    """Directional, priceable signals from the active pillars."""
    # The label -> ticker map lives on the profile; the module-level dict is
    # Japan's and is kept as the default so existing callers are unchanged.
    tickers = dict(profile.signal_tickers) if profile is not None else SIGNAL_TICKERS
    out = []
    for pillar in briefing.pillars:
        if not pillar.active:
            continue
        for s in pillar.signals:
            ticker = tickers.get(s.instrument)
            if not ticker or s.direction not in ("LONG", "SHORT"):
                continue
            # Long USD/JPY the instrument means SHORT the JPY=X series.
            direction = s.direction
            if s.instrument.startswith("JPY (short USDJPY)"):
                direction = "SHORT" if s.direction == "LONG" else "LONG"
            out.append({"ticker": ticker, "direction": direction,
                        "conviction": pillar.conviction, "note": s.note})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ufis-portfolio")
    ap.add_argument("--capital", type=float, default=10_000_000.0)
    ap.add_argument("--book", help="CSV with columns ticker,notional[,label]")
    ap.add_argument("--target-vol", type=float, default=DEFAULT_TARGET_VOL)
    ap.add_argument("--mode", default="live", choices=["live", "snapshot"])
    ap.add_argument("--json", action="store_true", help="emit JSON only")
    ap.add_argument("--market", default="japan", help="MarketProfile to size for")
    args = ap.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass
    bootstrap_logging()

    from src.markets import get_profile
    profile = get_profile(args.market)
    briefing = investment_engine.run_briefing(mode=args.mode, market=profile.id)
    signals = briefing_signals(briefing, profile)
    # `briefing.regime` is the market's DISPLAY name; the sizing scalars are
    # keyed canonically, so an un-translated UK regime would silently take the
    # fallback scalar instead of its own.
    canonical = profile.to_canonical(briefing.regime)
    sized = size_positions(signals, capital=args.capital, regime=canonical,
                           target_vol=args.target_vol)

    payload = {"asof": datetime.now().isoformat(timespec="seconds"),
               "market": profile.id,
               "regime": briefing.regime, "sized_book": sized.to_dict()}

    overlay = None
    if args.book:
        book = Book.from_csv(args.book)
        overlay = propose_overlay(book, canonical, profile=profile)
        payload["book"] = book.summary()
        payload["overlay"] = overlay.to_dict()

    if args.json:
        print(json.dumps(payload, indent=2, default=str))
        return 0

    _print(briefing, sized, overlay, args)
    out = Path("artifacts") / f"portfolio_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(f"\nWritten to: {out}")
    return 0


def _print(briefing, sized, overlay, args) -> None:
    print("\n" + "=" * 78)
    print(f"  UFIS — SIZED POSITIONS   regime {briefing.regime}   "
          f"capital £{args.capital:,.0f}")
    print("=" * 78)
    print(f"  target vol {sized.target_vol:.0%}  |  regime scalar {sized.regime_scalar:.2f}"
          f"  |  concentration scalar {sized.concentration_scalar:.2f}")
    for n in sized.notes:
        print(f"  · {n}")

    if not sized.positions:
        print("\n  FLAT — no sizeable directional signals.")
    else:
        print(f"\n  {'instrument':<12}{'side':<7}{'weight':>9}{'notional':>16}{'vol':>8}")
        for p in sized.positions:
            print(f"  {p.ticker:<12}{p.direction:<7}{p.weight:>8.1%}"
                  f"{p.notional:>16,.0f}{p.asset_vol:>8.1%}")
        vol_txt = (f"   expected vol {sized.expected_vol:.1%}"
                   if sized.expected_vol == sized.expected_vol else "")
        print(f"\n  gross {sized.gross_weight:.1%}   net {sized.net_weight:+.1%}{vol_txt}")

    if overlay is not None:
        print("\n" + "-" * 78)
        print(f"  PORTFOLIO OVERLAY — hedging your book (£{overlay.book_gross:,.0f} gross)")
        print("-" * 78)
        for n in overlay.notes:
            print(f"  · {n}")
        if overlay.trades:
            print(f"\n  {'hedge':<12}{'side':<7}{'notional':>16}   rationale")
            for t in overlay.trades:
                print(f"  {t.ticker:<12}{t.direction:<7}{t.notional:>16,.0f}   {t.rationale}")
        else:
            print("\n  No hedge proposed.")
    print("=" * 78)
    print("  Risk-based sizing. No return forecast is implied: the regime signal is\n"
          "  defensive (validated), not return-generating (not reproduced).")


if __name__ == "__main__":
    raise SystemExit(main())

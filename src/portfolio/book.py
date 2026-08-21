"""
The book — what the user actually holds.

The overlay is only meaningful against a real portfolio: "short EEM" is advice,
"short £2.4m of EEM to neutralise 60% of your carry beta" is a trade. This
module is the input side of that.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from src.utils.logging_setup import get_logger

logger = get_logger(__name__)


@dataclass
class Position:
    ticker: str
    notional: float            # signed; negative = short
    label: str = ""

    @property
    def is_short(self) -> bool:
        return self.notional < 0


@dataclass
class Book:
    positions: list[Position] = field(default_factory=list)
    cash: float = 0.0
    base_currency: str = "GBP"

    # ------------------------------------------------------------------
    @classmethod
    def from_dict(cls, holdings: dict[str, float], cash: float = 0.0) -> "Book":
        """`{"SPY": 5_000_000, "EEM": 2_000_000}` -> Book."""
        return cls([Position(t, float(n)) for t, n in holdings.items()], cash=cash)

    @classmethod
    def from_csv(cls, path: str | Path) -> "Book":
        """CSV with columns: ticker, notional[, label]."""
        rows = list(csv.DictReader(Path(path).read_text(encoding="utf-8").splitlines()))
        missing = [c for c in ("ticker", "notional") if rows and c not in rows[0]]
        if missing:
            raise ValueError(f"book CSV missing columns: {missing}")
        return cls([Position(r["ticker"].strip(), float(r["notional"]),
                             r.get("label", "").strip()) for r in rows])

    # ------------------------------------------------------------------
    @property
    def gross_notional(self) -> float:
        return sum(abs(p.notional) for p in self.positions)

    @property
    def net_notional(self) -> float:
        return sum(p.notional for p in self.positions)

    @property
    def tickers(self) -> list[str]:
        return [p.ticker for p in self.positions]

    def weights(self) -> dict[str, float]:
        """Signed weights as a fraction of gross. Empty book -> empty dict."""
        gross = self.gross_notional
        if gross <= 0:
            return {}
        return {p.ticker: p.notional / gross for p in self.positions}

    # ------------------------------------------------------------------
    def prices(self, lookback_days: int = 400) -> pd.DataFrame:
        """Close prices for every holding. Missing tickers are dropped loudly."""
        from src.ingestion.market_data import fetch_market_data
        end = pd.Timestamp.today()
        start = end - pd.Timedelta(days=lookback_days)
        data = fetch_market_data(self.tickers, start=start.strftime("%Y-%m-%d"),
                                 end=end.strftime("%Y-%m-%d"))
        cols = {t: df["Close"] for t, df in data.items()
                if df is not None and "Close" in df.columns and not df["Close"].dropna().empty}
        dropped = [t for t in self.tickers if t not in cols]
        if dropped:
            logger.warning("book: no price data for %s — excluded from risk maths", dropped)
        return pd.DataFrame(cols).dropna(how="all")

    def returns(self, lookback_days: int = 400) -> pd.Series:
        """Notional-weighted daily return series for the book."""
        px = self.prices(lookback_days)
        if px.empty:
            return pd.Series(dtype=float)
        rets = px.pct_change().dropna(how="all")
        w = pd.Series({p.ticker: p.notional for p in self.positions})
        w = w.reindex(rets.columns).fillna(0.0)
        gross = w.abs().sum()
        if gross <= 0:
            return pd.Series(dtype=float)
        return (rets * (w / gross)).sum(axis=1)

    def realised_vol(self, lookback_days: int = 400, window: int = 60) -> float:
        """Annualised realised volatility of the book."""
        r = self.returns(lookback_days).tail(window)
        if len(r) < 20:
            return float("nan")
        return float(r.std() * np.sqrt(252))

    def summary(self) -> dict:
        return {"n_positions": len(self.positions),
                "gross_notional": round(self.gross_notional, 2),
                "net_notional": round(self.net_notional, 2),
                "cash": round(self.cash, 2),
                "tickers": self.tickers}

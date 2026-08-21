"""
Market profiles — the single binding point between the generic engine and a
specific market.

UFIS's engine was always generic: the classifier waterfall, the stress
indicators, fusion, Tempo, sizing and memory all consume a `MacroState` and
never mention a country. Only the *bindings* were Japanese — instrument
tickers, threshold values, pillar theses, the hedge factor and the crisis canon.

This package makes those bindings explicit and swappable, so a second market
costs a profile rather than a fork.

    from src.markets import get_profile
    uk = get_profile("uk")

Two profiles ship: `japan` (the original, preserved) and `uk` (a boutique hedge
fund's home market, with Japan retained as a contagion channel rather than the
subject).
"""
from src.markets.profile import (
    JAPAN,
    UK,
    LongRateSource,
    MarketProfile,
    ThresholdSpec,
    get_profile,
    list_profiles,
)

__all__ = ["MarketProfile", "LongRateSource", "ThresholdSpec",
           "JAPAN", "UK", "get_profile", "list_profiles"]

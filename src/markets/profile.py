"""
The MarketProfile definition and the two shipped profiles.

A profile answers, for one market: what do we measure, what counts as stress,
what would we trade, and which past crises are the reference points?

RELATIVE VS ABSOLUTE THRESHOLDS
-------------------------------
Japan uses absolute thresholds (JGB >= 2.5% is a crisis level). That was
defensible when written and has since decayed: the scheduled monitor found those
thresholds firing on ~100% of recent days, because Japanese yields moved from a
~1.5% to a ~2.6% average while the numbers stayed put. A threshold that always
fires carries no information.

The UK profile therefore uses ROLLING PERCENTILE thresholds — "long-rate
velocity above its own 95th percentile over the trailing two years" rather than
a fixed level. These age with the market instead of against it. Japan is left on
absolute thresholds deliberately: it preserves every validated result, and the
pair gives a clean A/B on whether the relative design is actually the fix.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class LongRateSource:
    """A long government-bond yield and how to de-stale it.

    OECD monthly series lag by ~2 months. `proxy_ticker` is a bond ETF whose
    daily price rolls the monthly anchor forward (price up => yield down), under
    the correlation guard in `ingestion.destale`.
    """
    fred_series: str
    proxy_ticker: str | None = None
    proxy_corr: float | None = None       # measured at selection time
    proxy_duration: float | None = None   # implied modified duration (years)


@dataclass(frozen=True)
class ThresholdSpec:
    """How a trigger decides it has fired.

    mode="absolute"   compare against a fixed level (Japan, legacy)
    mode="percentile" compare against a rolling quantile of the feature's own
                      trailing distribution (UK) — ages with the market
    """
    mode: Literal["absolute", "percentile"]
    values: dict[str, float]
    lookback_days: int = 504              # percentile mode: trailing window


@dataclass(frozen=True)
class DriverLabels:
    """The words the classifier uses to explain itself, per market.

    The scoring logic is identical across markets; only the nouns change. Without
    this a UK briefing reports sterling stress as "JPY 30d move" — which reads as
    a bug to a front office and destroys trust in an otherwise correct call.
    """
    long_rate: str = "JGB 10yr"        # full name, e.g. "Gilt 10yr"
    long_rate_short: str = "JGB"       # bare name, e.g. "gilt"
    currency: str = "Yen"              # e.g. "Sterling"
    currency_code: str = "JPY"         # e.g. "GBP"
    crisis_pattern: str = "Truss"      # the named fiscal-credibility pattern
    unwind_term: str = "unwind"        # e.g. "dislocation"
    # Wording for FX-directional pillars: how the currency moving in the stress
    # direction / the benign direction is described, and the theme it drives.
    fx_stress_word: str = "strengthening"
    fx_relief_word: str = "weakening"
    fx_theme: str = "exporter tailwind"


@dataclass(frozen=True)
class Pillar:
    """A tradeable thesis, activated by regime.

    `activation` is keyed by this profile's own ladder names, but is resolved by
    LADDER POSITION (see `MarketProfile.conviction`), so the engine's canonical
    regime labels and the profile's display labels both work.
    """
    id: int
    name: str
    thesis: str
    activation: dict[str, float]
    trades: list[tuple[str, int]] = field(default_factory=list)  # (ticker, +1 long / -1 short)
    # Front-office expression of the thesis: (instrument, why). These carry the
    # detail the briefing prints; `trades` carries what the backtest can price.
    longs: list[tuple[str, str]] = field(default_factory=list)
    shorts: list[tuple[str, str]] = field(default_factory=list)
    watches: list[tuple[str, str]] = field(default_factory=list)
    narrative_sensitive: bool = False   # narrative friction boosts conviction
    stress_sensitive: bool = False      # macro stress boosts conviction
    fx_directional: bool = False        # signals flip with the currency's direction
    # For an FX-directional pillar, does the currency's STRESS direction turn the
    # trade ON or OFF? Japan's exporter thesis dies when the yen bids (False);
    # the UK's FTSE-100-over-250 thesis is precisely a weak-sterling trade, so it
    # comes alive in the same move (True). Getting this backwards produces a
    # pillar that goes dormant exactly when its thesis is playing out.
    fx_benefits_from_stress: bool = False


# The engine's internal severity levels. These are Japan's names for historical
# reasons — they are hardcoded in 34 modules, and renaming them would be a large,
# risky change that buys nothing. Instead they are treated as CANONICAL SEVERITY
# LEVELS 0..3, and each profile supplies its own display ladder of the same
# length. Translation happens at the boundaries (`severity`, `label`), so the
# classifier, ACL, sizing and memory code never need to know which market they
# are serving.
CANONICAL_LADDER: tuple[str, ...] = (
    "carry_on", "carry_stress", "carry_unwind", "fiscal_crisis",
)


@dataclass(frozen=True)
class MarketProfile:
    id: str
    name: str
    currency: str

    long_rate: LongRateSource
    fx_ticker: str
    fx_falls_when_home_weakens: bool      # sign convention, see note below
    # Sign that maps the unwind-direction FX feature onto the CREDIBILITY-BREAK
    # direction (the "Truss" test: currency selling off while long yields rise).
    #
    # These are two different directions for Japan and one direction for the UK,
    # and that is a real structural difference, not a bookkeeping detail. The yen
    # is a FUNDING currency: it APPRECIATES when the carry trade unwinds, and
    # DEPRECIATES in a fiscal-credibility break — opposite moves, so +1.
    # Sterling has no funding role; it falls in both cases, so the credibility
    # direction is the negation of the unwind direction, hence -1.
    #
    # Left implicit, this silently made the UK's Truss test fire on sterling
    # RALLYING into rising gilt yields, and stay silent through the actual
    # September 2022 break (sterling -11.3%, gilts +0.34pp/21d).
    fx_credibility_sign: int
    policy_rate_series: str
    equity: dict[str, str]                # role -> ticker
    vol_series: str

    regime_ladder: tuple[str, ...]        # least -> most severe
    thresholds: ThresholdSpec
    pillars: list[Pillar]
    hedge_factor: dict[str, float]        # ticker -> weight, the home-risk proxy
    # Pillar signal label -> priceable ticker, for the sizer. Labels with no
    # clean single instrument ("high-beta / levered", "long-duration credit")
    # are deliberately absent rather than proxied badly — an unmapped signal is
    # skipped, which is the honest outcome.
    signal_tickers: dict[str, str] = field(default_factory=dict)
    # Backtest bindings: a representative client book for this market, and the
    # buy-and-hold benchmark a local investor would actually be compared against.
    default_book: dict[str, float] = field(default_factory=dict)
    risk_asset: str = "SPY"
    drivers: DriverLabels = field(default_factory=DriverLabels)
    # Hedge fraction by severity level 0..3 — how much estimated exposure to
    # neutralise. Never 1.0: a point estimate of beta does not deserve full
    # confidence, and over-hedging a noisy beta swaps one risk for another.
    hedge_fraction: tuple[float, ...] = (0.00, 0.25, 0.60, 0.80)
    contagion_inputs: tuple[str, ...] = ()

    @property
    def crisis_canon(self) -> list:
        """This market's reference crises (`list[HistoricalCase]`).

        Imported lazily: `canon.py` pulls in `financial_ai.case_layer`, and
        resolving that at profile-definition time would make a cheap import of
        `markets` drag the whole case layer with it.
        """
        from src.markets.canon import canon_for
        return canon_for(self.id)

    @property
    def crisis_regime(self) -> str:
        return self.regime_ladder[-1]

    @property
    def calm_regime(self) -> str:
        return self.regime_ladder[0]

    # -- severity translation -------------------------------------------------
    def severity(self, regime: str) -> int:
        """Severity level 0..3 for a regime named in EITHER ladder.

        Accepting both is what lets profile-defined pillars key their activation
        on readable UK names while the engine still emits canonical labels.
        """
        if regime in self.regime_ladder:
            return self.regime_ladder.index(regime)
        if regime in CANONICAL_LADDER:
            return CANONICAL_LADDER.index(regime)
        return 0

    def label(self, severity: int) -> str:
        """This market's display name for a severity level."""
        return self.regime_ladder[max(0, min(int(severity), len(self.regime_ladder) - 1))]

    def to_display(self, regime: str) -> str:
        """Canonical (or already-display) regime -> this market's display name."""
        return self.label(self.severity(regime))

    def to_canonical(self, regime: str) -> str:
        """Display (or already-canonical) regime -> the engine's internal name."""
        return CANONICAL_LADDER[self.severity(regime)]

    def conviction(self, pillar: Pillar, regime: str) -> float:
        """A pillar's base conviction, resolved by ladder POSITION not by name.

        Looking activation up by string would silently return 0.0 for every UK
        pillar whenever the engine emitted a canonical label — a briefing in
        which nothing ever fires and nothing ever errors.
        """
        return float(pillar.activation.get(self.label(self.severity(regime)), 0.0))

    def hedge_fraction_for(self, regime: str) -> float:
        return float(self.hedge_fraction[self.severity(regime)])

    def escalate(self, regime: str, steps: int = 1, ceiling: str | None = None) -> str:
        """Move up the ladder, respecting a ceiling (crisis needs its own trigger)."""
        ladder = list(self.regime_ladder)
        if regime not in ladder:
            return regime
        idx = min(ladder.index(regime) + steps, len(ladder) - 1)
        if ceiling and ladder.index(ceiling) < idx:
            idx = ladder.index(ceiling)
        return ladder[idx]


# ---------------------------------------------------------------------------
# JAPAN — the original. Preserved exactly; every validated result depends on it.
# ---------------------------------------------------------------------------
JAPAN = MarketProfile(
    id="japan",
    name="Japan — yen carry trade",
    currency="JPY",
    long_rate=LongRateSource("IRLTLT01JPM156N", "2561.T", -0.91, 11.6),
    fx_ticker="JPY=X",
    # JPY=X is yen per dollar: it FALLS when the yen strengthens. A strengthening
    # yen is the carry-unwind stress direction, so "home weakens" = rises here.
    fx_falls_when_home_weakens=False,
    # The yen funds the carry trade: unwind = appreciation, credibility break =
    # depreciation. Opposite directions, so the credibility feature is the
    # unwind feature unchanged.
    fx_credibility_sign=+1,
    policy_rate_series="IRSTCI01JPM156N",
    equity={"index": "^N225", "core": "7203.T", "banks": "8306.T"},
    vol_series="VIXCLS",
    regime_ladder=("carry_on", "carry_stress", "carry_unwind", "fiscal_crisis"),
    thresholds=ThresholdSpec("absolute", {
        "long_rate_crisis": 2.5, "long_rate_spike": 1.5,
        "fx_stress_30d": -0.04, "fx_crisis_30d": -0.08,
        "vol_stress": 25.0, "vol_unwind": 35.0, "vol_crisis": 50.0,
        "rate_diff_velocity_stress": -30.0, "rate_diff_velocity_unwind": -75.0,
    }),
    # Names, theses, activations and signal text are carried over EXACTLY from
    # the original `investment_engine.PILLARS`, so the Japan briefing is
    # unchanged. `trades` is the priceable subset the backtest uses.
    pillars=[
        Pillar(1, "Carry-trade unwind",
               "Global capital borrowed in cheap yen reverses as the BoJ tightens.",
               {"carry_on": 0.0, "carry_stress": 0.4, "carry_unwind": 0.9, "fiscal_crisis": 1.0},
               [("EEM", -1), ("JPY=X", -1)],
               longs=[("JPY (short USDJPY)", "yen repatriation bid")],
               shorts=[("EEM (EM equities)", "carry-funded; unwinds first"),
                       ("high-beta / levered", "leverage hit hardest")],
               watches=[("TLT (US Treasuries)", "haven flows")],
               narrative_sensitive=True),
        Pillar(2, "JGB yield spike & bond repricing",
               "JGB yields breaking higher drain global duration; GPIF repatriates.",
               {"carry_on": 0.0, "carry_stress": 0.2, "carry_unwind": 0.3, "fiscal_crisis": 1.0},
               [("TLT", -1)],
               longs=[("8306.T (Japanese banks)", "rate beneficiaries")],
               shorts=[("JGB 10y+ duration", "yields rising")],
               watches=[("GPIF flows", "repatriation signal")]),
        Pillar(3, "Yen depreciation asymmetry",
               "Weak yen = exporter tailwind; a strong-yen unwind reverses it.",
               {"carry_on": 0.5, "carry_stress": 0.4, "carry_unwind": 0.3, "fiscal_crisis": 0.2},
               [("7203.T", +1)],
               longs=[("7203.T / 6758.T (exporters)", "Toyota, Sony — FX tailwind")],
               shorts=[("domestic importers / consumer", "import cost squeeze")],
               watches=[("USDJPY", "140-160 range")],
               fx_directional=True),
        Pillar(4, "Demographic / structural",
               "A contracting workforce creates durable automation + eldercare demand.",
               {"carry_on": 0.5, "carry_stress": 0.5, "carry_unwind": 0.55, "fiscal_crisis": 0.6},
               [],
               longs=[("robotics / automation", "structural demand"),
                      ("healthcare / eldercare REITs", "aging population")],
               shorts=[("domestic retail / discretionary", "shrinking consumer base")],
               watches=[("wage / inflation prints", "structural shift")]),
        Pillar(5, "Global contagion & fiscal sustainability",
               "JGB stress + the yen are a test case for every deficit economy.",
               {"carry_on": 0.0, "carry_stress": 0.3, "carry_unwind": 0.6, "fiscal_crisis": 1.0},
               [("GC=F", +1), ("SPY", -1)],
               longs=[("gold (GC=F)", "safe haven"), ("cash / short duration", "dry powder")],
               shorts=[("global risk assets", "synchronized de-risking")],
               watches=[("US10Y-JGB10Y spread", "contagion transmission")],
               stress_sensitive=True),
    ],
    hedge_factor={"EEM": 0.5, "JPY=X": 0.5},
    signal_tickers={
        "JPY (short USDJPY)": "JPY=X",
        "EEM (EM equities)": "EEM",
        "TLT (US Treasuries)": "TLT",
        "gold (GC=F)": "GC=F",
        "cash / short duration": "SHY",
        "global risk assets": "SPY",
        "8306.T (Japanese banks)": "8306.T",
        "7203.T / 6758.T (exporters)": "7203.T",
    },
    # A representative front-office book: global equity core with EM and Japan.
    default_book={"SPY": 5_000_000, "EEM": 2_000_000,
                  "7203.T": 1_500_000, "TLT": 1_500_000},
    risk_asset="SPY",
    drivers=DriverLabels(),   # the defaults ARE Japan's wording
)


# ---------------------------------------------------------------------------
# UK — a boutique hedge fund's home market.
#
# The anchor event is the September 2022 LDI / mini-budget gilt crisis: gilt
# yields spiked, sterling hit ~1.035, leveraged LDI funds were forced to sell
# the very asset they were hedging with, and the BoE intervened. That is a
# textbook fiscal-credibility break — and the classifier's existing crisis test
# (currency falling WHILE long yields rise) is already named the "Truss pattern"
# after it. The test transfers to the UK without modification.
# ---------------------------------------------------------------------------
UK = MarketProfile(
    id="uk",
    name="United Kingdom — gilt & sterling stress",
    currency="GBP",
    long_rate=LongRateSource("IRLTLT01GBM156N", "IGLT.L", -0.611, 14.9),
    fx_ticker="GBPUSD=X",
    # GBPUSD is dollars per pound: it FALLS when sterling weakens — the opposite
    # convention to JPY=X, and the sign error most likely to silently invert the
    # stress logic if left implicit.
    fx_falls_when_home_weakens=True,
    # Sterling has no funding-currency role, so it falls in BOTH a funding
    # squeeze and a fiscal-credibility break. The credibility direction is
    # therefore the negation of the unwind direction.
    fx_credibility_sign=-1,
    # SONIA — daily and live. BOERUKM, which the config carried from the start,
    # has been dead since 2017-01 (frozen at 0.25%); building on it would have
    # fed the classifier a nine-year-old constant.
    policy_rate_series="IUDSOIA",
    equity={"index": "^FTSE", "international": "^FTSE", "domestic": "^FTMC",
            "gilts": "IGLT.L"},
    vol_series="VIXCLS",
    regime_ladder=("stable", "funding_stress", "gilt_stress", "fiscal_crisis"),
    # Percentile mode: each value is a quantile of the feature's own trailing
    # distribution, so the thresholds age with the market.
    thresholds=ThresholdSpec("percentile", {
        "long_rate_crisis": 0.98, "long_rate_spike": 0.90,
        "fx_stress_30d": 0.10, "fx_crisis_30d": 0.02,      # lower tail: sterling falling
        "vol_stress": 0.80, "vol_unwind": 0.95, "vol_crisis": 0.99,
        "rate_diff_velocity_stress": 0.20, "rate_diff_velocity_unwind": 0.05,
        "long_rate_velocity": 0.95,
    }, lookback_days=504),
    pillars=[
        Pillar(1, "Gilt dislocation",
               "Duration stress and LDI-style forced selling break the gilt market.",
               {"stable": 0.0, "funding_stress": 0.4, "gilt_stress": 0.9, "fiscal_crisis": 1.0},
               [("IGLT.L", -1), ("GC=F", +1)],
               longs=[("GC=F (gold)", "collateral of last resort")],
               shorts=[("IGLT.L (gilts)", "forced LDI selling begets selling"),
                       ("long-duration credit", "duration and spread hit together")],
               watches=[("DMO issuance calendar", "supply into a bid-less market"),
                        ("BoE gilt operations", "intervention is the regime marker")],
               narrative_sensitive=True),
        Pillar(2, "Sterling stress",
               "Fiscal credibility and rate differentials drive the pound.",
               {"stable": 0.2, "funding_stress": 0.5, "gilt_stress": 0.8, "fiscal_crisis": 1.0},
               [("GBPUSD=X", -1)],
               shorts=[("GBPUSD (short sterling)", "credibility discount")],
               watches=[("GBPUSD", "1.05-1.30 range"),
                        ("gilt-Bund spread", "the risk premium in one number")]),
        Pillar(3, "BoE-Fed divergence",
               "Diverging policy paths reprice the front end and the currency.",
               {"stable": 0.3, "funding_stress": 0.5, "gilt_stress": 0.6, "fiscal_crisis": 0.7},
               [("TLT", +1)],
               longs=[("TLT (US duration)", "the funding leg that still works")],
               shorts=[("short-sterling / SONIA strip", "BoE priced too dovish")],
               watches=[("SONIA vs Fed funds", "the divergence itself")]),
        Pillar(4, "Domestic vs international earners",
               "A weak pound flatters FTSE-100 overseas earnings and squeezes "
               "FTSE-250 domestics — the classic UK relative-value expression.",
               {"stable": 0.5, "funding_stress": 0.6, "gilt_stress": 0.7, "fiscal_crisis": 0.8},
               [("^FTSE", +1), ("^FTMC", -1)],
               longs=[("^FTSE (FTSE 100)", "overseas earnings, weak-GBP tailwind")],
               shorts=[("^FTMC (FTSE 250)", "domestic demand and financing squeeze")],
               watches=[("FTSE 100 / FTSE 250 ratio", "the spread is the position")],
               fx_directional=True, fx_benefits_from_stress=True),
        Pillar(5, "Global risk-off contagion",
               "Overseas funding shocks — the yen carry unwind among them — "
               "transmit into UK risk assets and sterling.",
               {"stable": 0.0, "funding_stress": 0.3, "gilt_stress": 0.6, "fiscal_crisis": 1.0},
               [("GC=F", +1), ("^FTMC", -1)],
               longs=[("GC=F (gold)", "safe haven"), ("cash / short duration", "dry powder")],
               shorts=[("^FTMC (FTSE 250)", "domestic risk sells off first")],
               watches=[("Japan carry regime", "the contagion channel into this book"),
                        ("VIX", "global risk appetite")],
               stress_sensitive=True),
    ],
    # The UK home-risk proxy: domestic equity + sterling. `propose_overlay`
    # regresses a book on this to find its UK beta.
    hedge_factor={"^FTMC": 0.5, "GBPUSD=X": 0.5},
    signal_tickers={
        "GC=F (gold)": "GC=F",
        "IGLT.L (gilts)": "IGLT.L",
        "GBPUSD (short sterling)": "GBPUSD=X",
        "TLT (US duration)": "TLT",
        "^FTSE (FTSE 100)": "^FTSE",
        "^FTMC (FTSE 250)": "^FTMC",
        "cash / short duration": "SHY",
    },
    # A UK boutique's book: home-biased equity across the large/mid split, gilts,
    # and a slice of global equity. Same £10m gross as Japan's, so the two
    # backtests are comparable.
    default_book={"^FTSE": 4_000_000, "^FTMC": 2_500_000,
                  "IGLT.L": 2_000_000, "SPY": 1_500_000},
    # A UK fund is judged against UK equity, not the S&P.
    risk_asset="^FTSE",
    drivers=DriverLabels(
        long_rate="Gilt 10yr", long_rate_short="gilt",
        currency="Sterling", currency_code="GBP",
        crisis_pattern="Truss", unwind_term="dislocation",
        fx_stress_word="falling", fx_relief_word="firming",
        fx_theme="overseas-earner tailwind",
    ),
    contagion_inputs=("japan",),
)


_REGISTRY = {p.id: p for p in (JAPAN, UK)}


def get_profile(market: str | None = None) -> MarketProfile:
    """Look up a profile by id; default comes from config, falling back to UK."""
    if market is None:
        try:
            from src.utils.config import get_config
            market = str(get_config().get("market", {}).get("default", "uk"))
        except Exception:  # noqa: BLE001
            market = "uk"
    key = str(market).lower()
    if key not in _REGISTRY:
        raise KeyError(f"unknown market {market!r}; available: {sorted(_REGISTRY)}")
    return _REGISTRY[key]


def list_profiles() -> list[str]:
    return sorted(_REGISTRY)

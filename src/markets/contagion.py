"""
Cross-market contagion — Japan as a channel INTO the UK book.

The UK profile names Japan in `contagion_inputs`. The mechanism is deliberately
the same shape as `fusion.narrative_nudge`: read a pressure scalar from a source
market, and if it is high enough, escalate the target regime by ONE step. It can
never manufacture a crisis — `fiscal_crisis` requires the target's own fiscal
trigger, exactly as narrative pressure cannot.

    Japan regime  ->  pressure 0..1  ->  (>= threshold)  ->  UK regime + 1 step

WHY THIS SHIPS OFF BY DEFAULT
-----------------------------
Everything else in the UK port is either carried over from a validated Japan
result or measured directly (the September 2022 test). This coupling is neither.
That a yen carry unwind transmits into UK risk assets is *plausible* — it is the
thesis of UK pillar 5 — but plausible is the standard this project does not
accept. So it is gated behind `market.contagion_enabled` (default **false**) and
must earn its way on through `tools/contagion_ab.py`.

If the A/B does not show it improving UK crisis detection, it stays off and the
negative result is recorded. That is a real outcome, not a failure.

THE ONE-STEP CAP IS GLOBAL
--------------------------
Narrative pressure and contagion pressure are independent signals that each
escalate one step. Applied naively they compound, and a calm market reaches
`carry_unwind` on two soft, unvalidated signals and no numerical trigger. So the
cap is enforced against the NUMERICAL regime: whatever combination fires, the
fused regime is at most one step above what the numbers alone said.

When narrative has already used that step, contagion is recorded as
`redundant` rather than silently dropped — the A/B needs to distinguish "the
coupling changed the answer" from "the coupling agreed with something already
firing".
"""
from __future__ import annotations

from dataclasses import dataclass, field

from src.markets.profile import CANONICAL_LADDER, MarketProfile, get_profile
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)

# Pressure a source market's regime exerts on a linked book. Not linear: a
# carry unwind is far more than twice as transmissible as early carry stress,
# because transmission runs through forced deleveraging, which is a threshold
# effect rather than a gradual one.
CONTAGION_PRESSURE: dict[str, float] = {
    "carry_on": 0.0,
    "carry_stress": 0.35,
    "carry_unwind": 0.75,
    "fiscal_crisis": 1.0,
}

# Matches `fusion.narrative_nudge`'s threshold. Deliberately the same number:
# two mechanisms of the same shape should not carry two arbitrary constants.
CONTAGION_THRESHOLD = 0.60

# Contagion can escalate up to here, never beyond. The most severe state needs
# the target market's own trigger.
NUDGE_CEILING = "carry_unwind"


@dataclass
class ContagionRead:
    """What the source market was saying, and what it did to the target."""
    enabled: bool
    source_market: str | None = None
    source_regime: str | None = None
    pressure: float = 0.0
    applied: bool = False
    redundant: bool = False        # would have fired, but the one-step cap was used
    regime_before: str | None = None
    regime_after: str | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "enabled": self.enabled,
            "source_market": self.source_market,
            "source_regime": self.source_regime,
            "pressure": round(self.pressure, 4),
            "applied": self.applied,
            "redundant": self.redundant,
            "regime_before": self.regime_before,
            "regime_after": self.regime_after,
            "notes": self.notes,
        }


# ---------------------------------------------------------------------------
def is_enabled(profile: MarketProfile | None = None) -> bool:
    """Both the config flag AND a declared contagion input must be present.

    Two independent switches on purpose: the flag is an operator decision, the
    profile field is a modelling decision. Turning the flag on must not silently
    couple a market that never declared a source.
    """
    if profile is not None and not profile.contagion_inputs:
        return False
    try:
        from src.utils.config import get_config
        return bool(get_config().get("market", {}).get("contagion_enabled", False))
    except Exception:  # noqa: BLE001
        return False


def pressure_for(regime: str, profile: MarketProfile | None = None) -> float:
    """Map a source regime to a 0..1 pressure scalar.

    Accepts either ladder: a source profile's display name is translated to the
    canonical name first, so `gilt_stress` and `carry_unwind` score identically.
    """
    canonical = profile.to_canonical(regime) if profile is not None else regime
    return float(CONTAGION_PRESSURE.get(canonical, 0.0))


def source_regime(market: str = "japan", mode: str = "live") -> tuple[str, float]:
    """Read the source market's current regime and its pressure.

    Returns canonical regime + pressure. Failure is non-fatal and returns zero
    pressure: a contagion channel that cannot be read must not be able to move
    the target regime, in either direction.
    """
    try:
        from src import numerical_brain
        state = numerical_brain.build_macro_state(mode, market=market)
        regime = str(state.regime)
        return regime, pressure_for(regime, get_profile(market))
    except Exception as e:  # noqa: BLE001
        logger.warning("contagion: could not read %s regime (%s) — treating as no pressure",
                       market, type(e).__name__)
        return "unknown", 0.0


# ---------------------------------------------------------------------------
def contagion_nudge(
    macro_dict: dict,
    profile: MarketProfile,
    *,
    numerical_regime: str,
    mode: str = "live",
    threshold: float = CONTAGION_THRESHOLD,
    source_override: tuple[str, float] | None = None,
) -> tuple[dict, ContagionRead]:
    """Escalate the target regime one step under high source-market pressure.

    `numerical_regime` is what the target's own numbers said, BEFORE any nudge.
    The one-step cap is measured against it, so narrative and contagion together
    can still only move the regime one step.

    `source_override` lets a backtest supply a precomputed (regime, pressure)
    pair instead of paying for a live read per row.
    """
    out = dict(macro_dict)
    if not is_enabled(profile):
        return out, ContagionRead(enabled=False,
                                  notes=["contagion disabled (market.contagion_enabled=false)"])

    src_market = profile.contagion_inputs[0]
    if source_override is not None:
        src_regime, pressure = source_override
    else:
        src_regime, pressure = source_regime(src_market, mode)

    read = ContagionRead(enabled=True, source_market=src_market,
                         source_regime=src_regime, pressure=pressure,
                         regime_before=macro_dict.get("macro_regime"))
    current = str(macro_dict.get("macro_regime", CANONICAL_LADDER[0]))
    read.regime_after = current

    if pressure < threshold:
        read.notes.append(
            f"No contagion nudge ({src_market} {src_regime}, pressure "
            f"{pressure:.2f} < {threshold:.2f})")
        return out, read

    ladder = list(CANONICAL_LADDER)
    numerical_idx = ladder.index(numerical_regime) if numerical_regime in ladder else 0
    current_idx = ladder.index(current) if current in ladder else 0
    ceiling_idx = ladder.index(NUDGE_CEILING)

    # The global one-step cap, measured from the numbers, not from wherever a
    # previous nudge already moved us.
    if current_idx >= numerical_idx + 1:
        read.redundant = True
        read.notes.append(
            f"Contagion pressure {pressure:.2f} from {src_market} ({src_regime}) met the "
            f"threshold, but the one-step cap was already used by the narrative nudge "
            f"— regime unchanged at {current}")
        return out, read

    target_idx = min(numerical_idx + 1, ceiling_idx)
    if target_idx <= current_idx:
        read.notes.append(
            f"Contagion pressure {pressure:.2f} from {src_market} ({src_regime}) met the "
            f"threshold, but {current} is already at or above the contagion ceiling "
            f"({NUDGE_CEILING})")
        return out, read

    nudged = ladder[target_idx]
    out["macro_regime"] = nudged
    out["contagion_nudged_from"] = current
    read.applied = True
    read.regime_after = nudged
    read.notes.append(
        f"Contagion nudge: {current} -> {nudged} ({src_market} in {src_regime}, "
        f"pressure {pressure:.2f} >= {threshold:.2f}); capped one step above the "
        f"numerical regime ({numerical_regime})")
    logger.info("contagion: %s -> %s from %s %s (pressure %.2f)",
                current, nudged, src_market, src_regime, pressure)
    return out, read


# ---------------------------------------------------------------------------
def pressure_series(source_regimes, profile: MarketProfile | None = None):
    """Map a source-market regime series to a pressure series, for backtests.

    Reindexing is the caller's job — aligning a daily Japan path onto a UK
    calendar involves a forward-fill decision that belongs where the trading
    calendar is known, not here.
    """
    import pandas as pd
    s = pd.Series(source_regimes)
    return s.map(lambda r: pressure_for(str(r), profile)).astype(float)

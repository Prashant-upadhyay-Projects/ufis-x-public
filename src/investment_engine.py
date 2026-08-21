"""
Investment Engine — the product surface (P5).
=============================================

Turns the fused Two-Brain state into the thing a cross-asset analyst actually
reads: five opportunity pillars, each gated by the fused regime + narrative
friction, emitting LONG / SHORT / WATCH signals with conviction + rationale,
plus alerts — all produced under Tempo governance.

    Tempo.run(portfolio_review)  ->  FusionResult (regime, friction, macro_state)
        ->  evaluate 5 pillars  ->  signals + alerts  ->  InvestmentBriefing

The pillars are NOT defined here. They come from the active `MarketProfile`
(`src/markets/profile.py`), which is the single binding point for everything
market-specific. Japan's are carried over verbatim, so its briefing is
unchanged; the UK's describe a gilt/sterling book instead.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime

from src import tempo
from src.fusion import FusionResult
from src.markets import get_profile
from src.markets.profile import Pillar as _ProfilePillar
from src.tempo import DecisionRequest
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)

ACTIVE_THRESHOLD = 0.45
DEFAULT_MARKET = "japan"


# ---------------------------------------------------------------------------
# Pillars come from the active MarketProfile — see src/markets/profile.py
# ---------------------------------------------------------------------------
Pillar = _ProfilePillar


def pillars_for(market: str = DEFAULT_MARKET) -> list[Pillar]:
    """The active market's pillars."""
    return get_profile(market).pillars


# Module-level Japan pillars, kept because `system_backtest.py` and others
# import `PILLARS` directly. New code should call `pillars_for(market)`.
PILLARS: list[Pillar] = pillars_for(DEFAULT_MARKET)


# ---------------------------------------------------------------------------
# Output shapes
# ---------------------------------------------------------------------------
@dataclass
class Signal:
    direction: str   # LONG | SHORT | WATCH
    instrument: str
    note: str = ""


@dataclass
class PillarBriefing:
    id: int
    name: str
    conviction: float
    active: bool
    signals: list[Signal]
    rationale: str


@dataclass
class InvestmentBriefing:
    asof: str
    regime: str
    friction: float
    macro_stress: float
    pillars: list[PillarBriefing]
    alerts: list[str]
    tempo_plan: dict
    memory: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "asof": self.asof,
            "regime": self.regime,
            "friction": self.friction,
            "macro_stress": self.macro_stress,
            "alerts": self.alerts,
            "memory": self.memory,
            "pillars": [
                {
                    "id": p.id, "name": p.name, "conviction": p.conviction,
                    "active": p.active, "rationale": p.rationale,
                    "signals": [{"direction": s.direction, "instrument": s.instrument,
                                 "note": s.note} for s in p.signals],
                }
                for p in self.pillars
            ],
            "tempo_plan": self.tempo_plan,
        }


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------
def evaluate_pillar(p: Pillar, fr: FusionResult, profile=None) -> PillarBriefing:
    profile = profile or get_profile(DEFAULT_MARKET)
    # Resolved by ladder POSITION, not by string. A plain dict lookup returns
    # 0.0 whenever the engine's canonical label and the profile's display label
    # differ — every UK pillar permanently dormant, with nothing raised.
    conv = profile.conviction(p, fr.fused_regime)
    notes: list[str] = []

    if p.narrative_sensitive and fr.information_friction_index:
        boost = round(0.15 * fr.information_friction_index, 3)
        conv = min(1.0, conv + boost)
        notes.append(f"+{boost} narrative friction")
    if p.stress_sensitive and fr.macro_stress_index:
        boost = round(0.20 * fr.macro_stress_index, 3)
        conv = min(1.0, conv + boost)
        notes.append(f"+{boost} macro stress")

    signals: list[Signal] = []

    # Some pillars flip with the home currency's direction. `fx_30d_chg` is the
    # UNWIND-direction feature: negative is the market's stress direction (yen
    # appreciating for Japan, sterling falling for the UK).
    if p.fx_directional:
        L = profile.drivers
        cur = L.currency.lower()
        fx = (fr.macro_state.jpy_30d_change if fr.macro_state else 0.0) or 0.0
        in_stress = fx <= -0.02
        in_relief = fx >= 0.02
        word = L.fx_stress_word if in_stress else L.fx_relief_word
        # Which move switches this thesis ON depends on the pillar, not the market.
        thesis_on = in_stress if p.fx_benefits_from_stress else in_relief
        thesis_off = in_relief if p.fx_benefits_from_stress else in_stress

        if thesis_off:
            notes.append(f"{cur} {word} {fx:+.1%} — {L.fx_theme} reversing")
            conv = min(conv, 0.40)
            for inst, _ in p.longs:
                signals.append(Signal("WATCH", inst, "tailwind reversing — reduce"))
            for inst, n in p.shorts:
                signals.append(Signal("WATCH", inst, n))
        elif thesis_on:
            notes.append(f"{cur} {word} {fx:+.1%} — {L.fx_theme}")
            for inst, n in p.longs:
                signals.append(Signal("LONG", inst, n))
            for inst, n in p.shorts:
                signals.append(Signal("SHORT", inst, n))
        else:
            notes.append(f"{cur} range-bound — monitoring")
            for inst, n in p.longs + p.shorts:
                signals.append(Signal("WATCH", inst, n))
        for inst, n in p.watches:
            signals.append(Signal("WATCH", inst, n))
        active = any(s.direction in ("LONG", "SHORT") for s in signals)
        return PillarBriefing(p.id, p.name, round(conv, 3), active, signals,
                              "; ".join(notes) or p.thesis)

    active = conv >= ACTIVE_THRESHOLD
    if active:
        for inst, n in p.longs:
            signals.append(Signal("LONG", inst, n))
        for inst, n in p.shorts:
            signals.append(Signal("SHORT", inst, n))
    else:
        for inst, n in p.longs + p.shorts:
            signals.append(Signal("WATCH", inst, f"{n} (dormant)"))
    for inst, n in p.watches:
        signals.append(Signal("WATCH", inst, n))

    return PillarBriefing(p.id, p.name, round(conv, 3), active, signals,
                          "; ".join(notes) or p.thesis)


def build_alerts(fr: FusionResult, pillars: list[PillarBriefing],
                 profile=None) -> list[str]:
    profile = profile or get_profile(DEFAULT_MARKET)
    alerts: list[str] = []
    # Regimes are reported in the market's own vocabulary; for Japan the display
    # ladder IS the canonical one, so these strings are unchanged.
    numerical = profile.to_display(fr.numerical_regime)
    fused = profile.to_display(fr.fused_regime)
    severity = profile.severity(fr.fused_regime)
    if fr.numerical_regime != fr.fused_regime:
        alerts.append(
            f"Regime nudged by narrative: {numerical} → {fused} "
            f"(numbers alone said {numerical})"
        )
    if severity >= 3:
        alerts.append(f"[CRITICAL] {fused} regime — maximum defensive posture")
    elif severity == 2:
        alerts.append(f"[HIGH] {fused} active — de-risk, favour havens")
    if fr.adjustments.macro_surprise_alert:
        alerts.append(f"Macro-surprise alert (macro_stress {fr.macro_stress_index:.2f})")
    if fr.institutional_alignment_index < 0.30:
        alerts.append(
            f"Narrative divergence high (alignment {fr.institutional_alignment_index:.2f}) "
            f"— institutions vs retail disagree"
        )
    for pb in pillars:
        if pb.active and pb.conviction >= 0.80:
            alerts.append(f"High-conviction pillar: {pb.name} ({pb.conviction:.2f})")
    return alerts


def run_briefing(
    stakes_gbp: float = 5_000_000.0,
    time_budget_ms: float = 10_000.0,
    mode: str = "snapshot",
    use_memory: bool = True,
    market: str = DEFAULT_MARKET,
) -> InvestmentBriefing:
    """Full product run: Tempo-governed fusion -> 5-pillar signals + alerts,
    with recalled historical analogues and the concentration-risk read."""
    profile = get_profile(market)
    td = tempo.run(DecisionRequest("portfolio_review", stakes_gbp, time_budget_ms,
                                   mode=mode, market=profile.id))
    fr = td.fusion
    pillars = [evaluate_pillar(p, fr, profile) for p in profile.pillars]
    plan = td.plan.to_dict()
    alerts = build_alerts(fr, pillars, profile)

    # --- memory layer: what happened last time the world looked like this? ---
    memory_ctx: dict = {}
    if use_memory:
        from src.memory.integration import concentration_alert, recall_context, record_episode
        from src.memory.coordinates import from_briefing as _coords

        analogue_lines, hits = recall_context(fr, fr.fused_regime, market=profile.id)
        alerts.extend(analogue_lines)
        memory_ctx = {"analogues": hits}
    macro_live = mode == "live" and bool(os.environ.get("FRED_API_KEY"))
    plan["mode"] = mode
    plan["data_source"] = (
        f"{mode} — macro: "
        f"{'live FRED+yfinance' if macro_live else 'synthetic (no FRED key)' if mode == 'live' else 'Aug-2024 snapshot'}"
        f", narrative: {'live RSS' if mode == 'live' else 'sample corpus'}"
        f", macro_surprise: {'on' if 'macro_surprise' in td.plan.ran else 'off (no live releases)'}"
    )
    plan["market"] = profile.id
    briefing = InvestmentBriefing(
        asof=datetime.now().isoformat(timespec="seconds"),
        regime=profile.to_display(fr.fused_regime),
        friction=round(fr.information_friction_index, 3),
        macro_stress=round(fr.macro_stress_index, 3),
        pillars=pillars,
        alerts=alerts,
        tempo_plan=plan,
    )

    if use_memory:
        coords = _coords(briefing, fr)
        # The validated geometric warning: agreement is not diversification.
        briefing.alerts.extend(concentration_alert(coords))
        ep = record_episode(briefing, fr, coords=coords, market=profile.id)
        memory_ctx.update({k: coords[k] for k in
                           ("correlational_confidence", "causal_confidence",
                            "conviction", "concentration_risk", "effective_bets",
                            "concentration_basis")})
        memory_ctx["episode_id"] = getattr(ep, "episode_id", None)
        briefing.memory = memory_ctx
    return briefing


# ---------------------------------------------------------------------------
def _print(b: InvestmentBriefing) -> None:
    market = str(b.tempo_plan.get("market", DEFAULT_MARKET)).upper()
    print("\n" + "=" * 78)
    print(f"  UFIS — {market} INVESTMENT BRIEFING   ({b.asof})")
    print("=" * 78)
    print(f"  Regime: {b.regime}   |   narrative friction: {b.friction}   |   "
          f"macro stress: {b.macro_stress}")
    print(f"  Tempo: {b.tempo_plan['tier']} tier, ran {b.tempo_plan['ran']}")
    if b.tempo_plan.get("data_source"):
        print(f"  Data: {b.tempo_plan['data_source']}")
    if b.alerts:
        print("\n  ALERTS")
        for a in b.alerts:
            print(f"    • {a}")
    for p in b.pillars:
        flag = "ACTIVE " if p.active else "dormant"
        print(f"\n  [{flag}] Pillar {p.id}: {p.name}   (conviction {p.conviction:.2f})")
        print(f"           {p.rationale}")
        for s in p.signals:
            print(f"           {s.direction:<6} {s.instrument:<28} — {s.note}")
    print("=" * 78)


if __name__ == "__main__":
    _print(run_briefing())

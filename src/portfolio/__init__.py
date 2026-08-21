"""
Position sizing and portfolio overlay — turning a direction into a quantity.

Until this layer existed UFIS emitted a *posture* ("de-risk, favour havens") but
never a *position*. That gap is what stood between a validated risk lens and
something a fund could actually use.

ONE DESIGN CONSTRAINT GOVERNS EVERYTHING HERE
---------------------------------------------
Sizing is RISK-BASED, never return-based. Kelly and its relatives size from an
expected-edge estimate; the AlphaSphere replication specifically failed to
establish an edge (dSharpe +0.595 -> +0.061 out of sample). Sizing off an edge
we could not reproduce would smuggle back in the exact claim the evidence
rejected.

What the evidence *does* support, and therefore what drives size here:
  * the regime signal is defensively valuable (Nikkei 2008: -35% -> -0.7%)
    -> regime scales GROSS EXPOSURE
  * projection stability detects hidden concentration (H4, replicated at
    rho -0.39 then -0.47)
    -> effective bets applies a haircut to gross exposure
  * volatility is estimable without any edge claim
    -> volatility targeting sets the base size

Conviction tilts positions *relative to one another*. It never raises gross.
"""
from src.portfolio.book import Book, Position
from src.portfolio.overlay import HedgeProposal, propose_overlay
from src.portfolio.sizing import SizedBook, size_positions

__all__ = ["Book", "Position", "SizedBook", "size_positions",
           "HedgeProposal", "propose_overlay"]

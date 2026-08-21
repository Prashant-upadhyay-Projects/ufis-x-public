"""
UFIS memory layer — regime episodes, geometric coordinates, and recall.

Turns a stateless briefing into a system that can say "we have been here before,
and here is what happened last time". The unit of memory is a *regime episode*:
a world snapshot, the posture taken, and — once it is knowable — the realised
outcome.

Geometry enters this layer as a RISK coordinate, not an alpha signal. That is
not a design preference; it is what the pre-registered AlphaSphere experiment
and its 2010-2018 replication actually established (see
`Aphasphere/reports/REPLICATION.md`): projection stability reliably detects
hidden concentration (H4: rho -0.39 then -0.47, both significant), while the
return claim failed to reproduce. No alpha claim attaches to anything here.
"""
from src.memory.episode import MemoryEpisode
from src.memory.store import RegimeMemory

__all__ = ["MemoryEpisode", "RegimeMemory"]

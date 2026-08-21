"""
The single source of truth for what UFIS is made of and what state it is in.

Every architecture visual renders from this file. Before it existed, the four
HTML diagrams were hand-authored and drifted out of date the moment the system
changed — the memory layer was live for a day while every diagram still showed
it as an unbuilt dashed box. Change the system, change this file, regenerate.

    status "built"  solid, coloured by layer
    status "open"   dashed amber — a genuine unbuilt gateway, not decoration
    status "gated"  dashed grey — BUILT and measured, then deliberately switched
                    off because the evidence did not support it

The third status exists because the second was being made to do two jobs. Japan
contagion is built, tested and reproducible; it is off because an A/B said it
does not pay. Drawing that identically to a feature nobody has written yet loses
the most useful thing about it — that the question was asked and answered.
"""
from __future__ import annotations

from dataclasses import dataclass, field

BUILT, OPEN, GATED = "built", "open", "gated"

# Mermaid shape per component kind.
SHAPES = {
    "source":  ('[("', '")]'),      # data store / feed
    "process": ('["', '"]'),        # transform
    "engine":  ('{{"', '"}}'),      # engine / model
    "decision": ('{"', '"}'),       # governor / branch
    "state":   ('(["', '"])'),      # state object
    "output":  ('[["', '"]]'),      # product output
    "gateway": ('[/"', '"/]'),      # open gateway (always dashed)
}


@dataclass
class Component:
    id: str
    label: str
    kind: str = "process"
    status: str = BUILT
    note: str = ""

    def node(self) -> str:
        kind = "gateway" if self.status in (OPEN, GATED) else self.kind
        open_s, close_s = SHAPES[kind]
        return f"{self.id}{open_s}{self.label}{close_s}"

    @property
    def css_override(self) -> str | None:
        return {OPEN: "open", GATED: "gated"}.get(self.status)


@dataclass
class Layer:
    n: str
    id: str
    title: str
    subtitle: str
    css: str                      # mermaid classDef name
    components: list[Component]
    internal_edges: list[tuple[str, str]] = field(default_factory=list)

    @property
    def heading(self) -> str:
        return f"{self.n} · {self.title}"


# ---------------------------------------------------------------------------
LAYERS: list[Layer] = [
    Layer("0", "markets", "market profiles", "the single binding point — engine stays generic", "fuse", [
        Component("PROFILE", "MarketProfile · instruments, thresholds, pillars, canon, hedge factor", "state"),
        Component("MJAPAN", "japan · absolute thresholds (preserved, STALE)", "process"),
        Component("MUK", "uk · rolling-percentile thresholds (calibrated)", "process"),
        Component("MFRAME", "generic macro frame + long-rate de-staling", "engine"),
        Component("SEVERITY", "severity 0–3 ↔ display ladder", "decision"),
        Component("CONTAGION", "cross-market contagion · Japan into UK", "process", GATED,
                  "built and A/B tested; OFF because it gained 5 crisis days for 7 false positives"),
    ], [("PROFILE", "MJAPAN"), ("PROFILE", "MUK"), ("MJAPAN", "MFRAME"),
        ("MUK", "MFRAME"), ("PROFILE", "SEVERITY"), ("CONTAGION", "MUK")]),

    Layer("1", "data", "live data sources", "real feeds; validation paths refuse synthetic data", "src", [
        Component("FRED", "FRED · rates, VIX, releases, SONIA", "source"),
        Component("YF", "yfinance · FX, equities, bond ETFs", "source"),
        Component("RSS", "free RSS · media, institutional, retail", "source"),
        Component("PROV", "provenance guard · refuses to fabricate", "decision"),
    ], [("FRED", "PROV"), ("YF", "PROV")]),

    Layer("2", "ingest", "ingestion and features", "de-staling and the walk-forward discipline", "num", [
        Component("SP", "structured pipe · macro frame, stress indicators", "process"),
        Component("DESTALE", "long-rate de-staling · OECD anchor + ETF nowcast", "engine"),
        Component("GUARD", "correlation guard · fall back if proxy misbehaves", "decision"),
        Component("WF", "walk-forward mode · trailing-only fits, no back-fill", "decision"),
        Component("UP", "unstructured pipe · corpus, camp split", "process"),
        Component("RTJGB", "real-time JGB futures feed", "process", OPEN,
                  "would remove the residual monthly-anchor lag"),
    ], [("DESTALE", "GUARD"), ("GUARD", "SP"), ("RTJGB", "DESTALE"), ("WF", "DESTALE")]),

    Layer("3a", "numbrain", "numerical brain", "corroboration-gated regime classifier", "num", [
        Component("CLS", "regime classifier · corroboration-gated waterfall", "decision"),
        Component("THR", "thresholds · absolute (japan) | rolling percentile (uk)", "engine"),
        Component("MS", "MacroState · regime, confidence, stress", "state"),
        Component("MM", "further markets · US, EU, EM", "process", OPEN,
                  "the engine is now market-agnostic; a third market is bindings, not rework"),
    ], [("CLS", "MS"), ("THR", "CLS"), ("MM", "CLS")]),

    Layer("3b", "narrbrain", "narrative brain", "six information-friction engines", "narr", [
        Component("E1", "1 drift", "engine"), Component("E2", "2 exec confidence", "engine"),
        Component("E3", "3 cohesion", "engine"), Component("E4", "4 contradiction", "engine"),
        Component("E5", "5 macro surprise", "engine"), Component("E6", "6 information decay", "engine"),
        Component("IFL", "IFLState · friction, alignment, macro-stress", "state"),
        Component("FB", "FinBERT / LLM deepen · costed but a no-op hook", "process", OPEN,
                  "Tempo decides to run it; execution is deferred"),
    ], [("E1", "IFL"), ("E2", "IFL"), ("E3", "IFL"), ("E4", "IFL"), ("E5", "IFL"), ("E6", "IFL"),
        ("FB", "IFL")]),

    Layer("4", "fusion", "fusion and governance", "the only point where the brains meet", "fuse", [
        Component("ACL", "adaptive context layer · nudge + tightening", "decision"),
        Component("ADJ", "ACLAdjustments · fused regime + rationale", "state"),
        Component("TEMPO", "Tempo governor · tier, lane gating, budget", "decision"),
        Component("LW", "learned weights / attention layer", "process", OPEN,
                  "fusion weights are hand-set defaults"),
    ], [("TEMPO", "ACL"), ("ACL", "ADJ"), ("LW", "ACL")]),

    Layer("5", "product", "product surface", "five per-market pillars to a sized, hedged book", "prod", [
        Component("IE", "investment engine · 5 pillars from the active profile", "output"),
        Component("TERM", "terminal call · signals, conviction, alerts", "output"),
        Component("SIZE", "position sizing · vol target x regime x concentration", "engine"),
        Component("OVERLAY", "portfolio overlay · home-risk beta to hedge trades", "engine"),
        Component("SIZED", "sized book · weights, notionals, hedge", "output"),
    ], [("IE", "TERM"), ("TERM", "SIZE"), ("SIZE", "SIZED"), ("OVERLAY", "SIZED")]),

    Layer("6", "learn", "learning and governance", "outcomes become evidence", "gov", [
        Component("BT", "returns backtest · regime to positions to PnL", "process"),
        Component("AB", "thesis A/B · decision flips", "process"),
        Component("AUD", "audit trail · SQLite rows, run manifests, logs", "source"),
        Component("RATCHET", "ratchet ledgers · memory + AlphaSphere x2", "source"),
        Component("CRED", "real credit backtest · pre-wired, unfed", "process", OPEN,
                  "needs a real labelled loan tape"),
        Component("SCHED", "scheduled monitoring · drift, thresholds, calibration (per market)", "engine"),
        Component("DPROV", "data provenance audit · every series real, in range, current", "engine"),
    ], [("BT", "AUD"), ("AB", "AUD"), ("AUD", "RATCHET"), ("CRED", "BT"), ("SCHED", "AUD"),
        ("DPROV", "AUD")]),

    Layer("7", "memory", "agent memory layer", "built — geometry admitted as a risk lens only", "mem", [
        Component("EP", "regime episode · state + decision + outcome", "state"),
        Component("MEMSTORE", "memory store · core / mid / outer tiers", "source"),
        Component("REC", "recall · similarity x adjacency x recency x outcome", "engine"),
        Component("CONC", "concentration risk · effective bets (validated H4)", "engine"),
        Component("EVICT", "evict to recipe + reconstruct", "process"),
    ], [("EP", "MEMSTORE"), ("MEMSTORE", "REC"), ("REC", "EP"),
        ("CONC", "EP"), ("MEMSTORE", "EVICT"), ("EVICT", "MEMSTORE")]),
]

# Master flow between layers (representative node per layer).
MASTER_EDGES = [
    ("PROFILE", "SP"), ("MFRAME", "SP"),
    ("FRED", "SP"), ("YF", "SP"), ("YF", "DESTALE"), ("RSS", "UP"),
    ("SP", "CLS"), ("UP", "E1"),
    ("MS", "ACL"), ("IFL", "ACL"),
    ("ADJ", "IE"), ("IE", "TERM"), ("TERM", "SIZE"), ("SIZE", "SIZED"),
    ("CONC", "SIZE"),
    ("TERM", "BT"), ("TERM", "AB"),
    ("TERM", "REC"), ("REC", "TERM"),
    ("BT", "MEMSTORE"),
]

CLASSDEFS = """
  classDef src fill:#f1efe8,stroke:#9a988f,color:#2c2c2a;
  classDef num fill:#e6f1fb,stroke:#185fa5,color:#0c447c;
  classDef narr fill:#eeedfe,stroke:#534ab7,color:#3c3489;
  classDef fuse fill:#e1f5ee,stroke:#0f6e56,color:#085041;
  classDef prod fill:#eaf3de,stroke:#3b6d11,color:#27500a;
  classDef gov fill:#f1efe8,stroke:#9a988f,color:#444441;
  classDef mem fill:#fbeaf0,stroke:#d4537e,color:#72243e;
  classDef open fill:#faeeda,stroke:#854f0b,color:#633806,stroke-dasharray:5 4;
  classDef gated fill:#eeeeec,stroke:#6b6b66,color:#3f3f3b,stroke-dasharray:2 3;
"""


def open_gateways() -> list[tuple[str, str]]:
    """Every genuinely UNBUILT component, for the docs and the mockup list.

    GATED components are excluded on purpose: they are built and measured, and
    listing them as gaps would misreport answered questions as open ones.
    """
    return [(c.label.split(" · ")[0], c.note)
            for lyr in LAYERS for c in lyr.components if c.status == OPEN]


def gated_components() -> list[tuple[str, str]]:
    """Built, measured, and deliberately switched off — with the reason."""
    return [(c.label.split(" · ")[0], c.note)
            for lyr in LAYERS for c in lyr.components if c.status == GATED]


def counts() -> dict:
    built = sum(1 for l in LAYERS for c in l.components if c.status == BUILT)
    gated = len(gated_components())
    return {"layers": len(LAYERS),
            "components": built + gated + len(open_gateways()),
            "built": built, "gated": gated, "open": len(open_gateways())}

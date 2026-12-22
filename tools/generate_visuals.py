"""
Regenerate every architecture visual from `system_map.py`.

    python tools/generate_visuals.py

Writes docs/ufis_blueprint.html, docs/ufis_flowchart.html and
docs/ufis_architecture_flow.html. Run it whenever the system changes: the
diagrams are derived, not hand-maintained, so they cannot quietly disagree with
the code. The live memory sphere is not part of this build's docs, because it
renders the contents of an actual memory store; generate your own with
`python -m src.memory.visualise` once you have episodes.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.system_map import (  # noqa: E402
    CLASSDEFS, CONTROL_EDGES, GATED, LAYERS, MASTER_EDGES, OPEN, TEMPO_SCOPE, counts,
    gated_components, open_gateways,
)

DOCS = ROOT / "docs"

HEAD = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
  :root{ --bg:#faf9f6; --text:#1a1a18; --text2:#605f59; --text3:#9a988f;
         --border:rgba(0,0,0,0.12); --chip:#f1efe8; }
  @media (prefers-color-scheme: dark){
    :root{ --bg:#1a1916; --text:#ecebe3; --text2:#a9a79e; --text3:#76746c;
           --border:rgba(255,255,255,0.15); --chip:#26241f; } }
  body{margin:0;background:var(--bg);color:var(--text);
    font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
  .wrap{max-width:1080px;margin:0 auto;padding:28px 22px 60px}
  h1{font-size:22px;font-weight:500;margin:0 0 4px}
  h2{font-size:18px;font-weight:500;margin:34px 0 2px;padding-top:18px;
     border-top:0.5px solid var(--border)}
  h2.master{border-top:2px solid var(--text3)}
  .cap{font-size:13px;color:var(--text2);margin:0 0 10px}
  .lead{font-size:13.5px;color:var(--text2);margin:0 0 12px}
  .legend{font-size:12.5px;color:var(--text2);line-height:1.8;
    border-bottom:0.5px solid var(--border);padding-bottom:14px;margin-bottom:6px}
  .gen{font-size:12px;color:var(--text3);margin-top:36px;padding-top:12px;
    border-top:0.5px solid var(--border)}
  ul.list{font-size:13.5px;color:var(--text2);line-height:1.7}
  code{background:var(--chip);padding:1px 5px;border-radius:4px;font-size:12px}
  .mermaid{font-size:14px;margin:6px 0 4px}
</style></head><body><div class="wrap">
"""

FOOT = """
<p class="gen">Generated from <code>tools/system_map.py</code> on __DATE__ by
<code>python tools/generate_visuals.py</code>. Do not hand-edit; change the map and regenerate.
__COUNTS__</p>
</div>
<script type="module">
  import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.esm.min.mjs';
  const dark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  mermaid.initialize({ startOnLoad: true, theme: dark ? 'dark' : 'default',
    flowchart: { useMaxWidth: true, htmlLabels: true, nodeSpacing: 40, rankSpacing: 48 } });
</script></body></html>
"""

LEGEND = """<div class="legend">
  Shapes: <code>&#9109;</code> data store · <code>&#9186;</code> process ·
  <code>&#11040;</code> engine/model · <code>&#9671;</code> decision ·
  <code>&#9634;</code> state object · <code>&#9707;</code> output ·
  <code>&#9187;</code> dashed = not live<br>
  Colours: grey data and governance · blue numerical · purple narrative ·
  indigo Tempo governor · teal fusion · green product · pink memory<br>
  Status: solid = built and live · <b>amber dashed = genuinely unbuilt</b> ·
  <b>grey dashed = built and measured, deliberately switched off</b><br>
  Arrows: thin = data · <b>thick = Tempo's control flow</b>, which lanes it runs in
  order and then its call into fusion. Tempo is the outermost call; fusion runs inside it.
</div>"""


_ALL_COMPONENTS = {c.id: c for lyr in LAYERS for c in lyr.components}


def _not_live(cid: str) -> bool:
    c = _ALL_COMPONENTS.get(cid)
    return bool(c and c.status in (OPEN, GATED))


def _edge(a: str, b: str, label: str = "", dashed: bool | None = None) -> str:
    """Dashed when either end is an open or gated component: a prospective
    connection is not a live data path, and drawing it solid would overstate it.

    Edge labels are ALWAYS quoted. Mermaid's parser chokes on bare parentheses
    (and other punctuation) inside `|...|`, and a single malformed edge fails the
    whole diagram: you get a blank pane, not a partial chart.
    """
    if dashed is None:
        dashed = _not_live(a) or _not_live(b)
    arrow = "-.->" if dashed else "-->"
    # Built outside the f-string: a backslash inside an f-string expression is
    # a SyntaxError before Python 3.12, and the project supports 3.10.
    lab = f'|"{label}"|' if label else ""
    return f"  {a} {arrow}{lab} {b}"


def _control(a: str, b: str, label: str) -> str:
    """Tempo's control flow: thick, or dotted when the target is not live."""
    arrow = "-.->" if (_not_live(a) or _not_live(b)) else "==>"
    return f'  {a} {arrow}|"{label}"| {b}'


def _layer_diagram(layer) -> str:
    """Zoomed diagram for one layer."""
    lines = ["flowchart TD", CLASSDEFS.rstrip()]
    lines.append(f'  subgraph L{layer.id}["{layer.heading}"]')
    for c in layer.components:
        lines.append(f"    {c.node()}")
    lines.append("  end")
    for a, b in layer.internal_edges:
        lines.append(_edge(a, b))
    for c in layer.components:
        lines.append(f"  class {c.id} {c.css_override or layer.css};")
    return "\n".join(lines)


def _master_diagram() -> str:
    lines = ["flowchart TD", CLASSDEFS.rstrip()]
    seen = {e for pair in MASTER_EDGES for e in pair} | {
        e for a, b, _ in CONTROL_EDGES for e in (a, b)}
    for layer in LAYERS:
        members = [c for c in layer.components if c.id in seen]
        if not members:
            continue
        lines.append(f'  subgraph M{layer.id}["{layer.heading}"]')
        for c in members:
            lines.append(f"    {c.node()}")
        lines.append("  end")
    for a, b in MASTER_EDGES:
        lines.append(_edge(a, b))
    for a, b, label in CONTROL_EDGES:
        lines.append(_control(a, b, label))
    for layer in LAYERS:
        for c in layer.components:
            if c.id in seen:
                lines.append(f"  class {c.id} {c.css_override or layer.css};")
    return "\n".join(lines)


def _flowchart_diagram() -> str:
    """Whole system, every component, one chart."""
    lines = ["flowchart TD", CLASSDEFS.rstrip()]
    for layer in LAYERS:
        lines.append(f'  subgraph F{layer.id}["{layer.heading}"]')
        for c in layer.components:
            lines.append(f"    {c.node()}")
        lines.append("  end")
    seen_edges = set()
    for layer in LAYERS:
        for a, b in layer.internal_edges:
            seen_edges.add((a, b))
            lines.append(_edge(a, b))
    for a, b in MASTER_EDGES:
        if (a, b) not in seen_edges:      # MASTER and internal edges can overlap
            lines.append(_edge(a, b))
    for a, b, label in CONTROL_EDGES:
        lines.append(_control(a, b, label))
    for layer in LAYERS:
        for c in layer.components:
            lines.append(f"  class {c.id} {c.css_override or layer.css};")
    return "\n".join(lines)


def _simple_flow_diagram() -> str:
    """One representative node per layer: the orientation view.

    The brains and fusion are drawn INSIDE a Tempo box because that is how the
    code runs: `tempo.run()` executes the lanes and then calls `fusion.fuse()`.
    """
    lines = ["flowchart TD", CLASSDEFS.rstrip()]
    by_id = {layer.id: layer for layer in LAYERS}

    def node(layer) -> str:
        return f'S_{layer.id}["<b>{layer.heading}</b><br/>{layer.subtitle}"]'

    for layer in LAYERS:
        if layer.id not in TEMPO_SCOPE and layer.id != "tempo":
            lines.append(f"  {node(layer)}")
    lines.append('  subgraph TEMPO_RUN["tempo.run(): the governor wraps both brains and fusion"]')
    lines.append(f"    {node(by_id['tempo'])}")
    for lid in TEMPO_SCOPE:
        lines.append(f"    {node(by_id[lid])}")
    lines.append("  end")
    # Mermaid's default subgraph fill is pale yellow, which reads like the
    # legend's amber "open gateway". Tie the box to Tempo's indigo instead.
    lines.append("  style TEMPO_RUN fill:#f3f4fb,stroke:#3949ab,stroke-width:1.5px,color:#1a237e")

    # The two brains run independently off ingestion and converge only at
    # fusion; chaining them would misrepresent the core architectural claim.
    # Layer 0 binds into ingestion and the classifier: it parameterises both.
    for a, b in [("S_entry", "S_tempo"),
                 ("S_markets", "S_ingest"), ("S_markets", "S_numbrain"),
                 ("S_data", "S_ingest"),
                 ("S_ingest", "S_numbrain"), ("S_ingest", "S_narrbrain"),
                 ("S_numbrain", "S_fusion"), ("S_narrbrain", "S_fusion"),
                 ("S_fusion", "S_product"), ("S_product", "S_learn")]:
        lines.append(f"  {a} --> {b}")
    for a, b, label in [("S_tempo", "S_numbrain", "runs lanes, cheapest first"),
                        ("S_tempo", "S_narrbrain", "within budget"),
                        ("S_tempo", "S_fusion", "then calls fuse()")]:
        lines.append(f'  {a} ==>|"{label}"| {b}')

    # The loops are what make this a system rather than a pipeline.
    for a, b, label in [
        ("S_product", "S_memory", "episode written"),
        ("S_memory", "S_product", "recalled analogue + concentration risk"),
        ("S_learn", "S_memory", "realised outcomes"),
        ("S_learn", "S_fusion", "learned weights: open gateway"),
    ]:
        lines.append(_edge(a, b, label, dashed=True))
    for layer in LAYERS:
        lines.append(f"  class S_{layer.id} {layer.css};")
    return "\n".join(lines)


def _page(title: str, cap: str, blocks: list[tuple[str, str, str]], extra: str = "") -> str:
    c = counts()
    parts = [HEAD.replace("__TITLE__", title),
             f"<h1>{title}</h1><p class='cap'>{cap}</p>", LEGEND]
    for heading, lead, diagram in blocks:
        cls = " class='master'" if heading.lower().startswith("master") else ""
        parts.append(f"<h2{cls}>{heading}</h2>")
        if lead:
            parts.append(f"<p class='lead'>{lead}</p>")
        parts.append(f'<pre class="mermaid">\n{diagram}\n</pre>')
    parts.append(extra)
    parts.append(FOOT.replace("__DATE__", date.today().isoformat())
                 .replace("__COUNTS__",
                          f"{c['layers']} layers · {c['built']} built components · "
                          f"{c['gated']} built-but-gated · {c['open']} open gateways."))
    return "\n".join(parts)


def build_blueprint() -> Path:
    blocks = [(f"Layer {l.heading}", l.subtitle, _layer_diagram(l)) for l in LAYERS]
    blocks.append(("Master blueprint: every layer connected",
                   "The whole system end to end, with Tempo's control flow, the run record, "
                   "the learning loop and the memory layer.",
                   _master_diagram()))
    gaps = "".join(f"<li><b>{name}</b>: {note}</li>" for name, note in open_gateways())
    gated = "".join(f"<li><b>{name}</b>: {note}</li>" for name, note in gated_components())
    extra = (f"<h2>Open gateways</h2><ul class='list'>{gaps}</ul>"
             f"<h2>Built, measured, switched off</h2><ul class='list'>{gated}</ul>")
    out = DOCS / "ufis_blueprint.html"
    out.write_text(_page("UFIS-X public build: system blueprint",
                         "each layer zoomed with its internals · solid = built · dashed amber = "
                         "open gateway · dashed grey = built, measured, deliberately off",
                         blocks, extra), encoding="utf-8")
    return out


def build_flowchart() -> Path:
    out = DOCS / "ufis_flowchart.html"
    out.write_text(_page(
        "UFIS-X public build: system flowchart, models, engines and open gateways",
        "every component in one chart · shape = kind · thick = Tempo's control flow",
        [("Whole system", "", _flowchart_diagram())]), encoding="utf-8")
    return out


def build_architecture_flow() -> Path:
    out = DOCS / "ufis_architecture_flow.html"
    out.write_text(_page(
        "UFIS-X public build: architecture, data and decision flow",
        "the orientation view: one node per layer, Tempo wrapping the brains and fusion, "
        "and the loops that close the system",
        [("Layer flow", "", _simple_flow_diagram())]), encoding="utf-8")
    return out


def main() -> None:
    DOCS.mkdir(exist_ok=True)
    for fn in (build_blueprint, build_flowchart, build_architecture_flow):
        print("wrote", fn())
    c = counts()
    print(f"\n{c['layers']} layers · {c['built']} built · {c['gated']} gated · "
          f"{c['open']} open gateways:")
    for name, note in open_gateways():
        print(f"  - OPEN   {name}: {note}")
    for name, note in gated_components():
        print(f"  - GATED  {name}: {note}")


if __name__ == "__main__":
    main()

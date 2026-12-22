"""
Bind the memory sphere to real episodes.

Regenerates `docs/memory_sphere_live.html` with the live store inlined, so the
geometry stops being an illustration and becomes a readout:

    shell (radius)  permanence tier — core / mid / outer
    latitude        causal confidence
    longitude       correlational confidence
    point size      conviction
    point colour    concentration risk (the validated coordinate)
    connectors      episode -> the foundations it can be rebuilt from

Data is inlined rather than fetched because a file:// page cannot read a local
JSON without tripping CORS.
"""
from __future__ import annotations

import json
from pathlib import Path

from src.memory.store import RegimeMemory
from src.utils.config import resolve_path

OUT = resolve_path("docs") / "memory_sphere_live.html"
TIER_RADIUS = {"core": 1.5, "mid": 1.95, "outer": 2.4}


def episode_points(memory: RegimeMemory) -> list[dict]:
    """Place each episode on its shell from its coordinates."""
    pts = []
    for ep in memory.episodes.values():
        lat = (ep.causal_confidence - 0.5) * 3.14159          # [-pi/2, pi/2]
        lon = ep.correlational_confidence * 6.28318           # [0, 2pi]
        pts.append({
            "id": ep.episode_id,
            "regime": ep.regime,
            "asof": ep.asof[:10],
            "tier": ep.tier,
            "r": TIER_RADIUS.get(ep.tier, 2.4),
            "lat": round(lat, 4),
            "lon": round(lon, 4),
            "size": round(0.05 + 0.10 * float(ep.conviction or 0), 4),
            "conc": round(float(ep.concentration_risk or 0), 4),
            "recalls": ep.recall_count,
            "evicted": bool(ep.evicted),
            "hasOutcome": bool(ep.outcome),
            "connectors": ep.connectors,
            "label": (ep.compressed_summary or ep.summary_text())[:150],
        })
    return pts


def render(memory: RegimeMemory | None = None, out: Path | None = None) -> Path:
    memory = memory or RegimeMemory()
    if not memory.episodes:
        memory.seed_core()
    pts = episode_points(memory)
    stats = memory.stats()
    out = Path(out) if out else OUT

    html = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>UFIS memory sphere — live episodes</title>
<style>
  :root{ --bg:#faf9f6; --text:#1a1a18; --text2:#605f59; --line:#4a4a46; }
  @media (prefers-color-scheme: dark){
    :root{ --bg:#141310; --text:#ecebe3; --text2:#a9a79e; --line:#8d8b83; } }
  html,body{margin:0;height:100%;background:var(--bg);color:var(--text);
    font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
  .wrap{max-width:1080px;margin:0 auto;padding:20px}
  h1{font-size:19px;font-weight:500;margin:0 0 2px}
  .cap{font-size:13px;color:var(--text2);margin:0 0 10px}
  .legend{font-size:12.5px;color:var(--text2);line-height:1.8;margin-bottom:10px}
  .chip{display:inline-block;padding:2px 8px;border-radius:7px;margin-right:6px;font-size:12px}
  #stage{width:100%;height:66vh;min-height:420px;border-radius:14px;
    border:0.5px solid rgba(128,128,128,0.25);overflow:hidden}
  #info{margin-top:10px;font-size:13px;color:var(--text2);min-height:42px;line-height:1.5}
</style></head><body>
<div class="wrap">
  <h1>UFIS memory sphere — live episodes</h1>
  <p class="cap">drag to rotate · scroll to zoom · hover a point for its episode</p>
  <div class="legend">
    <span class="chip" style="background:#1d9e75;color:#04342c">core</span>permanent foundations (never evicted) ·
    <span class="chip" style="background:#534ab7;color:#eeedfe">mid</span>consolidated ·
    <span class="chip" style="background:#185fa5;color:#e6f1fb">outer</span>recent / situational<br>
    latitude = causal confidence · longitude = correlational confidence · size = conviction ·
    <b>colour intensity = concentration risk</b> (the replicated geometric coordinate) · lines = reconstruction recipe
  </div>
  <div id="stage"></div>
  <div id="info">__STATS__</div>
</div>
<script type="importmap">
{ "imports": { "three": "https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js",
  "three/addons/": "https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/" } }
</script>
<script type="module">
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
const EPISODES = __DATA__;

const stage = document.getElementById('stage');
const info = document.getElementById('info');
const lineColor = new THREE.Color(getComputedStyle(document.documentElement).getPropertyValue('--line').trim());
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(45, stage.clientWidth/stage.clientHeight, 0.1, 100);
camera.position.set(4.2, 2.3, 5.2);
const renderer = new THREE.WebGLRenderer({antialias:true, alpha:true});
renderer.setPixelRatio(Math.min(window.devicePixelRatio,2));
renderer.setSize(stage.clientWidth, stage.clientHeight);
stage.appendChild(renderer.domElement);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true; controls.autoRotate = true; controls.autoRotateSpeed = 0.5;
controls.minDistance = 3.0; controls.maxDistance = 14;

const TIER_COLOR = { core:0x1d9e75, mid:0x534ab7, outer:0x185fa5 };
const SEG = 84;
function shell(R, hex, op){
  const g = new THREE.Group();
  const m = new THREE.LineBasicMaterial({color:hex, transparent:true, opacity:op});
  for(let k=0;k<10;k++){ const lon=k/10*Math.PI*2, p=[];
    for(let i=0;i<=SEG;i++){ const la=-Math.PI/2+i/SEG*Math.PI;
      p.push(new THREE.Vector3(R*Math.cos(la)*Math.cos(lon), R*Math.sin(la), R*Math.cos(la)*Math.sin(lon))); }
    g.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(p), m)); }
  for(let d=-60;d<=60;d+=30){ const la=d/180*Math.PI, y=R*Math.sin(la), rr=R*Math.cos(la), p=[];
    for(let i=0;i<SEG;i++){ const lon=i/SEG*Math.PI*2; p.push(new THREE.Vector3(rr*Math.cos(lon), y, rr*Math.sin(lon))); }
    g.add(new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(p), m)); }
  return g;
}
scene.add(shell(1.5, TIER_COLOR.core, 0.30));
scene.add(shell(1.95, TIER_COLOR.mid, 0.20));
scene.add(shell(2.4, TIER_COLOR.outer, 0.14));

function pos(e){ return new THREE.Vector3(
  e.r*Math.cos(e.lat)*Math.cos(e.lon), e.r*Math.sin(e.lat), e.r*Math.cos(e.lat)*Math.sin(e.lon)); }
const byId = {}; EPISODES.forEach(e => byId[e.id] = e);
const spheres = [];
for(const e of EPISODES){
  const base = new THREE.Color(TIER_COLOR[e.tier] ?? 0x888880);
  // concentration risk drives the point toward red: the validated warning.
  const col = base.clone().lerp(new THREE.Color(0xe24b4a), Math.min(Math.max(e.conc,0),1));
  const mesh = new THREE.Mesh(new THREE.SphereGeometry(e.size, 16, 12),
    new THREE.MeshBasicMaterial({color: col, transparent:true, opacity: e.evicted?0.45:0.95}));
  mesh.position.copy(pos(e)); mesh.userData = e; scene.add(mesh); spheres.push(mesh);
  for(const cid of (e.connectors||[])){ const f = byId[cid]; if(!f) continue;
    const g = new THREE.BufferGeometry().setFromPoints([pos(e), pos(f)]);
    g.setAttribute('color', new THREE.Float32BufferAttribute(
      [col.r,col.g,col.b, 0.11,0.62,0.46], 3));
    scene.add(new THREE.Line(g, new THREE.LineBasicMaterial({vertexColors:true, transparent:true, opacity:0.5}))); }
}

const ray = new THREE.Raycaster(); const mouse = new THREE.Vector2();
renderer.domElement.addEventListener('mousemove', ev => {
  const r = renderer.domElement.getBoundingClientRect();
  mouse.x = ((ev.clientX-r.left)/r.width)*2-1; mouse.y = -((ev.clientY-r.top)/r.height)*2+1;
  ray.setFromCamera(mouse, camera);
  const hit = ray.intersectObjects(spheres)[0];
  if(hit){ const e = hit.object.userData;
    info.innerHTML = '<b>'+e.regime+'</b> · '+e.asof+' · tier '+e.tier+
      ' · concentration '+e.conc.toFixed(2)+' · recalls '+e.recalls+
      (e.hasOutcome?' · outcome known':'')+(e.evicted?' · evicted (recipe kept)':'')+
      '<br>'+e.label; }
});
addEventListener('resize', () => { camera.aspect = stage.clientWidth/stage.clientHeight;
  camera.updateProjectionMatrix(); renderer.setSize(stage.clientWidth, stage.clientHeight); });
(function loop(){ requestAnimationFrame(loop); controls.update(); renderer.render(scene, camera); })();
</script></body></html>"""

    stats_line = (f"{stats['n_episodes']} episodes · "
                  + " · ".join(f"{k} {v}" for k, v in sorted(stats["by_tier"].items()))
                  + f" · {stats['n_with_outcome']} with known outcomes"
                  + f" · {stats['n_evicted']} evicted to recipe")
    html = html.replace("__DATA__", json.dumps(pts)).replace("__STATS__", stats_line)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out


if __name__ == "__main__":
    print("wrote", render())

// Render/UI glue — run-verified. Builds a graphology graph from transform output
// and renders it with sigma; wires the controls. Pure logic lives in transform.js.
import Graph from "graphology";
import Sigma from "sigma";
import forceAtlas2 from "graphology-layout-forceatlas2";

import { api } from "./api.js";
import { cleanUsername, pathHighlightSet, reloadTarget, transform } from "./transform.js";

const el = (id) => document.getElementById(id);
const setStatus = (m) => { el("status").textContent = m; };

let renderer = null;
let currentView = null;      // {type, key}
let currentNodeIds = [];

function render(tview) {
  const g = new Graph();
  for (const n of tview.nodes) {
    g.addNode(n.id, {
      label: n.borderColor ? `🔒 ${n.label}` : n.label,  // private marker
      size: n.size,
      color: n.color,
      x: Math.random(),
      y: Math.random(),
    });
  }
  for (const e of tview.edges) {
    const key = `${e.source}->${e.target}`;
    if (!g.hasEdge(key)) g.addEdgeWithKey(key, e.source, e.target, { size: 0.6, color: "#ddd" });
  }
  forceAtlas2.assign(g, { iterations: 250, settings: { gravity: 1, scalingRatio: 12 } });

  if (renderer) renderer.kill();              // replace, never merge (WEB-008 mechanic)
  renderer = new Sigma(g, el("graph"), { defaultEdgeType: "arrow" });
  renderer.on("clickNode", ({ node }) => loadEgo(node));

  currentNodeIds = tview.nodes.map((n) => n.id);
  el("truncated").style.display = tview.truncated ? "block" : "none";  // per-view (WEB-007)
}

// @spec WEB-008
async function loadEgo(username) {
  const u = cleanUsername(username);
  if (!u) { setStatus("enter a username"); return; }
  setStatus(`loading ${u}…`);
  const r = await api.ego(u);
  if (r.kind === "not_found") { setStatus(`not found: ${u}`); return; }   // WEB-011
  currentView = { type: "ego", key: u };
  render(transform(r.body));
  setStatus(`${r.body.nodes.length} nodes${r.body.truncated ? " (capped)" : ""}`);
}

// @spec WEB-009
async function showPath() {
  const a = cleanUsername(el("pathA").value);
  const b = cleanUsername(el("pathB").value);
  if (!a || !b) { setStatus("enter both usernames"); return; }
  const r = await api.path(a, b);
  if (r.kind === "not_found") { el("pathResult").textContent = "account not found"; return; }
  const { path, degrees } = r.body;
  if (!path.length) { el("pathResult").textContent = `${a} → ${b}: no path`; return; }
  el("pathResult").textContent = `${path.join(" → ")} · ${degrees} hops`;
  const hl = new Set(pathHighlightSet(path, currentNodeIds));
  if (renderer) {
    renderer.setSetting("nodeReducer", (id, attrs) =>
      hl.has(id) ? { ...attrs, color: "#000", size: attrs.size + 2 } : attrs);
    renderer.refresh();
  }
}

async function loadRankings() {
  const r = await api.centralPrivate();
  const rows = r.kind === "ok" ? r.body : [];
  const list = el("rankings");
  list.innerHTML = rows.length ? "" : "<li><em>none yet</em></li>";
  for (const row of rows) {
    const li = document.createElement("li");
    li.textContent = `${row.username} · ${row.inDegree}`;
    li.style.cursor = "pointer";
    li.onclick = () => loadEgo(row.username);
    list.appendChild(li);
  }
}

// @spec WEB-010
async function recompute() {
  setStatus("recomputing metrics…");
  const res = await api.analyze();
  setStatus(`metrics computed · ${res.nodes} nodes`);
  const target = reloadTarget(currentView);   // ego -> reload; community -> skip
  if (target) loadEgo(target);
}

el("load").onclick = () => loadEgo(el("u").value);
el("pathBtn").onclick = showPath;
el("ranksBtn").onclick = loadRankings;
el("recomputeBtn").onclick = recompute;

loadEgo(el("u").value);  // initial view

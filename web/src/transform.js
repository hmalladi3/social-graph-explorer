// WEB pure logic — see docs/specs/web.md. No sigma/graphology/DOM imports, so it
// is unit-testable. The renderer (main.js) consumes this output.

export const PALETTE = [
  "#e6194B", "#3cb44b", "#ffe119", "#4363d8", "#f58231",
  "#911eb4", "#42d4f4", "#f032e6", "#bfef45", "#fabed4",
];
export const GREY = "#9a9a9a";          // reserved; NOT a palette member (WEB-003)
export const PRIVATE_BORDER = "#e6194B"; // halo for private nodes (WEB-006)

const BASE_SIZE = 4;
const SCALE = 20;
const MAX_SIZE = 30;

function nodeSize(pagerank) {
  const p = typeof pagerank === "number" && pagerank > 0 ? pagerank : 0;  // floor (WEB-002)
  return Math.min(BASE_SIZE + Math.sqrt(p) * SCALE, MAX_SIZE);
}

function nodeColor(community) {
  if (community === null || community === undefined) return GREY;          // WEB-003
  const n = PALETTE.length;
  return PALETTE[((community % n) + n) % n];
}

// @spec WEB-001, WEB-002, WEB-003, WEB-004, WEB-005, WEB-006, WEB-007
export function transform(view) {
  const nodesIn = (view && view.nodes) || [];
  const edgesIn = (view && view.edges) || [];

  const seen = new Set();
  const nodes = [];
  for (const n of nodesIn) {
    if (seen.has(n.id)) continue;                       // de-dup, first wins (WEB-004)
    seen.add(n.id);
    const label = n.label && String(n.label).length ? n.label : n.id;  // label->id (WEB-004)
    const node = {
      id: n.id,
      label,
      size: nodeSize(n.pagerank),
      color: nodeColor(n.community),
      isPrivate: n.isPrivate === true ? true : n.isPrivate === false ? false : null,
    };
    if (n.isPrivate === true) node.borderColor = PRIVATE_BORDER;
    nodes.push(node);
  }

  const ids = new Set(nodes.map((n) => n.id));
  const edges = [];
  for (const e of edgesIn) {
    if (e.source === e.target) continue;                // self-loop (WEB-004)
    if (!ids.has(e.source) || !ids.has(e.target)) continue;  // dangling (WEB-004)
    edges.push({ source: e.source, target: e.target });
  }

  return { nodes, edges, truncated: (view && view.truncated) === true };  // WEB-007
}

// @spec WEB-008
export function cleanUsername(input) {
  const t = (input ?? "").trim();
  return t.length ? t : null;
}

// @spec WEB-009
export function pathHighlightSet(path, currentNodeIds) {
  const present = new Set(currentNodeIds || []);
  return (path || []).filter((id) => present.has(id));
}

// @spec WEB-010
export function reloadTarget(currentView) {
  return currentView && currentView.type === "ego" ? currentView.key : null;
}

// @spec WEB-011
export function classifyResponse(status) {
  return status === 404 ? "not_found" : "ok";
}

// Tests for the WEB pure logic. See docs/specs/web.md.
// transform.js is pure (no sigma/graphology import), so this runs under vitest
// with no WebGL/DOM. The sigma/fetch/DOM wiring is run-verified, not here.
import { test, expect } from "vitest";

import {
  transform,
  cleanUsername,
  pathHighlightSet,
  reloadTarget,
  classifyResponse,
  PALETTE,
  GREY,
  PRIVATE_BORDER,
} from "./transform.js";

const view = (nodes, edges = [], truncated = false) => ({ nodes, edges, truncated });


// @spec WEB-001
test("transform maps a view to render-ready nodes/edges and preserves truncated", () => {
  const out = transform(view(
    [{ id: "a", label: "A", isPrivate: false, pagerank: 0.25, community: 0 }],
    [], false,
  ));
  const n = out.nodes[0];
  expect(n).toMatchObject({ id: "a", label: "A", isPrivate: false });
  expect(typeof n.size).toBe("number");
  expect(typeof n.color).toBe("string");
  expect(out.truncated).toBe(false);
});


// @spec WEB-002
test("node size floors at baseSize and clamps at maxSize", () => {
  const sz = (pr) => transform(view([{ id: "x", pagerank: pr }])).nodes[0].size;
  expect(sz(null)).toBe(4);   // unmetered -> baseSize
  expect(sz(0)).toBe(4);
  expect(sz(-5)).toBe(4);     // negative floored, no NaN
  expect(sz(0.25)).toBe(14);  // 4 + sqrt(0.25)*20
  expect(sz(100)).toBe(30);   // clamped
});


// @spec WEB-003
test("node colour uses palette by community; null/absent -> reserved grey", () => {
  const col = (c) => transform(view([{ id: "x", community: c }])).nodes[0].color;
  expect(col(0)).toBe(PALETTE[0]);                       // 0 is a real colour
  expect(col(12)).toBe(PALETTE[12 % PALETTE.length]);    // wraps
  expect(col(null)).toBe(GREY);
  expect(transform(view([{ id: "y" }])).nodes[0].color).toBe(GREY);  // absent
  expect(PALETTE).not.toContain(GREY);                   // grey never a palette index
});


// @spec WEB-004
test("transform drops dangling/self-loop edges, de-dups nodes, falls back label->id", () => {
  const out = transform(view(
    [{ id: "a", label: "A" }, { id: "a", label: "DUP" }, { id: "b", label: "" }],
    [{ source: "a", target: "b" }, { source: "a", target: "c" }, { source: "a", target: "a" }],
  ));
  expect(out.nodes.length).toBe(2);                              // a de-duped
  expect(out.nodes.find((n) => n.id === "b").label).toBe("b");   // empty label -> id
  const keys = out.edges.map((e) => `${e.source}->${e.target}`);
  expect(keys).toContain("a->b");
  expect(keys).not.toContain("a->c");   // dangling dropped
  expect(keys).not.toContain("a->a");   // self-loop dropped
});


// @spec WEB-005
test("transform of an empty view yields an empty graph", () => {
  const out = transform(view([], [], false));
  expect(out.nodes).toEqual([]);
  expect(out.edges).toEqual([]);
});


// @spec WEB-006
test("private nodes carry a distinct border marker", () => {
  const priv = transform(view([{ id: "p", isPrivate: true }])).nodes[0];
  const pub = transform(view([{ id: "q", isPrivate: false }])).nodes[0];
  expect(priv.borderColor).toBe(PRIVATE_BORDER);
  expect(pub.borderColor).toBeUndefined();
});


// @spec WEB-007
test("transform passes through truncated and defaults missing to false", () => {
  expect(transform(view([], [], true)).truncated).toBe(true);
  expect(transform({ nodes: [], edges: [] }).truncated).toBe(false);
});


// @spec WEB-008
test("cleanUsername trims and blocks empty/whitespace", () => {
  expect(cleanUsername("  ")).toBe(null);
  expect(cleanUsername("")).toBe(null);
  expect(cleanUsername("  alice ")).toBe("alice");
  expect(cleanUsername("bob")).toBe("bob");
});


// @spec WEB-009
test("pathHighlightSet returns the path nodes present in the current view", () => {
  expect(pathHighlightSet(["a", "b", "c"], ["a", "c", "d"])).toEqual(["a", "c"]);
  expect(pathHighlightSet([], ["a"])).toEqual([]);
});


// @spec WEB-010
test("reloadTarget returns the username only for ego views", () => {
  expect(reloadTarget({ type: "ego", key: "alice" })).toBe("alice");
  expect(reloadTarget({ type: "community", key: 7 })).toBe(null);
  expect(reloadTarget(null)).toBe(null);
});


// @spec WEB-011
test("classifyResponse distinguishes 404 not_found from 200 ok", () => {
  expect(classifyResponse(404)).toBe("not_found");
  expect(classifyResponse(200)).toBe("ok");
});

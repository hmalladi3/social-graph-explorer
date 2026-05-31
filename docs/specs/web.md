# Web — EARS Specs

Segment: **`WEB`** (see `docs/llds/web.md`). The front-end consuming the `API`.
These specs target the **pure logic** (`transform` + decision helpers) that is
unit-testable without WebGL/DOM; the sigma rendering, fetch calls, and DOM event
wiring are the implementation graph built on this logic and are run-verified.
Constants: `baseSize=4`, `scale=20`, `maxSize=30`; a 10-colour palette plus a
reserved grey.

## Transform (pure)

- [ ] **WEB-001**: `transform(view)` shall map an API `{nodes, edges, truncated}` view to `{nodes, edges, truncated}` where each node carries `id`, `label`, `size`, `color`, and `isPrivate`, including only nodes and edges present in the input view.
- [ ] **WEB-002**: A node's `size` shall be `clamp(baseSize + sqrt(max(pagerank, 0)) * scale, baseSize, maxSize)` — a `null`, `0`, or negative `pagerank` yields `baseSize` (never `NaN` or an unbounded value).
- [ ] **WEB-003**: A node's `color` shall be `palette[community % palette.length]` (so `community = 0` is a real palette colour); a `null` or absent `community` shall render the reserved grey, which is never a palette index.
- [ ] **WEB-004**: `transform` shall drop edges whose source or target is not in the node set and edges where `source === target`, de-duplicate repeated node ids (first wins), and fall back a node's `label` to its `id` when the label is missing or empty.
- [ ] **WEB-005**: `transform` of an empty view (`{nodes:[], edges:[]}`) shall produce an empty graph without error.
- [ ] **WEB-006**: A node with `isPrivate === true` shall carry a distinct visual marker (a border/halo attribute) separating it from public and unobserved nodes.
- [ ] **WEB-007**: `transform` shall pass through the view's `truncated` flag so the UI can show a "view capped" indicator when true and clear it when false.

## Decision helpers (pure)

- [ ] **WEB-008**: `cleanUsername(input)` shall trim the input and return `null` for an empty/whitespace-only username (so the UI blocks the fetch), otherwise the trimmed handle.
- [ ] **WEB-009**: `pathHighlightSet(path, currentNodeIds)` shall return the subset of the path's nodes that are present in the currently rendered view.
- [ ] **WEB-010**: `reloadTarget(currentView)` shall return the username for an ego view and `null` for any other view or when no view is loaded (so recompute reloads ego views by their stable key but not ephemeral community views).
- [ ] **WEB-011**: `classifyResponse(status, body)` shall map a `404` to a `not_found` result and a `200` to an `ok` result, so the UI surfaces "not found" (e.g. unknown account/community) distinctly from a successful empty view and never renders a 404 body.

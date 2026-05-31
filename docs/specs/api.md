# API — EARS Specs

Segment: **`API`** (see `docs/llds/api.md`). FastAPI HTTP layer over the graph;
wraps `ANLY` operations and STORE reads as JSON. View responses are
`{nodes, edges, truncated}`; `HARD_MAX` is the global per-view node ceiling.

## Health

- [ ] **API-001**: `GET /health` shall return `ok` together with the current `:User` and `:FOLLOWS` counts.

## Subgraph Views

- [ ] **API-002**: `GET /ego/{username}` shall return `{nodes, edges, truncated}` — the center plus its undirected neighbors capped at `limit`, with edges only among the returned node set; a known account with zero neighbors returns just the center node (`edges: []`, `truncated: false`).
- [ ] **API-003**: When a view caps its node set (by `limit` or `HARD_MAX`), the API shall select neighbors most-central-first (`pagerank` DESC, then `userId`) and set `truncated: true`; an uncapped view sets `truncated: false`.
- [ ] **API-004**: A view's effective node cap shall be `min(limit, HARD_MAX)` with `HARD_MAX = 1000` (default `limit` 300 for views); the API shall never return the entire graph in one response.
- [ ] **API-005**: `GET /community/{communityId}` shall return the members of that Leiden community as a `{nodes, edges, truncated}` view.
- [ ] **API-006**: If the account or community addressed by `/ego` or `/community` matches no node, then the API shall respond **404**.

## Rankings

- [ ] **API-007**: `GET /centrality` shall return up to `limit` nodes having the requested `metric` property (`pagerank` or `betweenness`), in descending score with `userId` as tie-break, and an empty list (200) when none have been computed.
- [ ] **API-008**: `GET /central-private` shall return the central-private ranking from `ANLY` (200; an empty list when nothing qualifies).

## Analytic Delegation

- [ ] **API-009**: `GET /mutuals` shall return `ANLY.mutuals(a, b, direction)`; if either account is absent from the graph, the API shall respond **404**.
- [ ] **API-010**: `GET /path` shall return `ANLY.shortest_path(a, b, max_hops)`; if either endpoint is absent the API shall respond **404**, and if both exist but no path is found within `max_hops` it shall respond **200** with `{path: [], degrees: null}`.
- [ ] **API-011**: `GET /deltas` shall return `ANLY.deltas(since)` as `{new, lost}`.

## Analyze

- [ ] **API-012**: `POST /analyze` shall run `ANLY.run_metrics` and return `{computed: true, nodes, relationships, metricsComputedAt}`; on an empty graph `nodes` is 0 and `metricsComputedAt` is null.

## Validation & Boundary

- [ ] **API-013**: The API shall reject invalid query parameters with **422** — `limit >= 1`, `max_hops >= 1` (default 6), `metric ∈ {pagerank, betweenness}`, `direction ∈ {following, followers}` (default `following`), and `since` a required integer.
- [ ] **API-014**: The API shall not write `:User`/`:FOLLOWS` structure; only `POST /analyze` causes writes (computed node properties, via `ANLY`).
- [ ] **API-015**: The API shall permit cross-origin requests from the web front-end origin.
- [ ] **API-016**: When more than one `:User` shares the username addressed by an endpoint, the API shall resolve deterministically to the node with the lowest `userId`.

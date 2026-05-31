# API (API)

> Segment prefix: **`API`** (EARS IDs `API-NNN`). Owns the HTTP layer: FastAPI
> endpoints that expose ANLY operations and STORE reads as JSON for the `WEB`
> front-end. It does **not** compute analytics (delegates to `ANLY`) or write graph
> data (that is `LOAD`).

## Context and Design Philosophy

A thin, read-mostly HTTP seam between the graph and the browser. Per the HLD,
the browser never renders the whole graph, so the API serves **bounded, filtered
subgraph views** (ego networks, communities) shaped for graphology/sigma, plus the
analytic results from `ANLY`. The only state-changing endpoint triggers analysis
recompute; the API itself never mutates the follow graph.

Guiding principles:
- **Delegate, don't reimplement.** Analytic logic lives in `ANLY`; the API wraps
  `Analysis(driver)` and adds only HTTP concerns + view-shaping reads.
- **Bounded views only.** Every subgraph response is capped; no full-graph dump.
- **Data, not pixels.** Responses carry data fields (`pagerank`, `community`,
  `isPrivate`); mapping to size/colour is the `WEB` segment's job.

## Endpoints

| Method | Path | Params | Delegates to | Response |
|---|---|---|---|---|
| GET | `/health` | — | STORE read | `{ok, users, follows}` |
| GET | `/ego/{username}` | `limit` | view-query | `{nodes, edges}` |
| GET | `/community/{communityId}` | `limit` | view-query | `{nodes, edges}` |
| GET | `/centrality` | `metric` (`pagerank`\|`betweenness`), `limit` | reads ANLY props | `[{username, score}]` |
| GET | `/central-private` | `limit` | `ANLY.central_private` | `[{username, inDegree}]` |
| GET | `/mutuals` | `a`, `b`, `direction` | `ANLY.mutuals` | `{shared, count, overlapCoefficient, jaccard, complete}` |
| GET | `/path` | `a`, `b`, `max_hops` | `ANLY.shortest_path` | `{path, degrees}` |
| GET | `/deltas` | `since` | `ANLY.deltas` | `{new, lost}` |
| POST | `/analyze` | — | `ANLY.run_metrics` | `{computed: true, nodes, relationships, metricsComputedAt}` |

## View JSON Shape

Subgraph views (`/ego`, `/community`) return the shape graphology consumes:

```json
{
  "nodes": [{"id": "<userId>", "label": "<username>", "isPrivate": true|false|null,
             "pagerank": 0.0|null, "community": 3|null}],
  "edges": [{"source": "<userId>", "target": "<userId>"}],
  "truncated": false
}
```

Computed props (`pagerank`, `community`) are included when present and `null`
otherwise (i.e. before `POST /analyze` has run). Only edges **among the returned
node set** are included. `truncated` is `true` when the view was capped (by `limit`
or the hard max) so the consumer can tell a capped view from a complete one.

## Filtering & Bounds

- `/ego/{username}` returns the center plus its direct neighbors (undirected),
  capped at `limit` neighbors (default 300). Neighbors are selected **most-central
  first** — ordered by `pagerank` DESC (nulls last), then `userId` — so truncation
  keeps the interesting nodes deterministically.
- **Cap first, then edges.** The node set is capped *before* edges are collected,
  and only edges among the kept set are returned — no edge dangles to a dropped
  neighbor.
- `/community/{id}` returns members of one Leiden community, capped at `limit`.
  Community IDs are **per-run ephemeral** (ANLY/Leiden) — `/community` is meaningful
  only against the latest `POST /analyze`; before any run, every `community` is null
  so any id ⇒ 404. Consumers must use IDs from a recent response, not persist them.
- **`limit` is clamped**, not errored: effective cap is `min(limit, HARD_MAX)` with
  **`HARD_MAX = 1000`**. Default `limit` is **300 for views**, **50 for rankings**.
  The API never returns the whole graph.
- A view sets **`truncated: true`** whenever the cap dropped nodes. Ranking
  endpoints (`/centrality`, `/central-private`) are bounded by `limit` (not the
  view hard-max) and return plain lists.

## Addressing & Resolution

Endpoints address nodes by **username**, but STORE guarantees only `userId` is
unique (`username` has an index, not a constraint). When more than one node shares
the addressed username (rename/recycle — rare), the API resolves **deterministically
to the lowest `userId`**. A `userId`-addressing alternative is deferred.

## Error Mapping

One consistent policy across endpoints:

- **Missing account or community ⇒ 404**, uniformly. The API validates existence
  up front (`/ego`, `/community`, `/mutuals`, `/path`) and returns 404 — so ANLY's
  missing-account `ValueError` is a never-hit safety net (would surface as 500 if it
  ever fired, signalling a bug).
- **Invalid params ⇒ 422** via FastAPI `Query` constraints: `limit` `ge=1`,
  `max_hops` `ge=1` (default 6), `metric ∈ {pagerank, betweenness}`,
  `direction ∈ {following, followers}` (default `following`), `since` a required
  int. (So `limit=0` is 422 everywhere — not 400.)
- **No-path** on `/path` (both endpoints exist) ⇒ **200** `{path:[], degrees:null}`.
  Since `ANLY.shortest_path` returns `{path:[], degrees:null}` for *both* a missing
  endpoint and a genuine no-path, the API's up-front existence check is what
  distinguishes the 404 from the 200.
- **Empty result** on a ranking endpoint (`/central-private`, `/centrality`) ⇒
  **200** `[]` — not 404; there is no addressed account to be "missing".
- `/centrality` ties are broken by `userId` (descending score), for determinism.

## Delegation & Boundaries (what the API does **not** do)

- **No graph writes.** Collection is `LOAD`'s; the API is read-only over `:User`/
  `:FOLLOWS`. `POST /analyze` only triggers `ANLY.run_metrics` (which writes
  computed props, not graph structure).
- **No inline analytics.** Centrality/communities/mutuals/paths/deltas come from
  `ANLY`; the API never runs GDS or analytic Cypher itself beyond the view reads.
- **Freshness is surfaced, not enforced.** If `POST /analyze` has never run,
  computed props are `null`; the API returns them as-is rather than blocking.
- **`POST /analyze`** runs synchronously and returns
  `{computed: true, nodes, relationships, metricsComputedAt}` (on an empty graph,
  `nodes: 0`, `metricsComputedAt: null`). A single concurrent analysis is assumed
  (mirroring ANLY); a busy-lock / 409 is deferred.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| View payload | Data fields, not visual attrs | Pre-compute size/colour | Keep presentation in `WEB`; API stays a data layer. |
| Response scope | Bounded filtered subgraphs | Whole-graph dump | Browsers can't render 100k+ (HLD decision). |
| Verbs | GET reads, POST `/analyze` | All-GET | `/analyze` mutates computed state; POST is honest. |
| Addressing | Username in path, `userId` in payload | userId everywhere | Humans think in usernames; `userId` stays the stable key. |
| `/analyze` execution | Synchronous | Background job | Simplest; revisit when loads are large (deferred). |

## Open Questions & Future Decisions

### Resolved
1. ✅ API delegates analytics to `ANLY` and never writes graph data.
2. ✅ Views are bounded subgraphs shaped as `{nodes, edges, truncated}`; presentation is `WEB`'s.
3. ✅ Unified status policy: missing account/community ⇒ 404; invalid params ⇒ 422; no-path/empty-ranking ⇒ 200.
4. ✅ `limit` clamped to `min(limit, HARD_MAX)`; neighbors selected pagerank-desc then userId; cap-then-edges; `truncated` flag signals capping.

### Deferred
1. **Async `/analyze` + busy-lock** — for large graphs, run as a background job with a status endpoint, and reject concurrent runs with 409. Synchronous and lock-free for now.
2. **Auth / security** — local single-user; no auth. Revisit if ever exposed beyond localhost.
3. **Pagination** beyond `limit` for large rankings.
4. **Path-highlight & richer view composition** (e.g. ego + path overlay) — basic views now.
5. **View-query caching** — recompute per request for now.

## References

- `docs/high-level-design.md` — System Design (serve layer), "render only filtered subgraphs".
- `docs/llds/analysis.md` — the `Analysis` operations wrapped here.
- `docs/llds/graph-store.md` — `:User`/`:FOLLOWS` schema and computed props read by views.
- Spike reference (non-authoritative): `api/app/main.py`, `api/app/neo4j_client.py`.

# Web (WEB)

> Segment prefix: **`WEB`** (EARS IDs `WEB-NNN`). Owns the browser front-end:
> consumes the `API` and renders filtered subgraph views with sigma.js. It owns
> **presentation** (the visual encoding the API deliberately left to it); it does
> not compute analytics or talk to the API or Neo4j directly.

## Context and Design Philosophy

A thin browser client over the `API`. Per the HLD the browser never renders the
whole graph — it renders the **bounded `{nodes, edges, truncated}` views** the API
serves, mapped to visual attributes. The interaction model is *hop-by-hop
exploration*: load an ego network, click a node to re-center, highlight a path.

Guiding principle — **separate pure logic from rendering glue** so the logic is
testable:
- `transform.js` (pure, unit-tested): API JSON → graphology nodes/edges with
  visual attributes; the palette; size/colour functions.
- `api.js` (thin fetch wrappers over `/api/*`, proxied by Vite).
- `main.js` (render/UI glue: sigma init, ForceAtlas2 layout, event handlers).

## Visual Encoding (owned by WEB)

The API sends data fields (`pagerank`, `community`, `isPrivate`); WEB maps them:

- **Size** — `clamp(baseSize + sqrt(max(pagerank, 0)) * scale, baseSize, maxSize)`
  with `baseSize=4`, `scale=20`, `maxSize=30`. `pagerank` is floored at 0 before
  `sqrt`, so `null` / `0` / a stray negative all yield `baseSize` (never `NaN`,
  never unbounded). Keeps the graph legible before `/analyze` has run.
- **Colour** — a fixed 10-colour palette indexed `community % palette.length`.
  `community = 0` is a real palette colour. `null` **or absent** community renders
  a **reserved neutral grey that is outside the modulo palette**, so no real
  community ever lands on grey. With more communities than palette entries, colours
  repeat (collision) — accepted, not disambiguated.
- **Private nodes** — visually distinguished (a distinct border/halo), since they
  are the boundary nodes of interest (and often the central-private targets).
- **Edges** — directed (arrow), thin.

### Transform robustness

`transform.js` is defensive about its input even though the API shouldn't violate
these (it owns its own contract, and graphology throws on bad input):

- **Empty view** (`{nodes:[], edges:[]}`) → an empty graph that renders blank, no error.
- **Dangling edge** (source/target not in the node set) → dropped.
- **Duplicate node ids** → de-duplicated (first wins).
- **Self-loop edge** (`source === target`) → dropped.
- **Missing/empty `label`** → fall back to the node `id`.
- **Missing `truncated`** → defaults to `false` (the API always sends it; defensive).

## Views & Interactions

Every view load **replaces** the rendered graph (clear + rebuild) — never merges.
WEB tracks the *current view* as `{type, key}` (e.g. `ego/<username>`).

- **Ego search** — enter a username → `GET /api/ego/{username}` → render. An
  empty/whitespace username is trimmed and **blocked client-side** (no fetch).
- **Click-to-recenter** — clicking a node loads *its* ego network (replace).
- **Path highlight** — two usernames → `GET /api/path` → show the path list +
  degree-of-separation (or "no path") in a panel, and highlight the path's nodes
  that are present in the current view. A dedicated full-path view is deferred.
- **Community view** — `GET /api/community/{id}` for a clicked node's community.
- **Rankings panel** — `GET /api/central-private` and `GET /api/centrality`
  (metric selector); an empty list renders empty. Each entry is clickable → loads
  that account's ego (a fresh fetch + replace).
- **Recompute** — a button issues `POST /api/analyze`, then reloads the current
  view **if it is an ego view** (keyed by its stable username) so `pagerank`/
  `community` appear. Community views are **not** auto-reloaded (Leiden ids are
  ephemeral — the user reselects); if no view is loaded, it just confirms.

## Bounded Rendering

WEB renders **only** the nodes/edges in the API response — never a full-graph
fetch. The `truncated` indicator is **per-view**: it is set from each loaded view's
flag, so a `true` view shows a clear "view capped" banner and a subsequent
non-truncated load clears it (no stale banner).

## Data Flow

```
user action → api.js fetch (/api/* via Vite proxy → FastAPI)
            → classifyResponse(status) : ok | not_found
            → transform.js (JSON → graphology Graph w/ visual attrs)
            → ForceAtlas2 layout → sigma render
```

**Response & param handling.** `classifyResponse` maps a `404` (unknown account/
community) to a `not_found` UI state — distinct from a `200` empty view — so a 404
body is never rendered. WEB also constrains its *outgoing* params to the API's
contract (metric/direction as dropdowns; numeric inputs bounded `≥1`) so it never
triggers a `422`.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Renderer | sigma.js + graphology | Cytoscape.js, D3 | WebGL scale + the HLD stack; graphology is the data model sigma reads. |
| Module split | pure `transform` vs render glue | one `main.js` | Makes the data→visual logic unit-testable without WebGL/DOM. |
| Encoding owner | WEB maps data→visual | API returns visual attrs | Keeps API a data layer; presentation policy lives here. |
| Navigation | click-to-recenter ego loads | one static graph | Matches bounded-view model; explore the graph hop by hop. |
| Pre-metrics legibility | `null` pagerank → base size, null community → grey | hide unmetered nodes | Graph must be usable before `/analyze` runs. |

## Open Questions & Future Decisions

### Resolved
1. ✅ Render only API-provided bounded views; `truncated` is per-view and cleared on each load.
2. ✅ Visual encoding (size/colour/private) owned by WEB; pure transform is unit-tested.
3. ✅ Size clamped, pagerank floored at 0 (no NaN/unbounded); grey reserved outside the palette; palette collisions accepted.
4. ✅ Transform drops dangling/self-loop edges, de-dups nodes, falls back label→id, empty view renders blank.
5. ✅ View loads replace (never merge); recompute reloads only ego views (stable username), not ephemeral community views.

### Deferred
1. **Temporal-delta visualization** (`/deltas`) — a panel/overlay showing new vs lost follows. Endpoint exists; UI deferred.
2. **Filtering / layout controls** (degree threshold, freeze layout, search-within-view).
3. **Path overlay on the current view** vs. a dedicated path view — basic highlight first.
4. **View export / sharing**; **auth** (local single-user, none).

## References

- `docs/high-level-design.md` — System Design (viz), "render only filtered subgraphs".
- `docs/llds/api.md` — the endpoints + `{nodes, edges, truncated}` shape consumed here.
- Spike reference (non-authoritative): `web/` (Vite + sigma.js).

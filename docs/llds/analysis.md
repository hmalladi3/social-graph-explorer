# Analysis (ANLY)

> Segment prefix: **`ANLY`** (EARS IDs `ANLY-NNN`). Owns graph computation over the
> stored follow graph — centrality, communities, the central-private ranking,
> mutuals/overlap, paths, and temporal deltas. Reads (and writes computed
> properties back) through Neo4j; it does **not** own the HTTP layer (`API`) or
> collection (`LOAD`).

## Context and Design Philosophy

Per the HLD, *storage is separated from compute*: ANLY runs algorithms **on
demand** against the durable graph and, for the expensive global metrics, writes
results back as node properties so later reads are cheap. ANLY is a library of
Python functions over the Neo4j driver; the `API` segment exposes them.

The load-bearing concern unique to this segment is **completeness**: most metrics
are only meaningful over the part of the graph whose edges were actually
collected. ANLY reads LOAD/STORE's `expandComplete` frontier marker and is
explicit, per operation, about which node set it computes over.

## Compute Model — GDS vs. Cypher

Two execution paths, chosen per operation:

- **Pure Cypher** (no plugin): central-private ranking, mutuals/overlap,
  paths/degrees, temporal deltas. These are set/aggregation/traversal queries —
  fast, testable on plain `neo4j:5-community`.
- **GDS** (graph-data-science plugin): PageRank, betweenness, Leiden communities.
  These project an in-memory graph, compute, and write results back as node
  properties. This is the only path that needs the plugin (and RAM for the
  projection); a failed projection never corrupts the stored graph (rerun smaller).

igraph/networkx remain available as a fallback for algorithms GDS lacks, loaded on
demand (HLD stack note) — not used by the operations below.

## Operations

### Centrality & Communities — `run_metrics()` (GDS)

Project `:User`/`:FOLLOWS`, then:
- **PageRank** on the **directed** graph (`pagerank` node property) — influence.
- **Betweenness** (`betweenness`) — brokers/bridges. Computed with GDS **sampling**
  (`samplingSize`, default 1000) so it scales: exact betweenness is O(V·E) and
  won't finish on millions of edges; sampling approximates it in near-linear time,
  and is effectively exact on graphs smaller than the sample.
- **Leiden** on an **undirected** projection (`community`) — clusters. Leiden
  (not Louvain) for partition quality.

Results are written back as node properties and the projection dropped. Re-running
recomputes from current graph state. Computed over the whole stored graph; see
**Completeness** for how to read these on a partially-loaded graph.

- **Empty / trivial graph.** On a graph with no nodes (or a single isolated node /
  fully-disconnected set), `run_metrics` is a defined no-op or writes trivial props
  — it never crashes on an empty GDS projection (guard before projecting).
- **Freshness.** Each run stamps `metricsComputedAt` (epoch ms) **on every node it
  writes** (not a separate graph-level node — avoids adding a label to STORE's
  schema), so a reader can tell whether `pagerank`/`betweenness`/`community` reflect
  the current graph or a pre-load state.
- **Community IDs are per-run ephemeral.** Leiden labels are arbitrary integers
  valid only within the latest run; no node→label stability is guaranteed across
  runs. Consumers must not rely on cross-run ID meaning.
- **Single concurrent run.** `run_metrics` drops any existing same-named GDS
  projection before projecting (idempotent); concurrent `run_metrics` calls are out
  of scope (single-analysis assumption, mirroring STORE's single-writer).

### Central-Private Ranking — `central_private(limit)` (Cypher, completeness-aware)

The headline intel feature: rank **private** target nodes (`isPrivate = true`,
whose own lists are unobserved) by **in-degree from the complete public set**.
Only incoming `FOLLOWS` edges *from sources with `expandComplete = true`* are
counted — truncated/never-expanded sources would bias the ranking. Self-loops
cannot occur (STORE-014). Returns username + in-degree, descending.

- **No complete sources** (fresh/single-seed graph) ⇒ an **empty** ranking, not an
  error.
- `limit` is a positive integer; `limit` exceeding the candidate count returns all
  rows. **Ties in in-degree are broken by `userId`** so the truncated top-`limit`
  is deterministic.

### Mutuals & Overlap — `mutuals(a, b, direction)` (Cypher)

Between two accounts, computed in one of two directions (default *following*):
- **following** — accounts both A and B follow;
- **followers** — accounts that follow both A and B.

If either `a` or `b` is **absent** from the graph ⇒ **`ValueError`** (distinct from
present-but-follows-nobody, which yields `count = 0`).

Returns `{shared: [...], count, overlapCoefficient, jaccard, complete}`:
- `overlapCoefficient = |A∩B| / min(|A|,|B|)`, `jaccard = |A∩B| / |A∪B|`. When a
  denominator is 0 (an empty set), both metrics are **`0.0`** (not null/error).
- **Completeness is direction-dependent:**
  - *following*-direction `complete = A.expandComplete AND B.expandComplete` — we
    pulled both following lists directly, so it can be authoritative.
  - *followers*-direction `complete` is **always `false`** — a node's followers are
    inferred from *other* nodes' expansions, so no per-node flag can certify the set;
    the result is always a lower bound.
- When `complete` is false the coefficients are still returned but must be read as
  lower bounds; `count` is the observed shared count.

### Paths & Degrees — `shortest_path(a, b, max_hops)` (Cypher)

Shortest path between two accounts over the **undirected projection** of
`:FOLLOWS` (edge direction ignored for traversal), bounded by `max_hops`
(default 6). Returns the node sequence and degree of separation.
- `a == b` ⇒ a single-node path `[a]`, degree 0.
- No path within `max_hops` ⇒ empty path, `null` degree — **distinct** from the
  `a == b` case.

### Temporal Deltas — `deltas(since)` (Cypher)

Owns the unfollow inference STORE deferred. `since` is an **epoch-ms** value on
STORE's server clock (the same `timestamp()` basis), interpreted **inclusively**
(`>= since`). The caller must source `since` from that same clock domain (a stored
prior stamp or Neo4j `timestamp()`), not an unsynced wall clock. Between `since`
and now:
- **New follows** — edges with `firstSeen >= since`.
- **Lost follows (inferred unfollows)** — an edge whose `lastSeen < since` **and**
  whose source's `expandedAt >= since` (the source was re-observed but the edge was
  not). The `expandedAt` guard is essential: a stale edge from a source that was
  never re-loaded (`expandedAt` null, or `< since`) is *unknown*, not *lost*, and
  is excluded.
- **New and lost are mutually exclusive** — STORE-019 guarantees
  `lastSeen >= firstSeen`, so a new edge (`firstSeen >= since`) cannot also satisfy
  `lastSeen < since`.

## Completeness & the Expansion Frontier

- **Completeness-sensitive** (must filter on `expandComplete`): central-private
  in-degree, mutuals/overlap coefficients, anything counting a node's edges.
- **Frontier-biased but still useful** (computed over the whole graph, read with a
  caveat): PageRank/betweenness/Leiden — boundary nodes have only inbound edges, so
  centrality skews toward the seed's neighborhood. ANLY surfaces results; it does
  not silently present them as global truth.
- **Direction matters**: in-degree (followers) and out-degree (following) are
  distinct; operations name which they use.

## Inputs Relied On (from STORE / LOAD)

- `expandComplete` (STORE-020 / the loader) — the completeness gate.
- `firstSeen` / `lastSeen` / `expandedAt` (STORE) — temporal-delta basis; ANLY owns
  interpreting "absent edge vs never-expanded" (STORE Deferred #5).
- Directed `:FOLLOWS` with `isPrivate` on nodes — central-private targets
  `isPrivate = true` nodes specifically.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Compute split | GDS for centrality/communities, Cypher for the rest | All-GDS / all-Cypher | Cypher covers the high-value intel features without a plugin and is trivially testable; GDS only where genuinely needed. |
| Central-private node set | In-edges from `expandComplete` sources only | All in-edges | Truncated/unloaded sources bias the ranking the feature exists to produce. |
| Community algorithm | Leiden (undirected) | Louvain | Better partition quality; reference implementation. |
| Metric storage | Write GDS results back as node props | Recompute per request | "Storage separated from compute" — compute once, read cheaply. |
| Overlap metrics | Coefficient + Jaccard, flagged when incomplete | Raw count only | A count is meaningless without set sizes; honesty about partial data. |

## Open Questions & Future Decisions

### Resolved
1. ✅ Central-private counts in-edges only from `expandComplete` sources; targets `isPrivate` nodes; empty when no complete sources; ties broken by `userId`.
2. ✅ Unfollow inference requires the source's `expandedAt >= since`; null/older ⇒ unknown, excluded. New vs lost are mutually exclusive (STORE-019).
3. ✅ Mutuals completeness is direction-dependent: *following* can be complete (both `expandComplete`); *followers* is always a lower bound. Empty-set coefficients ⇒ 0.0; missing account ⇒ ValueError.
4. ✅ `shortest_path` traverses the undirected projection; `a==b` ⇒ `[a]`/degree 0, distinct from no-path.
5. ✅ `run_metrics` no-ops on empty/trivial graphs, stamps `metricsComputedAt`, and Leiden community IDs are per-run ephemeral.

### Deferred
1. **Graph-ML** (node embeddings, link prediction, node similarity via GDS) — the differentiating capabilities the stack was chosen for; a later ANLY extension once the graph is large enough to matter.
2. **Centrality over the complete subgraph** (project only `expandComplete` nodes) vs. whole-graph-with-caveat — revisit if frontier bias proves misleading.
3. **Snapshot-based deltas** — if query-time inference from `firstSeen`/`lastSeen` proves too weak (STORE Deferred #2), introduce materialized snapshots.
4. **Bot/anomaly detection** — out of scope until embeddings exist.

## References

- `docs/high-level-design.md` — Goals, "in-degree ranks private nodes" decision.
- `docs/llds/graph-store.md` — `expandComplete`, timestamps, Boundary Obligations.
- `docs/llds/loader.md` — how `expandComplete` is set.
- Spike reference (non-authoritative): `api/app/analysis.py`.

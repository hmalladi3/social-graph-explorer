# Analysis — EARS Specs

Segment: **`ANLY`** (see `docs/llds/analysis.md`). Computation over the stored
follow graph. "complete source" = a `:User` with `expandComplete = true`;
timestamps are epoch ms on STORE's server clock.

## Centrality & Communities (GDS)

- [ ] **ANLY-001**: When `run_metrics` is invoked, the system shall compute PageRank on the directed graph, betweenness (with bounded GDS `samplingSize` so it scales to large graphs), and Leiden communities on an undirected projection, and write them back as node properties (`pagerank`, `betweenness`, `community`).
- [ ] **ANLY-002**: When `run_metrics` completes, the system shall record `metricsComputedAt` (epoch ms) on every node it writes, so a reader can distinguish current metrics from pre-load/stale ones.
- [ ] **ANLY-003**: When `run_metrics` is invoked on an empty or trivial (single-node / fully-disconnected) graph, the system shall complete without error.

## Central-Private Ranking (Cypher)

- [ ] **ANLY-004**: When `central_private` is invoked, the system shall rank `isPrivate = true` nodes by the count of incoming `FOLLOWS` edges whose source has `expandComplete = true`, in descending order.
- [ ] **ANLY-005**: When `central_private` ranks nodes, the system shall break in-degree ties by `userId` so the truncated top-`limit` is deterministic.
- [ ] **ANLY-006**: If no `expandComplete` source nodes exist, then `central_private` shall return an empty ranking (not an error).
- [ ] **ANLY-007**: `central_private`'s `limit` shall be a positive integer (raising if less than 1); a `limit` exceeding the candidate count shall return all candidates.

## Mutuals & Overlap (Cypher)

- [ ] **ANLY-008**: When `mutuals` is invoked with `direction=following` (the default direction), the system shall return the set of accounts both A and B follow, with its count, overlap coefficient (`|A∩B|/min(|A|,|B|)`), and Jaccard (`|A∩B|/|A∪B|`).
- [ ] **ANLY-009**: When `mutuals` is invoked with `direction=followers`, the system shall return the set of accounts that follow both A and B, with count and the same coefficients.
- [ ] **ANLY-010**: `mutuals` shall set `complete=true` only for `direction=following` when both A and B have `expandComplete=true`; for `direction=followers` `complete` shall always be `false` (a node's followers are inferred from other nodes' expansions).
- [ ] **ANLY-011**: When a `mutuals` set-size denominator is zero, the system shall return overlap coefficient and Jaccard as `0.0`.
- [ ] **ANLY-012**: If either account passed to `mutuals` is absent from the graph, then the system shall raise `ValueError` (distinct from a present account with no follows, which yields `count=0`).

## Paths & Degrees (Cypher)

- [ ] **ANLY-013**: When `shortest_path(a, b, max_hops)` is invoked, the system shall return the shortest path over the **undirected projection** of `:FOLLOWS` within `max_hops`, as a node sequence with its degree of separation.
- [ ] **ANLY-014**: When `shortest_path` is invoked with `a == b`, the system shall return a single-node path `[a]` with degree 0.
- [ ] **ANLY-015**: If no path exists within `max_hops`, then `shortest_path` shall return an empty path with a `null` degree, distinct from the `a == b` case.

## Temporal Deltas (Cypher)

- [ ] **ANLY-016**: When `deltas(since)` is invoked, the system shall report every `FOLLOWS` edge with `firstSeen >= since` as a new follow (`since` is epoch ms, inclusive).
- [ ] **ANLY-017**: When `deltas(since)` is invoked, the system shall report as a lost follow each `FOLLOWS` edge whose `lastSeen < since` and whose source's `expandedAt >= since`.
- [ ] **ANLY-018**: When `deltas(since)` evaluates a lost-follow candidate whose source's `expandedAt` is null or `< since`, the system shall exclude it as unknown (not lost).

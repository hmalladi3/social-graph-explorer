# Loader (LOAD)

> Segment prefix: **`LOAD`** (EARS IDs `LOAD-NNN`). Ingests a public directed
> edge-list dataset into the `STORE` schema. Replaces what would otherwise be a
> live data-collection component — this project consumes existing public datasets,
> not scraped data.

## Context and Design Philosophy

The loader is the only dataset-specific piece of the system. It streams a
whitespace-separated edge list (the SNAP convention: one `src dst` pair per line,
`#` comments) and writes it into the graph through the `STORE` interface, honoring
STORE's caller obligations. The dataset is treated as **one complete snapshot**, so
every loaded node is marked `expandComplete = true`.

Guiding principles:
- **Streaming, constant memory.** Read line by line and batch — a multi-million-edge
  file never needs to fit in memory.
- **Honor STORE's contract.** Upsert endpoint nodes before their edges; rely on
  `MERGE` idempotency so re-loading converges.
- **Dataset-agnostic.** Any directed edge list works; node ids are opaque strings.

## Ingestion

`ingest(store, edges_path, *, batch_size=50000, limit=None)`:

1. `ensure_schema()`.
2. Stream the file; skip blank lines and `#` comments; take the first two
   whitespace-separated tokens of each line as `src`, `dst`.
3. For each newly-seen endpoint id, buffer a node `{userId: id, username: id,
   isPrivate: false}` (the dataset is public; ids double as labels). Buffer the
   `(src, dst)` edge.
4. Every `batch_size` edges, flush: `upsert_accounts(node_buffer)` **then**
   `upsert_edges(edge_buffer)` (endpoints before edges — STORE obligation).
5. After the final flush, bulk-mark every loaded node `expandComplete = true`,
   `expandedAt = now` (complete snapshot).
6. `--limit` caps edges ingested (for quick sampling of a huge file).

Returns `{edges, nodes}` counts.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| File handling | Stream line-by-line + batch | Read whole file | Constant memory over multi-GB edge lists. |
| Node identity | id string doubles as `username` | synthesize labels | Datasets are anonymized ids; keeps the loader generic. |
| Completeness | Mark all nodes complete after load | leave null | A static dataset is a complete snapshot; lets completeness-sensitive analysis run. |
| Idempotency | Lean on STORE `MERGE` | truncate-and-reload | Re-loading a newer snapshot converges and lets analysis diff via `lastSeen`. |
| Direction | Each line is a directed `src → dst` follow | undirected | Preserves in/out-degree asymmetry (core signal). |

## Open Questions & Future Decisions

### Resolved
1. ✅ Stream + batch; mark the snapshot complete; honor STORE's endpoint-before-edge order.

### Deferred
1. **Profile enrichment** — datasets that ship node attributes (e.g. SNAP feature files) could populate `fullName`/`isPrivate`; currently ids only.
2. **Undirected datasets** — a flag to mirror each edge for undirected graphs.
3. **Parallel/bulk import** — `neo4j-admin import` for very large graphs instead of transactional batches.

## References

- `docs/llds/graph-store.md` — the `STORE` interface and Boundary Obligations honored here.
- `docs/high-level-design.md` — Data Source.
- SNAP datasets — https://snap.stanford.edu/data/

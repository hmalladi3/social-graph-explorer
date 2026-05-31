# Loader — EARS Specs

Segment: **`LOAD`** (see `docs/llds/loader.md`). Ingests a directed edge-list
dataset into the `STORE` schema.

- [ ] **LOAD-001**: When ingesting, the loader shall read a whitespace-separated edge list, skipping blank lines and `#` comment lines, and take the first two tokens of each remaining line as a directed `src → dst` pair.
- [ ] **LOAD-002**: When ingesting, the loader shall upsert a `:User` node for every endpoint id (its id doubling as `username`) before upserting that node's edges (honoring STORE's endpoints-before-edges obligation).
- [ ] **LOAD-003**: For each input line, the loader shall create a directed `(:User)-[:FOLLOWS]->(:User)` edge from `src` to `dst`.
- [ ] **LOAD-004**: After loading, the loader shall mark every loaded node `expandComplete = true` (the dataset is treated as one complete snapshot).
- [ ] **LOAD-005**: The loader shall flush writes in batches of a configurable size, loading the entire file regardless of batch size.
- [ ] **LOAD-006**: When a `limit` is given, the loader shall ingest at most that many edges (for sampling a large file).
- [ ] **LOAD-007**: Re-ingesting the same dataset shall converge (no duplicate nodes or edges), via STORE's `MERGE` idempotency.

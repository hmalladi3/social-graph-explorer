# Graph Store — EARS Specs

Segment: **`STORE`** (see `docs/llds/graph-store.md`). Covers the on-disk
property-graph schema and write path only. "Batch timestamp" throughout means the
single server-side `timestamp()` taken once per store operation (STORE-018).

## Identity & Schema

- [ ] **STORE-001**: The system shall key every `:User` node on the dataset numeric `userId` as a unique identifier, never on username.
- [ ] **STORE-002**: When `ensure_schema` is invoked, the system shall create the `userId` uniqueness constraint and the `username` index if absent, and shall be safe to invoke repeatedly (idempotent).

## Account Upsert

- [ ] **STORE-003**: When upserting an account, the system shall `MERGE` on `userId` so that repeated upserts of the same account do not create duplicate nodes.
- [ ] **STORE-004**: When an account node is first created, the system shall set its `firstSeen` to the batch timestamp and shall never modify `firstSeen` thereafter.
- [ ] **STORE-005**: When upserting an account, the system shall set the node's `lastSeen` to the greater of its existing `lastSeen` and the batch timestamp.
- [ ] **STORE-006**: When upserting an account, the system shall overwrite a stored profile field only with a present (non-null, non-empty) value, preserving previously populated fields against sparser later observations. For the nullable booleans `isPrivate`/`isVerified`, `null` denotes unobserved and shall be shielded — a `null` shall never overwrite a stored bool.
- [ ] **STORE-007**: If the same `userId` appears more than once within a single account-upsert batch, then the system shall apply last-write-wins for that node.
- [ ] **STORE-008**: When an account-upsert batch is empty, the system shall perform no write and complete successfully (no-op).
- [ ] **STORE-009**: When upserting accounts, the system shall not modify any node's `expandedAt`.

## Edge Upsert

- [ ] **STORE-010**: When upserting a follow edge, the system shall `MERGE` a directed `(:User)-[:FOLLOWS]->(:User)` relationship keyed by the endpoint `userId`s so that repeated upserts do not duplicate the edge.
- [ ] **STORE-011**: When upserting follow edges, the system shall resolve both endpoints with `MATCH` (not `MERGE`); if an endpoint node does not exist, then the system shall drop that edge row and log it rather than create a partial node.
- [ ] **STORE-012**: When a follow edge is first created, the system shall set its `firstSeen` to the batch timestamp and shall never modify `firstSeen` thereafter.
- [ ] **STORE-013**: When upserting a follow edge, the system shall set its `lastSeen` to the greater of its existing `lastSeen` and the batch timestamp.
- [ ] **STORE-014**: If a follow-edge row has `src` equal to `dst` (self-loop), then the system shall skip it.
- [ ] **STORE-015**: When an edge-upsert batch is empty, the system shall perform no write and complete successfully (no-op).

## Expansion Frontier

- [ ] **STORE-016**: When `mark_expanded` is invoked for an existing node, the system shall set that node's `expandedAt` to the current batch timestamp, overwriting any previous value.
- [ ] **STORE-017**: If `mark_expanded` is invoked for a `userId` with no existing node, then the system shall raise an error rather than create a node.
- [ ] **STORE-020**: When `mark_expanded(userId, complete)` is invoked, the system shall set the node's `expandComplete` to `complete` — `false` indicating the node's edge set was only partially loaded — so that completeness-sensitive analysis can exclude partially-expanded nodes.

## Cross-Cutting Invariants

- [ ] **STORE-018**: All `firstSeen`, `lastSeen`, and `expandedAt` values written within a single store operation shall derive from one server-side timestamp.
- [ ] **STORE-019**: For every node and edge, the system shall maintain `lastSeen >= firstSeen`.

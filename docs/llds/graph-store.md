# Graph Data Model & Store

> Segment prefix: **`STORE`** (EARS IDs `STORE-NNN`). Owns the on-disk property
> graph and its write path. Does **not** own collection (`LOAD`), analysis, API,
> or visualization — those are separate segments that read/write through here.

## Context and Design Philosophy

This component is the durable source of truth: the follow graph on disk, plus the
write primitives every other segment depends on. Per the HLD's "storage separated
from compute" decision, it persists and grows incrementally and exposes nothing
about *analysis* — algorithms run elsewhere against in-memory projections.

Guiding principles:

- **Idempotent.** Re-loading the same account must converge, never duplicate.
- **Identity is stable.** Keyed on the dataset's numeric node id, never username.
- **Observation is timestamped.** Every node and edge records when it was first
  and last seen, so later segments can infer change (e.g. unfollows) without an
  explicit delete event.
- **Completeness is explicit.** A node we've *expanded* (pulled its edges) is
  distinguished from one merely *observed* as someone else's neighbor — otherwise
  in-degree and centrality are silently biased by load frontier.

## Graph Schema

**Node — `:User`**

| Property | Type | Source | Notes |
|---|---|---|---|
| `userId` | string | source id | Primary key. Unique constraint. |
| `username` | string | profile | Mutable; overwritten on each observation. |
| `fullName` | string | profile | |
| `isPrivate` | bool \| null | profile | **Nullable**: `null` = unobserved (e.g. a partial record); a real bool only from a full-profile fetch. Drives expandability (private ⇒ boundary node). |
| `isVerified` | bool \| null | profile | **Nullable**: `null` = unobserved. |
| `followerCount` | int | profile | Captured even when followers are unenumerable. |
| `followingCount` | int | profile | |
| `firstSeen` | epoch ms | write time | Set once on create. |
| `lastSeen` | epoch ms | write time | Updated every observation. |
| `expandedAt` | epoch ms \| null | load | Null until this node's own edges were pulled; overwritten with the latest expansion *attempt* time on re-expansion. |
| `expandComplete` | bool | load | True when the node's full edge set was loaded (vs. a partial observation). Analysis ranks/centrality use only complete nodes. |

**Relationship — `(:User)-[:FOLLOWS]->(:User)`** (directed; asymmetry is signal)

| Property | Type | Notes |
|---|---|---|
| `firstSeen` | epoch ms | Set once on create. |
| `lastSeen` | epoch ms | Updated each time the edge is re-observed. |

Single edge type for now. Engagement edges (likes/comments) are a **future
segment**, not this one.

> The **analysis segment (`ANLY`)** writes additional computed properties onto
> `:User` — `pagerank`, `betweenness`, `community`, `metricsComputedAt` — per the
> HLD's "write results back as node properties" decision. They are not part of this
> segment's write path, and `upsert_accounts` never touches them (it sets only the
> profile fields above).

## Node Lifecycle: Observed vs Expanded

A node enters the graph in one of two ways, and the distinction is load-bearing:

- **Observed** — appeared only as an endpoint of another node's edges. We know it
  exists and have its basic fields, but not its own out-edges. `expandedAt` null.
- **Expanded** — its own edges were loaded. `expandedAt` set, and `expandComplete`
  true *only* if its full edge set was loaded (vs. a partial observation). A partial
  node is excluded from completeness-sensitive metrics (in-degree ranking, centrality).

Private accounts are *always* boundary nodes: observable, never expandable. They
are not a separate label — `isPrivate = true` is the marker, and analysis ranks
them by in-degree over the *complete* public set.

Why this matters: any metric computed "over the public set" must be read relative
to the expansion frontier *and* completeness. This LLD only *records* `expandedAt`
and `expandComplete`; interpreting them is the analysis segment's job.

## Temporal / Delta Model

No explicit unfollow events. Instead: each load bumps `lastSeen` on every node
and edge it re-observes. A follow edge present in an earlier load whose `lastSeen`
fails to advance after a re-expansion of its source is an **inferred unfollow**.
This keeps writes append/update-only and avoids a separate snapshot table; the
cost is that delta detection is a *query-time* interpretation (owned by analysis),
and requires knowing a source was actually re-expanded (hence `expandedAt`).

## Store Interface

The write path other segments call. Connection lifecycle (driver open/close) is
owned here; callers pass a configured store.

| Method | Contract |
|---|---|
| `ensure_schema()` | Idempotent. Creates the `userId` unique constraint and `username` index. Safe to call on every startup. |
| `upsert_accounts(accounts)` | Batch `MERGE` on `userId`. **Null-coalescing**: a populated field is never overwritten with null/empty (a sparse partial record cannot clobber a full profile). `firstSeen` set on create only; `lastSeen = max(old, new)`. Does **not** touch `expandedAt`. Empty batch is a defined no-op. Duplicate `userId` within one batch is last-write-wins. |
| `upsert_edges(edges)` | Batch over `(src)-[:FOLLOWS]->(dst)` by `userId`, endpoints resolved with `MATCH` (not `MERGE`): a row whose endpoint is absent is **dropped and logged**, never half-created. `MERGE`s the edge; `firstSeen` on create only, `lastSeen = max(old, new)`. Self-loops (`src == dst`) are skipped. Empty batch is a no-op. |
| `mark_expanded(userId, complete)` | `MATCH`es the node and sets `expandedAt` to the current batch time (overwritten on re-expansion) and `expandComplete` to `complete` (true when the node's full edge set was loaded). Errors loudly if the node does not exist — you cannot expand what you never upserted. |

Writes are batched via `UNWIND` for throughput. Each method is a single
transaction per batch (partial-batch failure rolls back that batch, not the load).

## Invariants & Write Contracts

- **One clock per batch.** All `firstSeen`/`lastSeen`/`expandedAt` values written
  in a single `upsert_*` / `mark_expanded` call use one server-side `timestamp()`
  — never a client clock or per-row time.
- **Monotonic observation.** `lastSeen` never decreases (`max(old, new)`), so
  out-of-order batches or clock skew cannot move it backward. `lastSeen >=
  firstSeen` holds for every node and edge.
- **Set-once creation stamps.** `firstSeen` (node and edge) is written only on
  create and never mutated thereafter.
- **No null clobber.** A populated profile field survives a later, sparser
  observation; only present values overwrite. For the nullable booleans
  (`isPrivate`/`isVerified`), `null` means *unobserved* and is shielded — a
  neighbor sighting must pass `null`, never a defaulted `false`, so a known
  `isPrivate = true` cannot be clobbered by a partial record lacking the field.
- **Single writer.** Exactly one loader writes at a time. The `userId` unique
  constraint guards identity; concurrent-writer contention is out of scope here.
- **Caller ordering.** The correct sequence is upsert accounts → upsert edges →
  `mark_expanded`. Enforced by caller discipline (single-writer loader), not by
  the store; a violation surfaces as a dropped edge row or a `mark_expanded`
  error, never silent corruption.

## Boundary Obligations on Callers (the loader, `LOAD`)

These constraints are enforced by the loader, not the store, but the store's
correctness (and the analysis segment's unfollow inference) depends on them.
Recorded here at the boundary and honored by the loader (see `docs/llds/loader.md`).

- **Upsert endpoints before edges.** The loader must `upsert_accounts` every
  endpoint before `upsert_edges`. STORE-011 only drops and logs orphan edge rows —
  it will not rescue out-of-order writes.
- **Pass `null` for unobserved booleans.** A partial record must send
  `isPrivate`/`isVerified` as `null`, never a defaulted `false` (see STORE-006).
- **Re-load writes only currently-observed edges.** On re-loading a source, the
  loader writes only the edges present in *this* snapshot and never re-asserts or
  deletes unobserved ones — so stale edges keep their old `lastSeen` and the
  analysis segment can diff snapshots. No edge deletion in this design.
- **Set `complete` honestly.** `mark_expanded(userId, complete=false)` whenever only
  part of a node's edge set was loaded.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Node primary key | IG numeric `userId` | username | Usernames change; pk is stable. Username kept as a mutable property. |
| Write semantics | `MERGE` upsert | `CREATE` | Re-loads must converge idempotently. |
| Temporal model | `firstSeen`/`lastSeen` on nodes+edges | Append-only snapshot rows per load | Far lighter; supports unfollow inference. Trade-off: deltas are query-time, not materialized. |
| Edge types | Single `:FOLLOWS` | Typed edges incl. engagement now | Keep this segment minimal; engagement is a separate future segment. |
| Edge direction | Directed | Undirected | Follow asymmetry (in- vs out-degree) is core signal. |
| Load-completeness tracking | `expandedAt` on node | Infer from edge presence | Explicit frontier marker; avoids biased centrality over partially-loaded graph. |
| Endpoint creation on edge write | Require nodes to pre-exist | `MERGE` endpoints inside edge write | Forces callers to upsert accounts (with full props) first; avoids half-populated nodes. |

## Open Questions & Future Decisions

### Resolved
1. ✅ Key on `userId`, not username — usernames mutate.
2. ✅ `expandedAt` distinguishes expansion frontier from mere observation; overwritten with latest expansion time (add `firstExpandedAt` only if later needed).
3. ✅ Upserts are null-coalescing; one server clock per batch; `lastSeen` monotonic with `lastSeen >= firstSeen`.
4. ✅ Self-loops skipped; single-writer assumed; write ordering is caller-enforced.
5. ✅ Truncated expansion is tracked via `expandComplete` (Phase 4-A): `expandedAt` = attempted, `expandComplete` = full lists retrieved. Analysis uses complete nodes only.
6. ✅ `isPrivate`/`isVerified` are nullable; `null` = unobserved, shielded by null-coalescing (Phase 4-B).
7. ✅ Cleared text fields are unobservable (Phase 4-E): null-coalescing keeps the last populated value rather than distinguishing "cleared" from "absent in this observation". Accepted trade-off — prefer stale-but-populated over data loss.

### Deferred
1. Should re-expansion that finds a previously-seen edge *missing* hard-delete the edge, or only let `lastSeen` go stale? (Leaning stale-only; delta algorithm lives in analysis.)
2. Snapshot granularity if query-time delta inference proves too weak for the temporal-delta goal — may need periodic materialized snapshots after all.
3. Multi-graph / multiple disjoint scenes in one DB — currently one global graph (HLD non-goal: single operator). Revisit only if needed.
4. Retention / pruning of stale boundary nodes that were observed once and never reconfirmed.
5. Distinguishing "edge absent" from "source never expanded" is the interpretation of the `expandedAt` frontier — **owned by the analysis segment**, not the store.

## References

- `docs/high-level-design.md` — System Design, "in-degree ranks private nodes" decision.
- Spike reference (non-authoritative): `loader/loader/graph_store.py`.

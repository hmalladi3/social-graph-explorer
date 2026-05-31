"""Neo4j write path for the follow graph — the STORE segment.

See docs/llds/graph-store.md and docs/specs/graph-store.md. This module owns the
on-disk property graph (`:User` nodes, `:FOLLOWS` directed edges) and nothing
else — no crawling, no analysis. Single-writer; idempotent upserts; one
server-side clock per batch.
"""
from __future__ import annotations

import logging

from neo4j import GraphDatabase

log = logging.getLogger(__name__)


# Null-coalescing write: timestamp() is constant within a statement, so every
# row in one batch shares a single server clock (STORE-018). Strings treat
# null/'' as absent; bools and counts treat null as absent (0 is a real count).
_UPSERT_ACCOUNTS = """
UNWIND $rows AS row
MERGE (u:User {userId: row.userId})
  ON CREATE SET u.firstSeen = timestamp()
SET u.lastSeen = CASE WHEN u.lastSeen IS NULL OR timestamp() > u.lastSeen
                      THEN timestamp() ELSE u.lastSeen END,
    u.username  = CASE WHEN row.username IS NULL OR row.username = '' THEN u.username ELSE row.username END,
    u.fullName  = CASE WHEN row.fullName IS NULL OR row.fullName = '' THEN u.fullName ELSE row.fullName END,
    u.isPrivate = coalesce(row.isPrivate, u.isPrivate),
    u.isVerified = coalesce(row.isVerified, u.isVerified),
    u.followerCount = coalesce(row.followerCount, u.followerCount),
    u.followingCount = coalesce(row.followingCount, u.followingCount)
"""

# Endpoints resolved with OPTIONAL MATCH (never MERGE): a row whose endpoint is
# absent does nothing and is returned in `dropped` for logging. The unit
# subquery only fires when both endpoints exist.
_UPSERT_EDGES = """
UNWIND $rows AS row
OPTIONAL MATCH (a:User {userId: row.src})
OPTIONAL MATCH (b:User {userId: row.dst})
CALL {
  WITH a, b
  WITH a, b WHERE a IS NOT NULL AND b IS NOT NULL
  MERGE (a)-[r:FOLLOWS]->(b)
    ON CREATE SET r.firstSeen = timestamp()
  SET r.lastSeen = CASE WHEN r.lastSeen IS NULL OR timestamp() > r.lastSeen
                        THEN timestamp() ELSE r.lastSeen END
}
WITH row, a, b WHERE a IS NULL OR b IS NULL
RETURN collect(row) AS dropped
"""

_MARK_EXPANDED = """
MATCH (u:User {userId: $id})
SET u.expandedAt = timestamp(), u.expandComplete = $complete
RETURN u.userId AS id
"""


class GraphStore:
    def __init__(self, uri: str, user: str, password: str):
        self.driver = GraphDatabase.driver(uri, auth=(user, password))

    def close(self) -> None:
        self.driver.close()

    # @spec STORE-001, STORE-002
    def ensure_schema(self) -> None:
        with self.driver.session() as s:
            s.run(
                "CREATE CONSTRAINT user_id IF NOT EXISTS "
                "FOR (u:User) REQUIRE u.userId IS UNIQUE"
            )
            s.run(
                "CREATE INDEX user_username IF NOT EXISTS "
                "FOR (u:User) ON (u.username)"
            )

    # @spec STORE-003, STORE-004, STORE-005, STORE-006, STORE-007, STORE-008, STORE-009, STORE-018, STORE-019
    def upsert_accounts(self, accounts: list[dict]) -> None:
        """Upsert `:User` nodes. Each dict needs `userId`; other fields optional.
        Null/empty values never clobber populated ones; `expandedAt`/`expandComplete`
        are untouched."""
        if not accounts:
            return  # STORE-008: empty batch is a defined no-op
        with self.driver.session() as s:
            s.run(_UPSERT_ACCOUNTS, rows=accounts)

    # @spec STORE-010, STORE-011, STORE-012, STORE-013, STORE-014, STORE-015, STORE-018, STORE-019
    def upsert_edges(self, edges: list[tuple[str, str]]) -> None:
        """Upsert directed `(:User)-[:FOLLOWS]->(:User)` edges. Self-loops are
        skipped; rows whose endpoints don't already exist are dropped and logged."""
        rows = [{"src": s, "dst": d} for s, d in edges if s != d]  # STORE-014
        if not rows:
            return  # STORE-015: empty (or all-self-loop) batch is a no-op
        with self.driver.session() as sess:
            rec = sess.run(_UPSERT_EDGES, rows=rows).single()
        dropped = rec["dropped"] if rec else []
        if dropped:  # STORE-011
            log.warning(
                "dropped %d follow edge(s) with missing endpoint(s): %s",
                len(dropped),
                [(r["src"], r["dst"]) for r in dropped],
            )

    # @spec STORE-016, STORE-017, STORE-020
    def mark_expanded(self, user_id: str, complete: bool) -> None:
        """Record that `user_id`'s edges were pulled. `complete=False` when the
        per-account cap truncated the lists. Raises ValueError if the node is absent."""
        with self.driver.session() as s:
            rec = s.run(_MARK_EXPANDED, id=user_id, complete=complete).single()
        if rec is None:  # STORE-017
            raise ValueError(f"mark_expanded: no :User with userId {user_id!r}")

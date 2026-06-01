"""Analysis over the stored follow graph — the ANLY segment.

See docs/llds/analysis.md and docs/specs/analysis.md. Pure-Cypher analytics plus
GDS-backed centrality/communities. An `Analysis` is constructed with a Neo4j
driver; the API segment wraps these operations as endpoints.
"""
from __future__ import annotations

_GDS = "ig"        # directed projection (PageRank, betweenness)
_GDS_U = "ig_u"    # undirected projection (Leiden)


class Analysis:
    def __init__(self, driver):
        self.driver = driver

    def _q(self, cypher: str, **params) -> list[dict]:
        with self.driver.session() as s:
            return [r.data() for r in s.run(cypher, **params)]

    # @spec ANLY-001, ANLY-002, ANLY-003
    def run_metrics(self, betweenness_sampling: int = 1000) -> None:
        n = self._q("MATCH (u:User) RETURN count(u) AS n")[0]["n"]
        if n == 0:
            return  # empty graph — nothing to compute
        rels = self._q("MATCH ()-[r:FOLLOWS]->() RETURN count(r) AS m")[0]["m"]
        if rels == 0:
            # no edges: trivial metrics, no GDS projection (which would fail)
            self._q(
                "MATCH (u:User) SET u.pagerank = 1.0, u.betweenness = 0.0, "
                "u.community = id(u), u.metricsComputedAt = timestamp()"
            )
            return

        # Single concurrent run: drop stale projections first (idempotent).
        self._q("CALL gds.graph.drop($g, false) YIELD graphName", g=_GDS)
        self._q("CALL gds.graph.project($g, 'User', 'FOLLOWS') YIELD nodeCount", g=_GDS)
        self._q("CALL gds.pageRank.write($g, {writeProperty:'pagerank'}) YIELD nodePropertiesWritten", g=_GDS)
        # Sampled betweenness (samplingSize source nodes) — exact betweenness is
        # O(V*E) and won't scale; sampling approximates it in near-linear time.
        # On graphs smaller than the sample it is effectively exact.
        self._q(
            "CALL gds.betweenness.write($g, {writeProperty:'betweenness', samplingSize: $s}) "
            "YIELD nodePropertiesWritten",
            g=_GDS, s=betweenness_sampling,
        )
        self._q("CALL gds.graph.drop($g, false) YIELD graphName", g=_GDS)

        self._q("CALL gds.graph.drop($g, false) YIELD graphName", g=_GDS_U)
        self._q(
            "CALL gds.graph.project($g, 'User', {FOLLOWS:{orientation:'UNDIRECTED'}}) YIELD nodeCount",
            g=_GDS_U,
        )
        self._q("CALL gds.leiden.write($g, {writeProperty:'community'}) YIELD nodePropertiesWritten", g=_GDS_U)
        self._q("CALL gds.graph.drop($g, false) YIELD graphName", g=_GDS_U)

        self._q("MATCH (u:User) SET u.metricsComputedAt = timestamp()")  # freshness stamp

    # @spec ANLY-004, ANLY-005, ANLY-006, ANLY-007
    def central_private(self, limit: int = 50) -> list[dict]:
        if limit < 1:
            raise ValueError("limit must be a positive integer")
        return self._q(
            "MATCH (u:User {isPrivate: true})<-[:FOLLOWS]-(s:User {expandComplete: true}) "
            "WITH u, count(s) AS inDegree "
            "RETURN u.username AS username, inDegree "
            "ORDER BY inDegree DESC, u.userId ASC "  # deterministic tie-break
            "LIMIT $limit",
            limit=limit,
        )

    # @spec ANLY-008, ANLY-009, ANLY-010, ANLY-011, ANLY-012
    def mutuals(self, a: str, b: str, direction: str = "following") -> dict:
        present = self._q(
            "MATCH (u:User) WHERE u.userId IN [$a, $b] RETURN collect(u.userId) AS ids",
            a=a, b=b,
        )[0]["ids"]
        if a not in present or b not in present:
            raise ValueError(f"mutuals: account(s) not in graph: {a!r}, {b!r}")

        if direction == "following":
            qa = "MATCH (:User {userId:$id})-[:FOLLOWS]->(t) RETURN collect(DISTINCT t.userId) AS s"
        else:  # followers
            qa = "MATCH (t)-[:FOLLOWS]->(:User {userId:$id}) RETURN collect(DISTINCT t.userId) AS s"
        A = set(self._q(qa, id=a)[0]["s"])
        B = set(self._q(qa, id=b)[0]["s"])

        shared = A & B
        union = A | B
        count = len(shared)
        overlap = count / min(len(A), len(B)) if A and B else 0.0
        jaccard = count / len(union) if union else 0.0
        # Followers-overlap is inferred from other nodes' expansions -> never authoritative.
        complete = (
            direction == "following"
            and self._expand_complete(a)
            and self._expand_complete(b)
        )
        return {
            "shared": sorted(shared),
            "count": count,
            "overlapCoefficient": overlap,
            "jaccard": jaccard,
            "complete": complete,
        }

    def _expand_complete(self, uid: str) -> bool:
        r = self._q("MATCH (u:User {userId:$id}) RETURN u.expandComplete = true AS c", id=uid)
        return bool(r and r[0]["c"])

    # @spec ANLY-013, ANLY-014, ANLY-015
    def shortest_path(self, a: str, b: str, max_hops: int = 6) -> dict:
        if a == b:
            return {"path": [a], "degrees": 0}
        rows = self._q(
            "MATCH (x:User {userId:$a}), (y:User {userId:$b}) "
            f"MATCH p = shortestPath((x)-[:FOLLOWS*..{int(max_hops)}]-(y)) "
            "RETURN [n IN nodes(p) | n.userId] AS path, length(p) AS degrees",
            a=a, b=b,
        )
        if rows:
            return {"path": rows[0]["path"], "degrees": rows[0]["degrees"]}
        return {"path": [], "degrees": None}

    # @spec ANLY-016, ANLY-017, ANLY-018
    def deltas(self, since: int) -> dict:
        new = self._q(
            "MATCH (a:User)-[r:FOLLOWS]->(b:User) WHERE r.firstSeen >= $since "
            "RETURN a.userId AS source, b.userId AS target",
            since=since,
        )
        # Lost: edge not re-observed (lastSeen < since) but its source WAS re-expanded
        # past `since` (expandedAt >= since). Null/older expandedAt -> unknown, excluded.
        lost = self._q(
            "MATCH (a:User)-[r:FOLLOWS]->(b:User) "
            "WHERE r.lastSeen < $since AND a.expandedAt >= $since "
            "RETURN a.userId AS source, b.userId AS target",
            since=since,
        )
        return {"new": new, "lost": lost}

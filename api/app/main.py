"""FastAPI HTTP layer — the API segment. See docs/llds/api.md and docs/specs/api.md.

`create_app(driver, hard_max)` is a factory so it can be wired to a test container
or, via `--factory`, to an env-configured driver in production. The API delegates
analytics to `Analysis` and serves bounded subgraph views; it never writes graph
structure.
"""
from __future__ import annotations

import os
from enum import Enum

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from neo4j import GraphDatabase

from .analysis import Analysis

HARD_MAX_DEFAULT = 1000


class Metric(str, Enum):
    pagerank = "pagerank"
    betweenness = "betweenness"


class Direction(str, Enum):
    following = "following"
    followers = "followers"


# @spec API-013, API-014, API-015
def create_app(driver=None, hard_max: int = HARD_MAX_DEFAULT) -> FastAPI:
    if driver is None:
        driver = GraphDatabase.driver(
            os.environ["NEO4J_URI"],
            auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"]),
        )
    anly = Analysis(driver)
    app = FastAPI(title="Social Graph Explorer API")
    app.add_middleware(
        CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
    )

    def q(cypher: str, **params) -> list[dict]:
        with driver.session() as s:
            return [r.data() for r in s.run(cypher, **params)]

    # @spec API-016
    def resolve(username: str):
        """username -> lowest-userId node id (deterministic), or None if absent."""
        rows = q(
            "MATCH (u:User {username:$u}) RETURN u.userId AS id ORDER BY u.userId ASC LIMIT 1",
            u=username,
        )
        return rows[0]["id"] if rows else None

    def subgraph(node_ids: list[str], truncated: bool) -> dict:
        nodes = q(
            "MATCH (u:User) WHERE u.userId IN $ids "
            "RETURN u.userId AS id, u.username AS label, u.isPrivate AS isPrivate, "
            "u.pagerank AS pagerank, u.community AS community",
            ids=node_ids,
        )
        edges = q(
            "MATCH (a:User)-[:FOLLOWS]->(b:User) "
            "WHERE a.userId IN $ids AND b.userId IN $ids "
            "RETURN a.userId AS source, b.userId AS target",
            ids=node_ids,
        )
        return {"nodes": nodes, "edges": edges, "truncated": truncated}

    # @spec API-001
    @app.get("/health")
    def health():
        users = q("MATCH (u:User) RETURN count(u) AS c")[0]["c"]
        follows = q("MATCH ()-[r:FOLLOWS]->() RETURN count(r) AS c")[0]["c"]
        return {"ok": True, "users": users, "follows": follows}

    # @spec API-002, API-003, API-004, API-006, API-016
    @app.get("/ego/{username}")
    def ego(username: str, limit: int = Query(300, ge=1)):
        center = resolve(username)
        if center is None:
            raise HTTPException(404, f"account not found: {username}")
        cap = min(limit, hard_max)
        rows = q(
            "MATCH (c:User {userId:$id})-[:FOLLOWS]-(n:User) "
            "WITH DISTINCT n "
            "ORDER BY n.pagerank IS NULL ASC, n.pagerank DESC, n.userId ASC "  # most-central first
            "RETURN collect(n.userId) AS ids",
            id=center,
        )
        neighbors = rows[0]["ids"] if rows else []
        kept = neighbors[:cap]
        return subgraph([center] + kept, truncated=len(neighbors) > len(kept))

    # @spec API-005, API-006
    @app.get("/community/{community_id}")
    def community(community_id: int, limit: int = Query(300, ge=1)):
        cap = min(limit, hard_max)
        rows = q(
            "MATCH (u:User {community:$cid}) WITH u ORDER BY u.userId "
            "RETURN collect(u.userId) AS ids",
            cid=community_id,
        )
        ids = rows[0]["ids"] if rows else []
        if not ids:
            raise HTTPException(404, f"community not found: {community_id}")
        return subgraph(ids[:cap], truncated=len(ids) > cap)

    # @spec API-007
    @app.get("/centrality")
    def centrality(metric: Metric = Metric.pagerank, limit: int = Query(50, ge=1)):
        prop = metric.value  # enum-gated -> safe to interpolate
        return q(
            f"MATCH (u:User) WHERE u.{prop} IS NOT NULL "
            f"RETURN u.username AS username, u.{prop} AS score "
            "ORDER BY score DESC, u.userId ASC LIMIT $limit",
            limit=limit,
        )

    # @spec API-008
    @app.get("/central-private")
    def central_private(limit: int = Query(50, ge=1)):
        return anly.central_private(limit)

    # @spec API-009, API-016
    @app.get("/mutuals")
    def mutuals(a: str, b: str, direction: Direction = Direction.following):
        aid, bid = resolve(a), resolve(b)
        if aid is None or bid is None:
            raise HTTPException(404, "account not found")
        return anly.mutuals(aid, bid, direction.value)

    # @spec API-010, API-016
    @app.get("/path")
    def path(a: str, b: str, max_hops: int = Query(6, ge=1)):
        aid, bid = resolve(a), resolve(b)
        if aid is None or bid is None:
            raise HTTPException(404, "account not found")
        return anly.shortest_path(aid, bid, max_hops)

    # @spec API-011
    @app.get("/deltas")
    def deltas(since: int):
        return anly.deltas(since)

    # @spec API-012
    @app.post("/analyze")
    def analyze():
        anly.run_metrics()
        nodes = q("MATCH (u:User) RETURN count(u) AS c")[0]["c"]
        rels = q("MATCH ()-[r:FOLLOWS]->() RETURN count(r) AS c")[0]["c"]
        mc = q("MATCH (u:User) WHERE u.metricsComputedAt IS NOT NULL "
               "RETURN max(u.metricsComputedAt) AS t")
        return {
            "computed": True,
            "nodes": nodes,
            "relationships": rels,
            "metricsComputedAt": mc[0]["t"] if mc else None,
        }

    return app

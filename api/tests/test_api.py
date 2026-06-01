"""Tests for the API segment. See docs/specs/api.md.

A FastAPI TestClient drives `create_app(driver)` against real Neo4j. The graph is
seeded directly via Cypher (computed props like pagerank/community are set inline
so the read endpoints can be tested without a GDS run); only POST /analyze uses
the GDS-backed container.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


def mk(driver, uid, **props):
    props.setdefault("username", uid)
    with driver.session() as s:
        s.run("MERGE (u:User {userId:$id}) SET u += $p", id=uid, p=props)


def follow(driver, src, dst, **props):
    with driver.session() as s:
        s.run(
            "MERGE (a:User {userId:$s}) MERGE (b:User {userId:$d}) "
            "MERGE (a)-[r:FOLLOWS]->(b) SET r += $p",
            s=src, d=dst, p=props,
        )


@pytest.fixture
def client(db):
    return TestClient(create_app(db))


@pytest.fixture
def gds_client(gdb):
    return TestClient(create_app(gdb))


# --- health ------------------------------------------------------------------

# @spec API-001
def test_health(client, db):
    mk(db, "A")
    mk(db, "B")
    follow(db, "A", "B")
    j = client.get("/health").json()
    assert j["ok"] is True and j["users"] == 2 and j["follows"] == 1


# --- ego / community views ---------------------------------------------------

# @spec API-002
def test_ego_view(client, db):
    for u in ("A", "B", "C"):
        mk(db, u)
    follow(db, "A", "B")
    follow(db, "C", "A")  # undirected neighbor
    j = client.get("/ego/A?limit=10").json()
    assert {n["id"] for n in j["nodes"]} == {"A", "B", "C"}
    assert j["truncated"] is False
    srcs = {(e["source"], e["target"]) for e in j["edges"]}
    assert srcs == {("A", "B"), ("C", "A")}


# @spec API-002
def test_ego_zero_neighbors_returns_center_only(client, db):
    mk(db, "solo")
    j = client.get("/ego/solo").json()
    assert [n["id"] for n in j["nodes"]] == ["solo"]
    assert j["edges"] == [] and j["truncated"] is False


# @spec API-003
def test_ego_truncation_selects_by_pagerank(client, db):
    mk(db, "A")
    for u, pr in [("X", 0.9), ("Y", 0.5), ("Z", 0.1)]:
        mk(db, u, pagerank=pr)
        follow(db, "A", u)
    j = client.get("/ego/A?limit=2").json()      # keep 2 most-central neighbors
    assert {n["id"] for n in j["nodes"]} == {"A", "X", "Y"}   # Z (lowest pr) dropped
    assert j["truncated"] is True
    assert all("Z" not in (e["source"], e["target"]) for e in j["edges"])


# @spec API-004
def test_view_clamped_to_hard_max(db):
    client = TestClient(create_app(db, hard_max=2))
    mk(db, "A")
    for u in ("X", "Y", "Z"):
        mk(db, u)
        follow(db, "A", u)
    j = client.get("/ego/A?limit=100").json()    # limit huge, hard_max=2
    assert len([n for n in j["nodes"] if n["id"] != "A"]) == 2
    assert j["truncated"] is True


# @spec API-005
def test_community_view(client, db):
    mk(db, "A", community=7)
    mk(db, "B", community=7)
    mk(db, "C", community=9)
    follow(db, "A", "B")
    j = client.get("/community/7").json()
    assert {n["id"] for n in j["nodes"]} == {"A", "B"}
    assert {(e["source"], e["target"]) for e in j["edges"]} == {("A", "B")}


# @spec API-006
def test_unknown_account_and_community_404(client, db):
    assert client.get("/ego/ghost").status_code == 404
    assert client.get("/community/999").status_code == 404


# --- rankings ----------------------------------------------------------------

# @spec API-007
def test_centrality(client, db):
    mk(db, "A", pagerank=0.9)
    mk(db, "B", pagerank=0.5)
    mk(db, "C")  # no pagerank
    res = client.get("/centrality?metric=pagerank&limit=10").json()
    assert [x["username"] for x in res] == ["A", "B"]


# @spec API-007
def test_centrality_empty_when_not_computed(client, db):
    mk(db, "A")
    mk(db, "B")
    assert client.get("/centrality?metric=pagerank").json() == []


# @spec API-008
def test_central_private(client, db):
    mk(db, "P", isPrivate=True)
    mk(db, "X", expandComplete=True)
    follow(db, "X", "P")
    assert client.get("/central-private").json() == [{"username": "P", "inDegree": 1}]
    # empty when nothing qualifies
    with db.session() as s:
        s.run("MATCH (n) DETACH DELETE n")
    assert client.get("/central-private").json() == []


# --- analytic delegation -----------------------------------------------------

# @spec API-009
def test_mutuals(client, db):
    for u in ("A", "B", "C"):
        mk(db, u, expandComplete=True)
    follow(db, "A", "C")
    follow(db, "B", "C")
    j = client.get("/mutuals?a=A&b=B&direction=following").json()
    assert j["shared"] == ["C"] and j["count"] == 1 and j["complete"] is True


# @spec API-009
def test_mutuals_missing_account_404(client, db):
    mk(db, "A")
    assert client.get("/mutuals?a=A&b=ghost").status_code == 404


# @spec API-010
def test_path(client, db):
    for u in ("A", "B", "C"):
        mk(db, u)
    follow(db, "A", "B")
    follow(db, "B", "C")
    j = client.get("/path?a=A&b=C").json()
    assert j["path"] == ["A", "B", "C"] and j["degrees"] == 2


# @spec API-010
def test_path_missing_endpoint_404(client, db):
    mk(db, "A")
    assert client.get("/path?a=A&b=ghost").status_code == 404


# @spec API-010
def test_path_no_path_is_200(client, db):
    mk(db, "A")
    mk(db, "B")  # both exist, disconnected
    r = client.get("/path?a=A&b=B")
    assert r.status_code == 200 and r.json() == {"path": [], "degrees": None}


# @spec API-011
def test_deltas(client, db):
    mk(db, "A")
    mk(db, "B")
    follow(db, "A", "B", firstSeen=100, lastSeen=100)
    j = client.get("/deltas?since=50").json()
    assert {"source": "A", "target": "B"} in j["new"]


# --- analyze (GDS) -----------------------------------------------------------

# @spec API-012
def test_analyze(gds_client, gdb):
    mk(gdb, "A")
    mk(gdb, "B")
    follow(gdb, "A", "B")
    j = gds_client.post("/analyze").json()
    assert j["computed"] is True and j["nodes"] == 2 and j["relationships"] == 1
    assert j["metricsComputedAt"] is not None


# @spec API-012
def test_analyze_empty_graph(gds_client, gdb):
    j = gds_client.post("/analyze").json()
    assert j["computed"] is True and j["nodes"] == 0 and j["metricsComputedAt"] is None


# --- validation & boundary ---------------------------------------------------

# @spec API-013
def test_param_validation_422(client, db):
    mk(db, "A")
    assert client.get("/ego/A?limit=0").status_code == 422          # limit >= 1
    assert client.get("/centrality?metric=bogus").status_code == 422  # metric enum
    assert client.get("/mutuals?a=A&b=A&direction=sideways").status_code == 422
    assert client.get("/path?a=A&b=A&max_hops=0").status_code == 422   # max_hops >= 1
    assert client.get("/deltas").status_code == 422                  # since required


# @spec API-014
def test_reads_do_not_mutate(client, db):
    mk(db, "A")
    mk(db, "B")
    follow(db, "A", "B")
    before = client.get("/health").json()
    client.get("/ego/A")
    client.get("/central-private")
    client.get("/path?a=A&b=B")
    after = client.get("/health").json()
    assert (before["users"], before["follows"]) == (after["users"], after["follows"])


# @spec API-015
def test_cors_allows_frontend_origin(client, db):
    r = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers.get("access-control-allow-origin") is not None


# @spec API-016
def test_duplicate_username_resolves_to_lowest_userid(client, db):
    mk(db, "100", username="dup")
    mk(db, "200", username="dup")
    mk(db, "x")
    follow(db, "100", "x")   # only the lowest-userId 'dup' node has this neighbor
    ids = {n["id"] for n in client.get("/ego/dup").json()["nodes"]}
    assert ids == {"100", "x"}   # resolved to 100, not 200

"""Tests for the ANLY analysis segment. See docs/specs/analysis.md.

Pure-Cypher analytics run against `db` (neo4j community); the GDS-backed
run_metrics runs against `gdb`. Tests seed graph state directly via Cypher, then
assert on what the Analysis operations return / write.
"""
from __future__ import annotations

import pytest

from app.analysis import Analysis


# --- seeding helpers ---------------------------------------------------------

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


# --- Central-private ---------------------------------------------------------

# @spec ANLY-004
def test_central_private_counts_only_complete_sources(db):
    mk(db, "P", isPrivate=True)
    mk(db, "X", isPrivate=False, expandComplete=True)
    mk(db, "Y", isPrivate=False, expandComplete=True)
    mk(db, "Z", isPrivate=False, expandComplete=False)  # incomplete source
    for s in ("X", "Y", "Z"):
        follow(db, s, "P")
    res = Analysis(db).central_private(10)
    assert [r["username"] for r in res] == ["P"]   # only the private target
    assert res[0]["inDegree"] == 2                 # Z (incomplete) excluded


# @spec ANLY-005
def test_central_private_ties_broken_by_userid(db):
    mk(db, "P2", isPrivate=True)
    mk(db, "P1", isPrivate=True)
    mk(db, "X", isPrivate=False, expandComplete=True)
    follow(db, "X", "P1")
    follow(db, "X", "P2")
    res = Analysis(db).central_private(10)
    assert [r["username"] for r in res] == ["P1", "P2"]  # equal in-degree -> userId order


# @spec ANLY-006
def test_central_private_empty_when_no_complete_sources(db):
    mk(db, "P", isPrivate=True)
    mk(db, "X", isPrivate=False, expandComplete=False)
    follow(db, "X", "P")
    assert Analysis(db).central_private(10) == []


# @spec ANLY-007
def test_central_private_limit_validation_and_overflow(db):
    mk(db, "P", isPrivate=True)
    mk(db, "X", isPrivate=False, expandComplete=True)
    follow(db, "X", "P")
    with pytest.raises(ValueError):
        Analysis(db).central_private(0)
    assert len(Analysis(db).central_private(100)) == 1   # limit > count -> all


# --- Mutuals -----------------------------------------------------------------

# @spec ANLY-008
def test_mutuals_following(db):
    for u in ("A", "B", "C", "D", "E"):
        mk(db, u, expandComplete=True, isPrivate=False)
    for t in ("C", "D", "E"):
        follow(db, "A", t)
    for t in ("C", "D"):
        follow(db, "B", t)
    res = Analysis(db).mutuals("A", "B", direction="following")
    assert set(res["shared"]) == {"C", "D"} and res["count"] == 2
    assert res["overlapCoefficient"] == 1.0           # 2 / min(3,2)
    assert abs(res["jaccard"] - 2 / 3) < 1e-9          # 2 / |{C,D,E}|


# @spec ANLY-009
def test_mutuals_followers(db):
    for u in ("A", "B", "C", "D"):
        mk(db, u, expandComplete=True)
    follow(db, "C", "A")
    follow(db, "C", "B")   # C follows both
    follow(db, "D", "A")   # D follows only A
    res = Analysis(db).mutuals("A", "B", direction="followers")
    assert set(res["shared"]) == {"C"} and res["count"] == 1
    assert res["complete"] is False                    # followers always lower bound


# @spec ANLY-010
def test_mutuals_following_complete_requires_both(db):
    mk(db, "A", expandComplete=True)
    mk(db, "B", expandComplete=True)
    mk(db, "C")
    follow(db, "A", "C")
    follow(db, "B", "C")
    assert Analysis(db).mutuals("A", "B", "following")["complete"] is True
    mk(db, "B", expandComplete=False)                  # B now incomplete
    assert Analysis(db).mutuals("A", "B", "following")["complete"] is False


# @spec ANLY-011
def test_mutuals_empty_sets_give_zero_coefficients(db):
    mk(db, "A", expandComplete=True)
    mk(db, "B", expandComplete=True)
    res = Analysis(db).mutuals("A", "B", "following")  # neither follows anyone
    assert res["count"] == 0
    assert res["overlapCoefficient"] == 0.0 and res["jaccard"] == 0.0


# @spec ANLY-012
def test_mutuals_missing_account_raises(db):
    mk(db, "A")
    with pytest.raises(ValueError):
        Analysis(db).mutuals("A", "ghost", "following")


# --- Shortest path -----------------------------------------------------------

# @spec ANLY-013
def test_shortest_path_undirected(db):
    for u in ("A", "B", "C"):
        mk(db, u)
    follow(db, "A", "B")
    follow(db, "B", "C")    # directed chain; undirected projection connects A..C
    res = Analysis(db).shortest_path("A", "C", max_hops=6)
    assert res["path"] == ["A", "B", "C"] and res["degrees"] == 2


# @spec ANLY-014
def test_shortest_path_same_node(db):
    mk(db, "A")
    res = Analysis(db).shortest_path("A", "A")
    assert res["path"] == ["A"] and res["degrees"] == 0


# @spec ANLY-015
def test_shortest_path_no_path(db):
    mk(db, "A")
    mk(db, "B")             # disconnected
    res = Analysis(db).shortest_path("A", "B")
    assert res["path"] == [] and res["degrees"] is None


# --- Temporal deltas ---------------------------------------------------------

# @spec ANLY-016
def test_deltas_new_follows(db):
    mk(db, "A")
    mk(db, "B")
    follow(db, "A", "B", firstSeen=100, lastSeen=100)
    new = [(e["source"], e["target"]) for e in Analysis(db).deltas(since=50)["new"]]
    assert ("A", "B") in new
    assert Analysis(db).deltas(since=150)["new"] == []   # firstSeen 100 < 150


# @spec ANLY-017
def test_deltas_lost_follows(db):
    mk(db, "A", expandedAt=200)        # source re-expanded after `since`
    mk(db, "B")
    follow(db, "A", "B", firstSeen=10, lastSeen=100)     # lastSeen 100 < since 150
    lost = [(e["source"], e["target"]) for e in Analysis(db).deltas(since=150)["lost"]]
    assert ("A", "B") in lost


# @spec ANLY-018
def test_deltas_excludes_unknown_when_source_not_reexpanded(db):
    mk(db, "A")                        # expandedAt null -> unknown, not lost
    mk(db, "B")
    follow(db, "A", "B", firstSeen=10, lastSeen=100)
    assert Analysis(db).deltas(since=150)["lost"] == []
    mk(db, "A2", expandedAt=120)       # expandedAt < since -> also unknown
    mk(db, "B2")
    follow(db, "A2", "B2", firstSeen=10, lastSeen=100)
    lost = [(e["source"], e["target"]) for e in Analysis(db).deltas(since=150)["lost"]]
    assert ("A2", "B2") not in lost


# --- Centrality & communities (GDS) -----------------------------------------

# @spec ANLY-001
def test_run_metrics_writes_properties(gdb):
    for u in ("A", "B", "C"):
        mk(gdb, u)
    follow(gdb, "A", "B")
    follow(gdb, "B", "C")
    follow(gdb, "C", "A")
    Analysis(gdb).run_metrics()
    with gdb.session() as s:
        n = dict(s.run("MATCH (u:User {userId:'A'}) RETURN u").single()["u"])
    assert "pagerank" in n and "betweenness" in n and "community" in n


# @spec ANLY-002
def test_run_metrics_stamps_freshness(gdb):
    mk(gdb, "A")
    mk(gdb, "B")
    follow(gdb, "A", "B")
    Analysis(gdb).run_metrics()
    with gdb.session() as s:
        n = dict(s.run("MATCH (u:User {userId:'A'}) RETURN u").single()["u"])
    assert n.get("metricsComputedAt") is not None


# @spec ANLY-003
def test_run_metrics_empty_and_trivial_graph_no_error(gdb):
    Analysis(gdb).run_metrics()        # empty graph
    mk(gdb, "solo")
    Analysis(gdb).run_metrics()        # single isolated node — must not raise


# @spec ANLY-001
def test_run_metrics_betweenness_sampling(gdb):
    for u in ("A", "B", "C"):
        mk(gdb, u)
    follow(gdb, "A", "B")
    follow(gdb, "B", "C")
    follow(gdb, "C", "A")
    Analysis(gdb).run_metrics(betweenness_sampling=1)   # sampled betweenness must still succeed
    with gdb.session() as s:
        n = dict(s.run("MATCH (u:User {userId:'A'}) RETURN u").single()["u"])
    assert "betweenness" in n

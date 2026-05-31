"""Tests for the LOAD segment. See docs/specs/loader.md.

Runs the loader against a real Neo4j (the `store` fixture in conftest), seeding
tiny edge-list files and asserting the resulting graph.
"""
from __future__ import annotations

from loader.ingest import ingest


def count(store, cypher):
    with store.driver.session() as s:
        return s.run(cypher).single()[0]


# @spec LOAD-001, LOAD-002, LOAD-003
def test_creates_nodes_and_directed_edges(store, tmp_path):
    f = tmp_path / "e.txt"
    f.write_text("# a comment\n1 2\n2 3\n1 3\n\n")   # blank + comment skipped
    res = ingest(store, str(f))
    assert res == {"edges": 3, "nodes": 3}
    assert count(store, "MATCH (u:User) RETURN count(u)") == 3
    assert count(store, "MATCH ()-[:FOLLOWS]->() RETURN count(*)") == 3
    assert count(store, "MATCH (:User {userId:'1'})-[:FOLLOWS]->(:User {userId:'2'}) RETURN count(*)") == 1
    assert count(store, "MATCH (:User {userId:'2'})-[:FOLLOWS]->(:User {userId:'1'}) RETURN count(*)") == 0  # directed


# @spec LOAD-004
def test_loaded_nodes_marked_complete(store, tmp_path):
    f = tmp_path / "e.txt"
    f.write_text("1 2\n")
    ingest(store, str(f))
    assert count(store, "MATCH (u:User {expandComplete:true}) RETURN count(u)") == 2


# @spec LOAD-005
def test_small_batch_size_loads_everything(store, tmp_path):
    f = tmp_path / "e.txt"
    f.write_text("1 2\n2 3\n3 4\n")
    res = ingest(store, str(f), batch_size=1)   # flush after every edge
    assert res["edges"] == 3
    assert count(store, "MATCH ()-[:FOLLOWS]->() RETURN count(*)") == 3


# @spec LOAD-006
def test_limit_caps_edges(store, tmp_path):
    f = tmp_path / "e.txt"
    f.write_text("1 2\n2 3\n3 4\n4 5\n")
    res = ingest(store, str(f), limit=2)
    assert res["edges"] == 2


# @spec LOAD-007
def test_ingest_is_idempotent(store, tmp_path):
    f = tmp_path / "e.txt"
    f.write_text("1 2\n2 3\n")
    ingest(store, str(f))
    ingest(store, str(f))
    assert count(store, "MATCH (u:User) RETURN count(u)") == 3
    assert count(store, "MATCH ()-[:FOLLOWS]->() RETURN count(*)") == 2

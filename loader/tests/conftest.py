"""Test fixtures: one ephemeral Neo4j per session, wiped between tests.

Store-layer tests run against a real Neo4j (testcontainers) — the whole point of
this segment is faithful Cypher semantics, so a mock would test nothing.
GDS is not needed here (that's the analysis segment), so the lighter
neo4j:5-community image is used.
"""
from __future__ import annotations

import pytest
from testcontainers.neo4j import Neo4jContainer

from loader.graph_store import GraphStore

NEO4J_IMAGE = "neo4j:5-community"
NEO4J_USER = "neo4j"
NEO4J_PASSWORD = "password"


@pytest.fixture(scope="session")
def store():
    with Neo4jContainer(NEO4J_IMAGE, password=NEO4J_PASSWORD) as container:
        s = GraphStore(container.get_connection_url(), NEO4J_USER, NEO4J_PASSWORD)
        s.ensure_schema()
        yield s
        s.close()


@pytest.fixture(autouse=True)
def _wipe(store):
    """Clear data (not constraints) before every test for isolation."""
    with store.driver.session() as sess:
        sess.run("MATCH (n) DETACH DELETE n")
    yield

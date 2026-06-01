"""Test fixtures for the ANLY segment.

Two session-scoped Neo4j containers, started lazily:
  - `db`  : plain neo4j:5-community, for the pure-Cypher analytics.
  - `gdb` : community + the graph-data-science plugin, for run_metrics. Skips the
            GDS tests if the plugin cannot be provisioned in this environment.

Both are wiped before each test that uses them.
"""
from __future__ import annotations

import pytest
from neo4j import GraphDatabase
from testcontainers.neo4j import Neo4jContainer

PASSWORD = "password"


@pytest.fixture(scope="session")
def _community():
    with Neo4jContainer("neo4j:5-community", password=PASSWORD) as c:
        d = GraphDatabase.driver(c.get_connection_url(), auth=("neo4j", PASSWORD))
        yield d
        d.close()


@pytest.fixture(scope="session")
def _gds():
    container = (
        Neo4jContainer("neo4j:5-community", password=PASSWORD)
        .with_env("NEO4J_PLUGINS", '["graph-data-science"]')
        .with_env("NEO4J_dbms_security_procedures_unrestricted", "gds.*")
    )
    try:
        container.start()
    except Exception as e:  # pragma: no cover
        pytest.skip(f"GDS container could not start: {e}")
    d = GraphDatabase.driver(container.get_connection_url(), auth=("neo4j", PASSWORD))
    try:
        with d.session() as s:
            s.run("RETURN gds.version()").single()
    except Exception as e:  # pragma: no cover
        d.close()
        container.stop()
        pytest.skip(f"GDS plugin not available: {e}")
    yield d
    d.close()
    container.stop()


def _wipe(driver):
    with driver.session() as s:
        s.run("MATCH (n) DETACH DELETE n")


@pytest.fixture
def db(_community):
    _wipe(_community)
    return _community


@pytest.fixture
def gdb(_gds):
    _wipe(_gds)
    return _gds

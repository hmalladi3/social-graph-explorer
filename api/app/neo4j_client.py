from __future__ import annotations

import os

from neo4j import GraphDatabase

_driver = None


def driver():
    global _driver
    if _driver is None:
        _driver = GraphDatabase.driver(
            os.environ["NEO4J_URI"],
            auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"]),
        )
    return _driver


def query(cypher: str, **params) -> list[dict]:
    with driver().session() as s:
        return [r.data() for r in s.run(cypher, **params)]

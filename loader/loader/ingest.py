"""Public-dataset loader — the LOAD segment. See docs/llds/loader.md.

Streams a whitespace-separated directed edge list (SNAP convention: `src dst`
per line, `#` comments) into the STORE schema, batching upserts. The dataset is
treated as one complete snapshot, so every loaded node is marked expandComplete.
"""
from __future__ import annotations

import logging

from .graph_store import GraphStore  # noqa: F401  (re-exported for convenience)

log = logging.getLogger(__name__)


# @spec LOAD-001, LOAD-002, LOAD-003, LOAD-004, LOAD-005, LOAD-006, LOAD-007
def ingest(store, edges_path: str, *, batch_size: int = 50_000, limit: int | None = None) -> dict:
    store.ensure_schema()
    seen: set[str] = set()
    acct_batch: list[dict] = []
    edge_batch: list[tuple[str, str]] = []
    edges = 0

    def flush() -> None:
        if acct_batch:
            store.upsert_accounts(acct_batch)   # endpoints before edges (STORE obligation)
            acct_batch.clear()
        if edge_batch:
            store.upsert_edges(edge_batch)
            edge_batch.clear()

    with open(edges_path) as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):     # LOAD-001
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            src, dst = parts[0], parts[1]
            for nid in (src, dst):                   # LOAD-002
                if nid not in seen:
                    seen.add(nid)
                    acct_batch.append({"userId": nid, "username": nid, "isPrivate": False})
            edge_batch.append((src, dst))            # LOAD-003
            edges += 1
            if len(edge_batch) >= batch_size:        # LOAD-005
                flush()
            if limit is not None and edges >= limit:  # LOAD-006
                break
    flush()
    _mark_complete(store)                            # LOAD-004
    log.info("ingested %d edges across %d nodes", edges, len(seen))
    return {"edges": edges, "nodes": len(seen)}


def _mark_complete(store) -> None:
    """A static dataset is a complete snapshot — mark every node fully loaded."""
    with store.driver.session() as s:
        s.run("MATCH (u:User) SET u.expandComplete = true, u.expandedAt = timestamp()")

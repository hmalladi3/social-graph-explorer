"""CLI entrypoint:  docker compose run --rm loader data/twitter_combined.txt"""
from __future__ import annotations

import argparse
import logging
import os

from .graph_store import GraphStore
from .ingest import ingest


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(prog="loader", description="Load a directed edge-list dataset into Neo4j.")
    p.add_argument("edges", help="path to a whitespace-separated edge list (one `src dst` per line)")
    p.add_argument("--batch-size", type=int, default=50_000)
    p.add_argument("--limit", type=int, default=None, help="cap edges ingested (sampling)")
    args = p.parse_args()

    store = GraphStore(
        os.environ["NEO4J_URI"],
        os.environ["NEO4J_USER"],
        os.environ["NEO4J_PASSWORD"],
    )
    try:
        result = ingest(store, args.edges, batch_size=args.batch_size, limit=args.limit)
        logging.info("done: %s", result)
    finally:
        store.close()


if __name__ == "__main__":
    main()

# Social Graph Explorer

Turn a large directed social-follow graph into an interactively explorable,
queryable analytics platform — load a public dataset, compute graph metrics
(centrality, communities, shortest paths, mutual overlap) with **Neo4j + Graph
Data Science**, and explore filtered ego networks in the browser with **sigma.js**.
Runs entirely locally via Docker.

```
load (edge list)  →  Neo4j 5 + GDS  →  FastAPI  →  sigma.js
   Python              graph store      analysis     web UI
```

## Benchmarks — real run, on a laptop

Measured on the **SNAP "Social circles: Twitter"** follow graph (Apple Silicon, Docker):

| | |
|---|---|
| Graph | **81,306 nodes · 1,768,135 directed edges** |
| Ingest | **~42 s** (2.42M raw lines → deduped/self-loops dropped by idempotent `MERGE`) |
| PageRank | **381 ms** (20 iterations) |
| Leiden communities | **90 communities · modularity 0.81** (~0.6 s) |
| Full `/analyze` (PageRank + sampled betweenness + Leiden) | **~12 s** |
| Tests | **77** — Python + JS, incl. real-Neo4j/GDS integration in containers |

A nice sanity check the model gets right: the top **hub** (highest PageRank) and the
top **broker** (highest betweenness) are *different* accounts — hubs are popular,
brokers bridge clusters.

## What it does

- **Centrality** — PageRank & betweenness (who's influential vs. who bridges clusters).
- **Communities** — Leiden clustering, rendered as node colours.
- **Shortest paths / degrees of separation** between any two accounts.
- **Mutual overlap** — shared following/followers with Jaccard & overlap-coefficient.
- **Interactive ego exploration** — search an account, click any node to re-centre,
  highlight a path; nodes sized by PageRank, coloured by community.
- **Influence over partial data** — ranks central accounts by in-degree across the
  complete set, surfacing hubs even when their own out-edges aren't present.

The engine is **dataset-agnostic** and even supports partially-observed / time-evolving
graphs (completeness flags + snapshot deltas); a static public dataset is just one
complete snapshot. **Exact betweenness is O(V·E)**, so it's computed with GDS sampling
to stay near-linear at this scale.

## Stack

| Layer | Tech |
|---|---|
| Loader | Python — streaming edge-list ingest |
| Store | **Neo4j 5 + Graph Data Science** — directed property graph, on disk |
| Analysis | GDS (PageRank, betweenness, Leiden) · igraph/networkx fallbacks |
| API | **FastAPI** — bounded subgraph view-queries → JSON |
| Web | **sigma.js + graphology** — WebGL graph rendering |
| Infra | Docker Compose · Apple-Silicon native |

## Quickstart

```bash
cp .env.example .env            # set NEO4J_PASSWORD
docker compose up -d neo4j api web
docker compose run --rm loader data/sample.edges   # bundled sample (or a real dataset, below)
```

Open:
- **http://localhost:5173** — explorer UI (search a node id, click to re-centre,
  "Recompute metrics" to size by PageRank / colour by community)
- **http://localhost:8000/docs** — the API · **http://localhost:7474** — Neo4j Browser

### Use the real dataset

```bash
./scripts/download-dataset.sh                          # SNAP ego-Twitter (~1.77M edges)
docker compose run --rm loader data/twitter_combined.txt
```

The loader takes **any** whitespace-separated directed edge list (`src dst`, `#`
comments), so SNAP Pokec (1.6M nodes / 30M edges), LiveJournal, Epinions, etc. drop
in unchanged.

## Engineering

- **Spec-driven** — every component flows `HLD → LLD → EARS requirements → tests →
  code`, with `@spec` annotations giving requirement-to-code traceability
  (`docs/high-level-design.md`, `docs/llds/`, `docs/specs/`).
- **Tested against real infrastructure** — 77 automated tests, including suites that
  spin up a real **Neo4j + GDS plugin** in ephemeral containers (testcontainers),
  plus front-end unit tests (vitest).
- **Clean segment boundaries** — loader, store, analysis, API, web are independent
  behind documented interfaces.

```bash
pip install -r loader/requirements-dev.txt && (cd loader && pytest)   # store + loader
pip install -r api/requirements-dev.txt    && (cd api && pytest)      # analysis + API
cd web && npm install && npm test                                     # web (vitest)
```

## Repository layout

```
loader/   Python — stream an edge-list dataset into the graph        (LOAD)
api/      FastAPI — graph algorithms + bounded view-queries          (STORE schema · ANLY · API)
web/      sigma.js + graphology front-end                            (WEB)
docs/     high-level-design.md · llds/ · specs/   (design + requirements)
data/     sample.edges (bundled) · downloaded datasets (gitignored)
```

## Dataset & attribution

Default: **SNAP "Social circles: Twitter"** (directed follow graph).
> J. McAuley and J. Leskovec. *Learning to Discover Social Circles in Ego Networks.*
> NIPS, 2012 — https://snap.stanford.edu/data/ego-Twitter.html

All datasets are public and used under their respective terms; none are collected by
this project.

## License

MIT — see [LICENSE](LICENSE).

# High-Level Design: Social Graph Explorer

## Problem

A large directed social graph — who-follows-whom — encodes rich structure:
influential hubs, tight-knit communities, brokers bridging otherwise-separate
clusters, and degrees of separation between any two accounts. A raw edge list is
inert. This project turns a public directed social-follow graph into an
interactively explorable, queryable analytics platform.

## Approach

A four-stage pipeline — **load → store → analyze → explore**:
ingest a public edge-list dataset, persist it as a directed property graph, run
graph algorithms on demand, and explore filtered views in the browser. Two
load-bearing disciplines: **storage is separated from compute** (the graph lives
on disk and grows incrementally; algorithms run against in-memory projections and
write results back), and the UI **renders only bounded subgraph views** rather
than the whole graph.

## Target Users

Engineers and analysts exploring social-network structure, and reviewers of this
portfolio. A single local operator runs everything via Docker.

## Goals

- Compute **centrality** (PageRank, betweenness), **community detection** (Leiden),
  **shortest paths / degrees of separation**, and **mutual-overlap** scoring.
- Rank influential accounts, including surfacing central **partially-observed /
  private** nodes by their in-degree across the complete set — nodes that are
  important even when their own out-edges aren't present.
- Run entirely locally (Docker on Apple Silicon), persist to disk, explore in a
  browser.
- **Pluggable ingestion**: accept any directed edge-list dataset.

## Non-Goals

- **Not a data-collection / scraping tool** — it ingests existing public datasets.
- **Not a full-graph renderer** — browsers can't draw 10⁵⁺ nodes; views are bounded.
- **Not multi-tenant** — a single local operator.

## Data Source

A public directed social-graph dataset. The default is the SNAP **"Social circles:
Twitter"** graph (ego-Twitter): ~81K nodes and ~1.77M directed follow edges — a
real follow graph. The loader accepts any whitespace-separated edge list
(`src dst`, `#` comments), so larger graphs (SNAP Pokec ≈ 1.6M nodes / 30M edges,
LiveJournal, Epinions) drop in unchanged. See `README.md` for attribution.

## Arrow Segments

EARS-prefix namespace (segment boundaries are defined by these prefixes):

| Prefix | Segment | LLD |
|---|---|---|
| `LOAD` | Dataset loader (edge-list → store) | `docs/llds/loader.md` |
| `STORE` | Graph data model & store | `docs/llds/graph-store.md` |
| `ANLY` | Analysis (GDS metrics, central nodes, deltas) | `docs/llds/analysis.md` |
| `API` | Serve (FastAPI view-queries) | `docs/llds/api.md` |
| `WEB` | Visualization (sigma.js) | `docs/llds/web.md` |

## System Design

```mermaid
flowchart LR
  subgraph local[Local — Docker on Apple Silicon]
    L[loader\nPython · streaming edge-list ingest] -->|MERGE nodes/edges| N[(Neo4j 5 + GDS\non-disk ./data)]
    A[api\nPython · FastAPI\nGDS + igraph fallback] -->|Bolt/Cypher| N
    W[web\nJS · sigma.js + graphology\nfiltered views] -->|/api JSON| A
  end
  DS[(Public dataset\nSNAP edge list)] -->|one-time load| L
  U((Operator)) -->|localhost:5173| W
  U -->|localhost:7474 ad-hoc Cypher| N
```

Four containers: an on-demand **loader**, a **Neo4j + GDS** store (durable on
disk), a **FastAPI** service serving Cypher view-queries as JSON, and a
**sigma.js** front-end that renders only *filtered* subgraphs.

## Key Design Decisions

- **Neo4j 5 + Graph Data Science** for storage *and* algorithms (PageRank,
  betweenness, Leiden), with igraph/networkx kept as fallbacks. Alternatives:
  SQLite+networkx (too memory-heavy past ~10⁵ nodes), Kùzu+igraph (leaner but
  assemble-your-own graph-ML). GDS gives turnkey parallel algorithms.
- **Directed `:FOLLOWS` edges** — in- vs out-degree asymmetry is core signal.
- **Storage separated from compute** — durable on disk; global metrics computed on
  an in-memory projection and written back as node properties, then read cheaply.
- **Render only bounded subgraphs** — ego networks, communities, paths — never the
  whole graph.
- **Dataset-agnostic engine** — the loader (`LOAD`) is the only dataset-specific
  piece. The store/analysis layers even support *partially-observed* and
  *time-evolving* graphs (completeness flags, snapshot deltas); a static public
  dataset is simply one complete snapshot.
- **Spec-driven development (LID)** — every change flows HLD → LLD → EARS → tests →
  code, with `@spec` annotations giving requirement-to-code traceability.

## Success Metrics

- Ingest a large public edge list and answer centrality, community, shortest-path,
  and mutual-overlap queries.
- Interactive ego exploration: nodes sized by PageRank, coloured by community,
  click-to-recenter, path highlighting.
- A comprehensive automated test suite — including integration tests that exercise
  a real Neo4j (and the GDS plugin) in ephemeral containers.

## References

- SNAP datasets — https://snap.stanford.edu/data/ (see README for citation).
- `docs/llds/` (component designs), `docs/specs/` (EARS requirements), `README.md`.

# Social Graph Explorer

Graph-analytics platform over a public directed social-follow graph: a streaming
edge-list **loader** (Python) → **Neo4j 5 + GDS** → **FastAPI** → **sigma.js**.
Runs entirely locally via Docker on Apple Silicon.

See `README.md` to run, and `docs/high-level-design.md` for the design.

## LID Mode: Full

## Linked-Intent Development (MANDATORY)

**Consult the `linked-intent-dev` skill for ALL code changes.** All changes flow through the arrow of intent in one direction:

```
HLD → LLDs → EARS → Tests → Code
```

- **New features and refactors**: full six-phase workflow (HLD check → LLD check/draft → EARS → intent-narrowing edge audit → tests-first → code).
- **Bug fixes**: walk the arrow like any other change — find where behavior diverged from intent and cascade from there. No short-circuit.

Stop after each phase for user review. Mutation, not accumulation — docs reflect current intent, not history.

### Navigation

| What you need | Where to look |
|---|---|
| High-level design | `docs/high-level-design.md` |
| Low-level designs | `docs/llds/` |
| EARS specs | `docs/specs/` |

### Segments (EARS prefixes)

`LOAD` (dataset loader) · `STORE` (graph model & store) · `ANLY` (analysis) · `API` (serve) · `WEB` (visualization).

### Code annotations

Annotate code and tests with `@spec` comments citing EARS IDs, e.g. `# @spec STORE-001, STORE-002`, placed at the entry point of the behavior's implementation graph.

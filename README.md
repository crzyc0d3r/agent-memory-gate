# Agent Memory Gate

Promote useful facts into the correct memory scope before storing them. A travel assistant should remember a general aisle-seat preference, keep a one-flight window-seat request attached to that trip, and expire a delay update with its session. This project makes those boundaries explicit and executable.

The complete offline demonstration runs with Python 3.10+ and no API keys. It uses synthetic sources and **pre-recorded synthetic typed decisions**. It does not call Jev or claim that its fixture probabilities were produced by a model. The optional live Jev adapter replaces those responses with real typed decisions using the verified public API contract.

## Run

```bash
python -m pip install -r requirements.txt
python -m memory_gate demo
python -m unittest discover -s tests -v
```

The demo accepts three correctly scoped memories and rejects three candidates: a trip instruction promoted to user scope, evidence absent from the cited source, and a decision missing its reuse-risk probability. Its clock is fixed at `2030-04-01T12:00:00Z` for reproducibility.

Persist and inspect expiration:

```bash
python -m memory_gate demo --db memory.sqlite3
python -m memory_gate recall --input examples/travel.json --db memory.sqlite3 --now 2030-04-01T13:00:00Z
python -m memory_gate recall --input examples/travel.json --db memory.sqlite3 --now 2030-04-03T18:00:00Z
python -m memory_gate purge --input examples/travel.json --db memory.sqlite3 --now 2030-04-03T18:00:00Z
```

At session end the delay disappears. At trip end the window-seat instruction also disappears. The general aisle-seat preference remains. `purge` physically removes expired local records; ordinary recall already excludes them.

Evaluate another application-supplied JSON document:

```bash
python -m memory_gate evaluate --input path/to/candidates.json --db memory.sqlite3
```

The JSON structure is illustrated by `examples/travel.json`. `evaluate`, `recall` and `purge` use the actual UTC clock unless `--now` is provided. Do not use the demonstration clock for live work.

## Architecture

```mermaid
flowchart TD
  A[Trusted sources and scope envelopes] --> C[Evidence and ownership checks]
  B[Candidate and typed decision] --> C
  C --> D{Policy passes}
  D -->|No| E[Explicit rejection reason]
  D -->|Yes| F[Scoped SQLite memory]
  F --> G[Owner and expiry filtered recall]
  G --> H[Optional Graphiti ingestion]
```

## Policy and boundaries

Every probability is required, finite, numeric, and within `[0, 1]`. Missing fields, booleans, unknown scopes, NaN, and infinity fail closed. Acceptance requires support at least `0.90`, scope probability at least `0.85`, and reuse risk at most `0.20`. These are demonstration policy choices, not calibrated universal thresholds.

The evidence must be an exact nonempty quotation from the identified source. Source ownership and contextual trip/session identifiers must match. A model cannot widen the source's application-owned `max_scope`. For example, even a confident `user` decision is rejected when the source envelope permits only `trip`.

The application must obtain context identity and source envelopes from trusted, authenticated state. This CLI is a local development harness and provides no authentication. Do not expose its JSON contract directly as a public API. Exact quotation checks establish provenance, not semantic entailment: a real support classifier or human review must judge whether the quoted evidence actually supports a paraphrased fact.

Trip records expire at the supplied trip end. Session records expire at the earlier of session end and trip end. Recall always checks owner, relevant scope identifiers and expiry. Stable memory identifiers make repeat local ingestion idempotent; replay does not extend a stored expiration. Records retain source identifiers and quotations for auditing. No automatic extraction, conflict resolution, preference replacement or booking operation is implemented.

## Optional live Jev decisions

Set `TYPESAFE_API_KEY` in your environment, then run:

```bash
python -m memory_gate demo --live-jev
python -m memory_gate evaluate --input path/to/candidates.json --live-jev --db memory.sqlite3
```

`JEV_MODEL` optionally overrides the default `jev-latest` alias. No additional Python packages are needed. This explicit option sends the candidate, its source and context to the TypeSafe API. Never put credentials in the input JSON. Live decisions may differ from the synthetic demonstration.

The adapter implements the current [TypeSafe OpenAPI contract](https://api.typesafe.ai/openapi.json): `POST /v1/systemone`, a shared `state`, `support` and `reuse_risk` Noul questions, and a `scope` Choice question. Noul returns a yes probability. The scope signal uses the minimum of choice confidence and the probability of its selected scope. Incomplete, nonfinite, inconsistent or out-of-range signals are rejected. The destination is fixed HTTPS, redirects are refused, and transport errors omit response bodies and credentials. The model supplies judgments; all source ownership, maximum-scope and expiry controls still run locally. The live provider call was not executed; parsing and request construction are tested offline. An HTTP/network failure stops further processing, and earlier accepted candidates remain in the local database.

## Optional Graphiti adapter

Upstream: [getzep/graphiti](https://github.com/getzep/graphiti). The adapter uses documented `Graphiti`, `build_indices_and_constraints`, `add_episode`, `EpisodeType.json`, `group_id`, and `close` APIs. See [episode ingestion](https://github.com/getzep/graphiti/blob/main/examples/quickstart/quickstart_neo4j.py) and [graph namespacing](https://help.getzep.com/graphiti/core-concepts/graph-namespacing).

```bash
python -m pip install -r requirements-graphiti.txt
# Set NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD and OPENAI_API_KEY in your environment.
python -m memory_gate demo --db memory.sqlite3 --export-graphiti
```

Use a running Neo4j instance supported by the installed Graphiti release. All credentials remain environment variables. The default Graphiti client uses an OpenAI model for extraction and embeddings; this optional path incurs provider calls. The offline path needs none of these variables.

Only active user/trip memories are ingested. Session records stay local. Namespaces are hashes of structured user/scope/trip keys, and each episode retains source and expiration metadata. **Graphiti ingestion does not enforce automatic TTL.** A downstream reader must use authorized namespaces and consult the same local expiry policy before reusing remote facts. Existing remote episodes are not removed by local `purge`. This adapter supplies ingestion only, with no remote retrieval or deletion interface, and repeated exports may create additional episodes. The live integration was not executed; its call contract is covered by a fake-client test.

## CODE MAP

| File | Responsibility and connections |
| --- | --- |
| `memory_gate/__init__.py` | Package entry and purpose. |
| `memory_gate/__main__.py` | CLI, input parsing, demonstration clock, policy execution, store lifecycle and explicit optional export. |
| `memory_gate/models.py` | Typed source, candidate, decision, context, outcome and memory contracts; validates probabilities and timestamp formats. |
| `memory_gate/gate.py` | Pure promotion policy: provenance, owner, source scope, probability thresholds and TTL assignment. |
| `memory_gate/store.py` | SQLite writes, idempotent local insertion, scope/expiry filtered recall and physical expiry purge. |
| `memory_gate/jev_adapter.py` | Optional HTTP decision provider, documented typed request construction and fail-closed response validation. |
| `memory_gate/graphiti_adapter.py` | Documented optional Graphiti ingestion and deterministic scope namespaces. |
| `tests/test_memory_gate.py` | Tests forged evidence, invalid probabilities, scope escalation, tenant/trip/session leakage, expiry boundaries, persistence and adapter calls. |
| `tests/test_jev_adapter.py` | Offline verification of the public Jev request and response contract, including malformed/missing probabilities. |
| `examples/travel.json` | Synthetic application context, trusted source envelopes, candidate facts and synthetic decision responses. |
| `requirements.txt` | Documents that the offline executable needs only the standard library. |
| `requirements-graphiti.txt` | Optional Graphiti dependency range; live environments should pin a release after integration testing. |
| `.gitignore` | Excludes credentials files, environments, caches and generated SQLite artifacts. |

# Evidence and retrieval architecture

The API owns identity, authorization and durable job records. Separate ingest from interactive reads so file parsing and bulk embedding do not block chat. Scope document and vector access to an authorized knowledge base. Keep the offline path reproducible with deterministic features and attributed source text. Deploy neural encoders and a generation service independently.

```mermaid
flowchart LR
  UI[Next.js] --> API[FastAPI]
  API --> Access[Membership check]
  Access --> Store[(Object storage)]
  Access --> Queue[Redis]
  Queue --> Worker[Ingestion worker]
  Worker --> Store
  Worker --> Extract[Parse and split]
  Extract --> Embed[Batch encoder]
  Embed --> DB[(Postgres and pgvector)]
  Access --> Search[Dense and BM25 retrieval]
  Search --> DB
  Search --> Rank[Fusion and optional reranker]
  Rank --> Chat[Grounded generation]
  Chat --> Sources[Answer and cited excerpts]
  Access --> Evaluation[Experiment runner]
  Evaluation --> Search
  Prometheus --> API
  Grafana --> Prometheus
```

## Component responsibilities

| Component | Decision |
| --- | --- |
| [Library](../backend/app/library.py) | Validate uploaded bytes, deduplicate within a base and persist processing history. |
| [Worker](../backend/app/jobs.py) | Claim jobs with a lease. An obsolete attempt cannot overwrite a more recent run. Replace the index in a transaction. |
| [Retrieval](../backend/app/retrieval.py) | Apply membership and filters to the corpus before ranking. Store separate scorer values to explain fusion. |
| [Generation](../backend/app/generation.py) | Keep retrieved documents in a data packet. Validate citation indices and abstain if evidence cannot support a usable response. |
| [Evaluation](../backend/app/evaluation.py) | Reduce scored examples to inspectable means. Preserve the case-level evidence to investigate ranking changes. |

## Request lifecycle

```mermaid
sequenceDiagram
  participant U as User
  participant A as API
  participant Q as Redis
  participant W as Worker
  participant D as SQL
  U->>A: Validated file
  A->>D: Commit queued document
  A->>Q: Enqueue ID
  A-->>U: HTTP 202
  Q-->>W: Job notification
  W->>D: Claim lease and assign run ID
  W->>W: Read bytes, parse, split and embed
  alt Current run and success
    W->>D: Replace chunks and postings atomically
  else Retry budget exhausted
    W->>D: Record failure and history
  end
  U->>A: Query with filters
  A->>D: Check membership and rank candidates
  A-->>U: Cited content and source metadata
```

## Deployment topology

```mermaid
flowchart TB
  Browser --> Edge[TLS reverse proxy]
  Edge --> Web[Console proxy]
  Web --> API[API process]
  subgraph PrivateNetwork[Private service network]
    Init[Credential initializer] --> DB[(PostgreSQL)]
    Migrate[Migration job] --> DB
    API --> DB
    API --> Redis[(Redis)]
    API --> S3[(S3 endpoint)]
    Redis --> Worker
    Worker --> S3
    Worker --> DB
    Prometheus --> Worker
    Prometheus --> API
    Grafana --> Prometheus
  end
```

Compose binds user-facing ports to loopback. The TLS proxy is supplied by the operator. [Operations](operations.md) describes migrations, monitoring, recovery and configuration. See the [README](../README.md#data-flow) for the high-level data flow.

## Scaling and failure boundaries

The database is the durable queue state. Redis notifications reduce pickup latency. A worker checks SQL for queued rows and expired claims when idle. Duplicate deliveries are safe because only an eligible row can be claimed, and a final write requires its current run ID. SQL and object storage do not share a transaction. After a restore, reconcile the object set with document IDs and reindex failed jobs. Historical reports are snapshots and must follow the retention policy.

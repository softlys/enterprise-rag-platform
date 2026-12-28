# Implementation plan and boundaries

1. **Design**. Use a FastAPI transport over SQLAlchemy domain services, with object bytes outside the database. Keep authorization at each knowledge base boundary. Use PostgreSQL as the source of truth, Redis for queue notifications and distributed rate limiting, and S3 for private files. SQLite and local storage run the same code paths on a laptop.
2. **Foundation**. Create a versioned Alembic schema, typed configuration, opaque session tokens, tenant access controls, request limits, metrics and audit events.
3. **Ingestion**. Validate files before persisting, preserve source locations, split within structural units and batch embedding requests. Make jobs recoverable from the status table. Atomically replace chunks and postings only after successful processing.
4. **Retrieval and generation**. Scope candidate queries by membership, corpus, filters and embedding fingerprint. Fuse dense and BM25 rankings, optionally rerank, and construct a bounded evidence packet. Store answer provenance, not inferred file references.
5. **Application contract**. Expose REST and SSE endpoints for the Next.js application. Exercise login, indexing, search, citation display, feedback and experiment comparisons through the public API.
6. **Deployment**. Package API and worker in one image with explicit migration step, optional ML dependencies and isolated storage.
7. **Verification**. Run type, lint, formatting, unit and HTTP integration checks. Keep GPU and external services optional for local checks.
8. **Documentation**. Record configuration, trust boundaries, metric formulas, operational trade-offs and reproduction steps.
9. **Release review**. Verify migration from an empty database, inspect integration contracts and benchmark using actual ingestion and retrieval paths.

## Architecture decisions

* Use synchronous SQLAlchemy sessions and HTTP clients inside FastAPI thread-pool handlers. Parsing and inference are blocking libraries. Redis workers isolate costly ingestion from API requests in deployed environments.
* Persist lexical postings alongside pgvector embeddings. BM25 is computed for the authorized and filtered corpus, so unrelated tenants cannot influence scores. Exact cosine ranking works on SQLite for small development corpora.
* Keep model adapters small. The default CPU path uses signed feature hashing and deterministic extraction from evidence. Neither requires a model download. Sentence Transformers and external OpenAI-compatible endpoints are opt-in.
* Keep evaluation metrics inspectable and intentionally label lexical proxies. Persist case-level evidence and configuration with every run. Compare different embedding fingerprints only after reindexing all documents.

# API and worker operations

Run commands in this directory. The default development configuration uses SQLite, a private directory, a process-local rate limiter and FastAPI background tasks. The offline encoder hashes a log-frequency bag of words into signed coordinates and normalizes it. The extractive answerer ranks matching sentences and attaches their evidence numbers. It has no pretrained semantics and can miss paraphrases or return a tangential sentence. No model weights are required.

```bash
uv sync --frozen --python 3.12
uv run alembic upgrade head
uv run alembic check
uv run uvicorn app.main:app --host 127.0.0.1 --port 8200
```

Open [interactive API docs](http://127.0.0.1:8200/docs) or fetch [OpenAPI](http://127.0.0.1:8200/openapi.json). The first account created by `POST /api/v1/auth/setup` becomes the administrator. Provide an email such as `admin@example.test` and a unique password of 12–128 characters. Set `SETUP_TOKEN` before exposing an uninitialized service beyond loopback. Supply it as `setup_token` during enrollment. A unique database constraint resolves concurrent setup attempts.

## Configuration reference

Settings read environment variables first and a local `.env` second. Keep secrets in a deployment secret store. The root Compose configuration assembles database and object-store credentials from mounted volumes. Standalone service settings below can be added to that service's environment when needed.

| Setting | Default | Operational meaning |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./platform.db` | Use `postgresql+psycopg` with PostgreSQL and pgvector for deployments. Provision the extension before migration if the migration role lacks privileges. |
| `REDIS_URL` | empty | Setting this enables shared limits and external workers. Start `uv run python -m app.worker` with the same database, bucket and encoder settings. |
| `STORAGE_PATH` | `./data` | Private directory for local document bytes. Back up with the database. |
| `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET` | empty endpoint, bucket `documents` | Configure a path-style S3 service such as SeaweedFS or MinIO. The account needs to inspect the bucket and read, write and delete objects. Precreate the bucket or grant create permission. |
| `FRONTEND_ORIGINS` | localhost and IPv4 loopback on 3200 | Comma-separated CORS allowlist for direct browser clients. |
| `SESSION_HOURS`, `REQUESTS_PER_MINUTE` | 12, 180 | Expiring opaque bearer sessions. API limits use per-peer fixed windows. Login and setup share a separate ceiling of 12 requests per minute. Configure proxy-level controls when clients share a gateway. |
| `UPLOAD_MB`, `MAX_CHARACTERS` | 20, 2000000 | Each upload is also restricted to 10000 chunks and bounded Office archive expansion. |
| `OCR_LANGUAGE` | empty | Set `eng` for scanned PDF pages with Tesseract English data. Additional languages require their trained data. |
| `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`, `EMBEDDING_DIM` | `hash`, `hash-v1`, 384 | Versioned embedding space shared by the API and worker. |
| `EMBEDDING_URL`, `EMBEDDING_API_KEY` | empty | OpenAI-compatible base URL ending in `/v1` and optional credential. |
| `RERANKER_MODEL` | empty | Cross-encoder path or Hugging Face model ID. Reranking requests require the ML extra. |
| `LLM_PROVIDER`, `LLM_URL`, `LLM_MODEL`, `LLM_API_KEY` | `extractive`, others empty | Set `vllm`, `llamacpp` or `openai` with a `/v1` URL and served model name. Providers must support streaming chat completions. |
| `LLM_CONTEXT_TOKENS`, `LLM_COMPLETION_TOKENS`, `LLM_TEMPERATURE` | 8192, 512, 0.1 | Conservative byte-based input budget for byte-level tokenizers. Check the configured model's actual tokenizer and chat overhead. |
| `LLM_INSTRUCTIONS` | concise answer guidance | Operator-controlled style guidance appended to mandatory grounding rules. |
| `WORKER_METRICS_PORT` | 9200 | Prometheus scrape port per worker container. |

To use local neural encoders, run `uv sync --frozen --extra ml` and include `--extra ml` in subsequent `uv run` commands, or rebuild the container with `ML=1`. Set `EMBEDDING_PROVIDER=huggingface`, `EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2` and `EMBEDDING_DIM=384`. For optional pairwise ranking, set `RERANKER_MODEL=cross-encoder/ms-marco-MiniLM-L-6-v2`. Configuring remote model IDs opts into downloading weights. For restricted environments use local pinned snapshots. Remote code execution from model repositories is disabled.

Changing encoder, model or dimension requires reindexing every affected document. Dense search rejects incompatible fingerprints. Give a replaced external embedding model a new versioned name even if the dimension stays constant. No request chooses an arbitrary upstream URL.

## Data flow and recovery

1. A membership check precedes document operations. The owner manages members and splitting policy, editors can modify documents and run evaluations, and viewers query the base. Platform administrators can create accounts. They receive no automatic access to other owners' data.
2. Uploads validate extension, declared MIME, file structure and size. Raw objects use UUID keys. A per-base content digest rejects duplicates. Each reindex increments the processing revision and snapshots the active splitting policy. Replacing source bytes requires a new upload.
3. Redis receives document IDs after commit. Workers atomically claim eligible jobs. An idle worker checks for missed notifications and 30-minute expired leases. Only the current run ID may publish results. Workers retry unexpected failures up to three attempts. Failed rows and history form a durable dead-letter list. Inspect `GET /api/v1/documents/{id}/history` and submit `POST /api/v1/documents/{id}/reindex` after correcting the cause.
4. Embeddings are batched in groups of 32 and repeated text is deduplicated within each document. Chunk and posting replacement is transactional. Only indexed documents participate in retrieval. The local process has no separate recovery worker, so use Redis for durable deployments.
5. The candidate query joins membership and applies base, document, collection and label restrictions. PostgreSQL uses exact pgvector cosine distance. SQLite scans normalized arrays. BM25 uses stored term frequencies, filtered corpus statistics, k1 of 1.2 and b of 0.75. Hybrid scores sum reciprocal ranks with a constant of 60. The cosine threshold applies only to dense candidates. Reranking changes order and preserves original lane scores.
6. Evidence is sent as numbered, untrusted JSON separately from the system policy. Remote output is buffered by line. Only lines with in-range citation identifiers are accepted. Missing evidence or unusable citations produce an explicit abstention. A valid identifier cannot guarantee that the claim follows from the passage. Review source excerpts for consequential decisions. External encoders and generation providers receive document text. Approve their data handling before enabling them.
7. Chats and experiment reports contain historical excerpts. Deleting source bytes stops future retrieval but does not erase prior answer or report snapshots. Delete the base to remove all dependent database records. Object storage and SQL commits are separate systems, so reconcile orphaned or missing objects after interrupted uploads or deletes. Treat backups as sensitive.

## Evaluation and benchmarks

An evaluation dataset is the array of cases submitted with a run. Every report persists questions, expected text, expected document IDs, rankings, answer, configuration, source revisions and per-case scores. Repeat an identical dataset while varying one parameter. Reindex before evaluating new chunking or encoder settings. Keep the corpus unchanged during a run. Prompt variants affect remote generation. The offline extractive path has no learned prompt behavior.

Document metrics use the first occurrence of each document in the top k chunks. Precision retains duplicate chunk occurrences. All aggregates are arithmetic means across cases.

| Metric | Definition |
| --- | --- |
| Recall@k | Fraction of distinct expected documents retrieved |
| MRR | Reciprocal rank of the first relevant document, zero on a miss |
| nDCG@k | Binary relevance discounted by `1/log2(rank + 1)`, divided by the ideal sum through `min(k, expected document count)` |
| Context precision | Fraction of returned chunks belonging to expected documents |
| Context recall | Fraction of reference-answer terms appearing in retrieved excerpts |
| Faithfulness proxy | Fraction of output terms present in retrieved excerpts |
| Answer relevance proxy | Term-set F1 between response and expected answer |

The three term-overlap measures use case-folded Unicode words with common English stop words removed. Empty denominators yield zero. These proxies can reward copied but misleading text and penalize valid paraphrases. They do not measure entailment.

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy app
uv run pytest -m "not integration and not external"
uv run pytest -m integration
uv run pytest --cov=app
```

Set `RAG_TEST_URL`, `RAG_TEST_EMAIL` and `RAG_TEST_PASSWORD` in a secure environment for a disposable deployment using an existing account. The smoke test uploads generated PDF and DOCX files, polls processing, exercises dense, lexical and hybrid search, verifies streaming responses and deletes its own temporary base.

```bash
uv run pytest -m external
uv run python scripts/benchmark.py --url "$RAG_TEST_URL" --documents 6 --requests 5 --top-k 3
```

The benchmark creates a private synthetic service registry, measures upload-to-index wall time including polling, reports per-document embedding timing, then measures serial retrieval, reranking and end-to-end chat latency. Add `--rerank` to compare enabled and disabled runs when a cross-encoder is configured. The script emits JSON lines with quality metrics and removes its temporary base. Each chat and evaluation may incur provider charges. Larger runs may hit the configured request budget. Report model versions, machine, corpus, cache state and concurrency with any published result.

## Monitoring

`/health` checks process liveness. `/ready` checks the database schema and configured Redis service. Bucket and model availability require an actual ingestion or inference probe. Scrape `/metrics` from the API on 8200 and the worker on 9200. Histograms use seconds. Token counters are word-count estimates. HTTP timings include response streaming. Inspect JSON logs by the response's `X-Request-ID` or the separate ingestion run ID and document ID. Restrict metrics and logs to trusted operators.

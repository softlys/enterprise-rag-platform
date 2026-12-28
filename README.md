# Folio · Enterprise RAG Platform

[![CI](https://github.com/softlys/enterprise-rag-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/softlys/enterprise-rag-platform/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB)
![TypeScript](https://img.shields.io/badge/TypeScript-Next.js-3178C6)
[![License](https://img.shields.io/badge/license-MIT-228063)](LICENSE)

Folio turns internal documents into a searchable knowledge base. Every answer links back to numbered excerpts. A retrieval inspector exposes why each chunk ranked, and an evaluation workspace lets a team compare competing configurations on the same questions.

![Folio assistant with an expanded source citation](docs/assets/chat.png)

*Playwright captured the running application with synthetic release policies and incident runbooks. The offline profile uses deterministic text features and cited sentence extraction. It requires no API key or model downloads.*

[Quick start](#quick-start) · [API examples](docs/api.md) · [Design](docs/architecture.md) · [Deployment](docs/operations.md) · [Security](SECURITY.md)

## From upload to answer

- **Ingest.** Accept PDF, DOCX, Markdown, TXT, HTML, CSV, XLSX and PPTX. Validate file structure, detect duplicate content and run a recoverable indexing job. Optional OCR handles scanned PDF pages.
- **Index.** Split by fixed width, recursive boundaries, tokens or paragraphs. Preserve page and location metadata. Reject queries over incompatible embedding spaces.
- **Retrieve.** Apply membership and document filters before scoring. Rank with pgvector cosine distance, BM25 or reciprocal rank fusion. Optionally apply a cross-encoder to the shortlist.
- **Answer.** Stream cited text, inspect source chunks, ask follow-ups and preserve feedback. The system abstains when no usable evidence survives.
- **Evaluate.** Save cases with reference text and expected documents. Inspect recall@k, MRR, nDCG@k, context precision and transparent overlap measures. [Metric definitions](backend/CONFIG.md#evaluation-and-benchmarks).

## Quick start

Install Git, Docker with Compose v2 or newer and a modern browser. Use Linux containers. The initial build downloads packages and service images. The default profile uses CPU only.

```bash
git clone https://github.com/softlys/enterprise-rag-platform.git
cd enterprise-rag-platform
cp .env.example .env
docker compose up --build -d
docker compose ps -a
curl -fsS http://127.0.0.1:8200/ready
```

On Windows use `Copy-Item .env.example .env` in PowerShell and `curl.exe`. Wait for the API and web health checks. The `initialize` and `migrate` containers exit successfully after completing their work. Readiness returns `{"status":"ready"}`.

1. Open [localhost:3200](http://localhost:3200) on a private machine. Create the first administrator with a unique password of at least 12 characters. Set `SETUP_TOKEN` before first launch on a shared host.
2. Create a knowledge base, then upload [Release policy.pdf](frontend/tests/fixtures/Release%20policy.pdf) and [Incident playbook.docx](frontend/tests/fixtures/Incident%20playbook.docx). Wait for **Indexed**. Open a file to inspect history and chunks.
3. In **Retrieval**, ask *When should we trigger a release rollback?* Compare hybrid with BM25. Ask the same question in **Assistant** and open the inline citations.
4. Run two **Evaluations** with identical cases and different retrieval settings. Follow the [illustrated walkthrough](docs/walkthrough.md) for a reproducible dataset and comparison.

The [REST explorer](http://127.0.0.1:8200/docs) exposes the [OpenAPI contract](http://127.0.0.1:8200/openapi.json). Run `python ops/check.py` from the repository root to verify the API, console, Grafana and Prometheus targets. `docker compose down` stops the stack and keeps named volumes.

## Console

| Knowledge bases | Document management |
| --- | --- |
| [![Knowledge bases](docs/assets/knowledge-bases.png)](docs/assets/knowledge-bases.png) | [![Files](docs/assets/documents.png)](docs/assets/documents.png) |
| **Processing history** | **Retrieval diagnostics** |
| [![Processing](docs/assets/processing.png)](docs/assets/processing.png) | [![Retrieval](docs/assets/retrieval.png)](docs/assets/retrieval.png) |

![Comparison dashboard showing two experiments on six synthetic cases](docs/assets/evaluations.png)

These runs illustrate comparison controls. Their configurations vary on more than one axis. Hold all but one variable fixed before drawing causal conclusions.

## Architecture

```mermaid
flowchart LR
  Browser --> Console[Next.js]
  Console --> API[FastAPI]
  Client[API client] --> API
  API --> PG[(PostgreSQL + pgvector)]
  API --> Redis
  API --> S3[(SeaweedFS S3)]
  Redis --> Worker[Ingestion worker]
  Worker --> S3
  Worker --> PG
  API --> Search[Dense and lexical retrieval]
  Search --> PG
  Search --> Gen[Extractive or external generator]
  Prometheus --> Worker
  Prometheus --> API
  Grafana --> Prometheus
```

### Data flow

```mermaid
sequenceDiagram
  participant U as User
  participant A as API
  participant W as Worker
  participant D as Index
  U->>A: Upload file
  A-->>U: Document ID and queued status
  A->>W: Notify after commit
  W->>D: Publish chunks, vectors and postings
  U->>A: Question and scope
  A->>D: Retrieve through membership filter
  D-->>A: Candidates with locations
  A-->>U: Answer events and source references
```

See [component boundaries and deployment topology](docs/architecture.md) and [configuration reference](backend/CONFIG.md).

| Path | Purpose |
| --- | --- |
| `backend/app/` | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, psycopg, pgvector, document parsers |
| `backend/migrations/` | Alembic schema history |
| `backend/tests/` | Domain tests, HTTP integration and opt-in service tests |
| `frontend/` | Next.js, React, TypeScript, Tailwind CSS and Playwright |
| `ops/` | Runtime initialization, Prometheus rules, Grafana provisioning |
| `docs/` | Screenshots, design decisions, API and operational guides |
| `.github/` | Quality gates, dependency updates and tag-triggered image publishing |

## Local development and tests

Use Python 3.12 with uv and Node.js 24 with npm. Stop the Compose stack first to free the ports. In one terminal run the API with SQLite and local object storage.

```bash
cd backend
uv sync --frozen --python 3.12
uv run alembic upgrade head
uv run uvicorn app.main:app --host 127.0.0.1 --port 8200 --no-access-log
```

In another terminal run `cd frontend`, `npm ci` and `npm run dev`. The first account is provisioned in the browser. Background tasks share the API process in this mode. For the full checks, stop the development web server and keep a disposable API running.

```bash
# From the repository root
cd backend
uv run ruff check .
uv run ruff format --check .
uv run mypy app
uv run pytest --cov=app --cov-report=term-missing
cd ../frontend
npm ci
npm run format:check
npm run lint
npm run typecheck
npm test
npm run build
npx playwright install chromium --only-shell
npm run test:e2e
```

Use a fresh API database for automatic administrator setup, or supply `E2E_EMAIL` and `E2E_PASSWORD` for a disposable initialized workspace. See [the test and performance guide](backend/CONFIG.md) for opt-in integration checks and the benchmark CLI.

## Operations and boundaries

- **Monitoring.** Open [Grafana](http://localhost:3201) as `admin`. Retrieve the generated password with `docker compose exec grafana cat /run/dash/password` and rotate it. Open **Dashboards → Operations**. Inspect [Prometheus targets](http://localhost:9092/targets) and [alert rules](ops/alerts.yml).
- **Security.** Loopback bindings support single-host development. Require TLS, secure cookies, a secret manager, private data services and an explicit retention policy before sharing a deployment. Read the [security checklist](SECURITY.md).
- **Performance.** Exact vector search and filtered BM25 favor verifiable rankings on modest collections. Benchmark representative corpora before adopting an approximate index. Lexical faithfulness and relevance scores cannot establish factual correctness.
- **Deployment.** Follow [startup, backup, restore and troubleshooting](docs/operations.md). External encoders, rerankers and generators require explicit configuration and may transmit document text.

## Roadmap

- Compare exact search against filtered approximate indexes on larger corpora.
- Add per-claim human review alongside lexical evaluation proxies.
- Support retention policies for historical citations and experiment reports.

## Contributing and license

Read [CONTRIBUTING.md](CONTRIBUTING.md), the [code of conduct](CODE_OF_CONDUCT.md) and the [changelog](CHANGELOG.md). Project code is available under the [MIT License](LICENSE). Dependencies and model weights carry their own terms. Review [PyMuPDF licensing](https://pymupdf.readthedocs.io/en/latest/about.html#license) before distribution.

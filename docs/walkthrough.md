# Folio walkthrough

Follow a release engineer investigating a failed rollout. The scenario and every document in these screenshots are synthetic. The screenshots come from the production Next.js build talking to a local FastAPI instance with SQLite, feature-hashing embeddings and extractive answers. The comparison illustrates the evaluation workflow. The measurements describe only this small dataset.

## 1. Set the scope

Open [Folio](http://localhost:3200) after following the [startup instructions](../README.md). Create the first administrator on a private deployment or sign in with an existing account. Choose **New base**, name it **Platform operations · Demo** and keep recursive chunking. The knowledge base is the permission boundary. To give another user read access, add a workspace account, open the base settings and select **Access → Viewer**.

![Knowledge bases, roles, document counts and indexed chunks](assets/knowledge-bases.png)

## 2. Upload source documents

Open the base and choose **Upload files**. Select [Release policy.pdf](../frontend/tests/fixtures/Release%20policy.pdf) and [Incident playbook.docx](../frontend/tests/fixtures/Incident%20playbook.docx). Click **Upload and index**. The screenshot includes five more synthetic documents seeded by the browser test. The status column reflects the API and refreshes while the document view is open.

![Indexed source files with collection and size information](assets/documents.png)

Select the PDF to inspect its processing history. A fast worker may finish before the first refresh. The history still records each transition. Open **Chunks** and find the error-rate threshold on the first page. **Metadata** lets an editor assign a collection or add string-valued labels. Reindexing creates another processing revision.

![Inspector with the four successful processing transitions](assets/processing.png)

## 3. Inspect the ranking

Open **Retrieval** and search for *When should we trigger a release rollback?* Start with **Hybrid · RRF**. Find the policy and the incident playbook. Compare the cosine and BM25 scores for a single result, then switch to BM25 alone. The values use different scales. Reciprocal rank fusion combines rank positions. A high retrieval score does not establish that the answer is correct.

![Retrieval settings, candidate count and individual scores](assets/retrieval.png)

## 4. Check an answer against its evidence

Open **Assistant** and ask the same question. The PDF specifies a 2% error threshold for five consecutive minutes. The playbook covers confirmed data loss. Select a numbered citation, expand the excerpt and use **Inspect chunk** to read the indexed text. Ask *How quickly must we acknowledge a P1 incident?* in the same conversation. Check the five-minute response target against the playbook. Try excluding that document with the composer filter to see how the available evidence changes.

![Conversation with numbered references and an expanded source](assets/chat.png)

## 5. Compare experiments

Choose **Evaluations → New run**. Enter a run name and select **Dense vector**. Add the cases below and select the corresponding expected documents. Run the evaluation, then create another run with **Reuse selected cases**. Change only the retrieval strategy to isolate the effect of fusion. Compare the aggregate metrics, expand an individual case and download the JSON **Report**.

![Two completed evaluations and case-level results](assets/evaluations.png)

The captured example deliberately compares two complete configurations, dense search at K = 1 with threshold 0.23 and hybrid search at K = 3 with threshold 0. The differences cannot be attributed to retrieval mode alone. The [six-case browser fixture](../frontend/tests/workspace.spec.ts) records both configurations. For controlled experiments, hold the documents, revisions, questions, K, threshold and model settings fixed except for the variable under study.

### Dataset format

Send a run to `POST /api/v1/bases/{base_id}/evaluations` with a bearer session. Retrieve the current document IDs from `GET /api/v1/bases/{base_id}/documents`. Replace the angle-bracket references below with IDs of indexed documents in that same base. Each case needs a question, a reference answer and one or more expected source IDs. A run accepts 1–50 cases.

```json
{
  "name": "Operations baseline",
  "mode": "dense",
  "top_k": 3,
  "candidates": 20,
  "threshold": 0,
  "rerank": false,
  "prompt_version": "v1",
  "cases": [
    {
      "question": "When should we trigger a release rollback?",
      "expected_answer": "Roll back if errors exceed 2% for five consecutive minutes or the deployment causes confirmed data loss.",
      "expected_document_ids": ["<release-policy-id>", "<incident-playbook-id>"]
    },
    {
      "question": "How quickly must we acknowledge a P1 incident?",
      "expected_answer": "Acknowledge every P1 incident within five minutes.",
      "expected_document_ids": ["<incident-playbook-id>"]
    }
  ]
}
```

The response contains the configuration, mean metrics and individual results with source excerpts. Inspect [the metric implementation](../backend/app/evaluation.py) before drawing conclusions. Recall, MRR and nDCG use ranked document identities. Context precision counts relevant chunks. Context recall, faithfulness and answer relevance are lexical proxies and cannot detect every contradiction.

## Verify the web console

Use Python 3.12 with uv, Node.js 24 and a fresh checkout. The following Bash commands keep the test database and uploads separate from your regular workspace. Use a disposable instance with default local providers, no Redis and no external object store. The browser test creates a random administrator password in memory and leaves the synthetic data in that instance. Start a new instance for a new run.

In the first terminal, from the repository root, start the API.

```bash
cd backend
uv sync --frozen --python 3.12
scratch="$(mktemp -d)"
export DATABASE_URL="sqlite:///$scratch/browser.db"
export STORAGE_PATH="$scratch/documents"
uv run alembic upgrade head
uv run uvicorn app.main:app --host 127.0.0.1 --port 8200
```

In a second terminal, from the repository root, leave port 3200 free for Playwright.

```bash
cd frontend
npm ci
npm run format:check
npm run lint
npm run typecheck
npm test
npm run build
npx playwright install chromium
npm run test:e2e
```

The browser test launches the standalone server, completes setup and sign-in, uploads the PDF and DOCX through the UI, checks processing, retrieves evidence, follows citations, submits feedback, checks the mobile source panel, compares two runs and deletes its conversation. A successful run reports one passing browser test. Use `CAPTURE_DOCS=1 npm run test:e2e` **in place of** the last command to regenerate the six PNG files. Capture mode rejects initialized workspaces.

For an existing disposable deployment, set `E2E_BASE_URL` to the web origin and provide `E2E_EMAIL` and `E2E_PASSWORD` through the process environment. If first-time setup requires a token, supply `E2E_SETUP_TOKEN`. To use an installed Google Chrome browser instead of the bundled Chromium, set `PLAYWRIGHT_CHANNEL=chrome`.

For interactive development use `npm run dev` with a separately initialized API. The Next.js server reads `API_ORIGIN`, defaulting to `http://127.0.0.1:8200`. It keeps the session in a same-site HttpOnly cookie. Set `COOKIE_SECURE=true` when serving the console over HTTPS. The browser never needs the embedding provider or inference provider credentials.

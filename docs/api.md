# Follow a request from upload to evaluation

This walkthrough uses the repository's synthetic [release policy](../frontend/tests/fixtures/Release%20policy.pdf) and [incident playbook](../frontend/tests/fixtures/Incident%20playbook.docx). Run the blocks in order in the same Bash session from the repository root. You need curl 7.82 or newer, Python 3 available as `python`, and the [running application](../README.md) with an existing user. Use the default local providers to avoid external inference costs.

The direct API uses bearer tokens. The browser handles its own session through a same-origin proxy. The commands below use a separate login and keep its bearer token out of the curl argument list. Run them in a development environment with shell tracing off.

## 1. Check readiness and sign in

```bash
set -euo pipefail
origin="${RAG_TEST_URL:-http://127.0.0.1:8200}"
api="$origin/api/v1"
curl -fsS "$origin/ready"
curl -fsS "$api/auth/status"

field() {
  python -c 'import json,sys; print(json.load(sys.stdin)[sys.argv[1]])' "$1"
}

token=$(
  python -c '
import getpass, json, os
email = os.getenv("RAG_TEST_EMAIL", "admin@example.test")
password = os.getenv("RAG_TEST_PASSWORD") or getpass.getpass(f"Password for {email}: ")
print(json.dumps({"email": email, "password": password}))
' | curl -fsS --json @- "$api/auth/login" | field access_token
)

request() {
  printf 'Authorization: Bearer %s\n' "$token" | curl -fsS --header @- "$@"
}
request "$api/auth/me"
```

Readiness should be `ready`. If `initialized` is false, complete administrator enrollment in the web console before signing in. The default email in this example is `admin@example.test`. Set `RAG_TEST_EMAIL` to an existing account's address before running the block. The login prompts for its password unless your test environment provides `RAG_TEST_PASSWORD`.

## 2. Create a base and upload both documents

```bash
base=$(request --json '{
  "name":"Operations lab - Demo",
  "description":"Synthetic release and incident procedures",
  "strategy":"recursive","chunk_size":640,"overlap":80
}' "$api/bases" | field id)
scope="$api/bases/$base"
policy=$(request -F 'file=@frontend/tests/fixtures/Release policy.pdf;type=application/pdf' \
  "$scope/documents" | field id)
playbook=$(request -F 'file=@frontend/tests/fixtures/Incident playbook.docx' \
  "$scope/documents" | field id)
printf 'Base %s\nPolicy %s\nPlaybook %s\n' "$base" "$policy" "$playbook"
```

Creating the base returns HTTP 201. Each upload returns HTTP 202 and its own document ID. Sending the same bytes again to the same base returns HTTP 409.

## 3. Observe ingestion and inspect a chunk

```bash
await_index() {
  local doc="$1" state
  for attempt in {1..60}; do
    state=$(request "$api/documents/$doc" | field status)
    printf '%s  %s\n' "$doc" "$state"
    case "$state" in
      indexed) return 0 ;;
      failed) request "$api/documents/$doc/history"; return 1 ;;
    esac
    sleep 2
  done
  echo "Timed out waiting for $doc" >&2
  return 1
}
await_index "$policy"
await_index "$playbook"
request "$api/documents/$policy/history" | python -m json.tool
request "$api/documents/$policy/chunks?limit=1" | python -m json.tool
```

History records `uploaded`, `queued`, `processing` and `indexed`, even when processing finishes before the first poll. After correcting a failed job, send `POST /api/v1/documents/{id}/reindex` and poll again. In the PDF chunk inspect the page, location and text. Those fields let you verify a citation later.

## 4. Search and stream a grounded response

```bash
request --json '{
  "question":"When should we trigger a release rollback?",
  "mode":"hybrid","top_k":3,"candidates":20
}' "$scope/search" | python -m json.tool

request --no-buffer --json '{
  "question":"When should we trigger a release rollback?",
  "mode":"hybrid","top_k":3,"candidates":20,"stream":true
}' "$scope/chat"
```

Search returns a ranked `sources` array with document and chunk IDs, source excerpts, scores and stage timings. Hybrid scores combine rank positions. Each server-sent event has a JSON `delta`, a final `result`, or an `error`. The final record holds the answer, source snapshots and conversation ID. Citation `[1]` refers to the first source. Inspect the PDF to verify the two percent threshold and the five-minute duration. To ask a follow-up, include the returned `conversation_id` in another chat request. To restrict retrieval, add `document_ids` to either request.

## 5. Compare retrieval modes

Keep both questions, document revisions, ranking depth and prompt fixed. The following requests change only the retrieval mode and the run label.

```bash
run_eval() {
  local mode="$1" payload
  payload=$(python - "$mode" "$policy" "$playbook" <<'PY'
import json, sys
mode, policy, playbook = sys.argv[1:]
print(json.dumps({
    "name": f"Operations lab / {mode}",
    "mode": mode, "top_k": 3, "candidates": 20,
    "prompt_version": "v1", "rerank": False,
    "cases": [
        {"question": "When should we trigger a release rollback?",
         "expected_answer": "Roll back if errors exceed 2% for five consecutive minutes or confirmed data loss occurs.",
         "expected_document_ids": [policy, playbook]},
        {"question": "How quickly must we acknowledge a P1 incident?",
         "expected_answer": "Acknowledge every P1 incident within five minutes.",
         "expected_document_ids": [playbook]}
    ]
}))
PY
)
  request --json "$payload" "$scope/evaluations" | field id
}
dense=$(run_eval dense)
hybrid=$(run_eval hybrid)
request "$scope/evaluations" | python -c '
import json,sys
for run in json.load(sys.stdin):
    if run["id"] in sys.argv[1:]:
        print(run["name"], json.dumps(run["metrics"], sort_keys=True))
' "$dense" "$hybrid"
request "$api/evaluations/$hybrid" | python -m json.tool
```

The report contains per-case rankings, generated answers, expected source IDs and aggregate scores. Two documents are enough to exercise the experiment workflow. They cannot establish that one retrieval strategy is better. Inspect [the metric definitions and limitations](../backend/CONFIG.md#evaluation-and-benchmarks), especially the lexical proxies for faithfulness and relevance.

## 6. Revoke the session

```bash
request -X POST "$api/auth/logout" -o /dev/null -w 'Logout HTTP %{http_code}\n'
unset token
```

Expect HTTP 204. The synthetic base and its reports remain available in the web console for comparison. To remove the lab later, delete only this new base from its settings.

The [OpenAPI document](http://127.0.0.1:8200/openapi.json) and [interactive reference](http://127.0.0.1:8200/docs) cover all routes. A 401 indicates an expired or invalid session. A 403 indicates an insufficient role. Inaccessible bases return 404. For 422 responses read the validation detail. A 429 requires waiting for the next rate-limit window. Include the response's `X-Request-ID` when tracing failures in API logs.

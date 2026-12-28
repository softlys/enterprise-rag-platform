import json
import secrets
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.auth import digest
from app.config import settings
from app.contracts import Search
from app.db import Audit, Document, Token, now, sessions
from app.jobs import process
from app.retrieval import retrieve
from app.storage import storage

pytestmark = pytest.mark.integration


async def test_authentication_and_expiration(admin, credentials):
    assert (await admin.post("auth/setup", json=credentials)).status_code == 409
    assert (await admin.get("auth/status")).json()["initialized"]
    assert (await admin.get("auth/me")).json()["role"] == "admin"
    key = admin.headers["authorization"].split()[1]
    with sessions.begin() as db:
        item = db.get(Token, digest(key))
        assert item and item.digest != key
        item.expires = now() - timedelta(days=1)
    assert (await admin.get("auth/me")).status_code == 401
    assert (
        await admin.post("auth/login", json={**credentials, "password": secrets.token_urlsafe(20)})
    ).status_code == 401
    session = await admin.post("auth/login", json=credentials)
    assert session.status_code == 200
    admin.headers["authorization"] = "Bearer " + session.json()["access_token"]
    assert (await admin.post("auth/logout")).status_code == 204
    assert (await admin.get("auth/me")).status_code == 401


async def test_rate_limit_setup_token_and_redaction(client, credentials, monkeypatch):
    from pydantic import SecretStr

    monkeypatch.setattr(settings, "setup_token", SecretStr("temporary-gate"))
    assert (await client.post("auth/setup", json=credentials)).status_code == 403
    response = await client.post("auth/setup", json={**credentials, "password": "too-short"})
    assert response.status_code == 422
    assert "too-short" not in response.text
    monkeypatch.setattr(settings, "requests_per_minute", 1)
    assert (await client.get("auth/status")).json()["requires_token"]
    assert (await client.get("auth/status")).status_code == 429


async def test_roles_and_revocation(admin, base, indexed):
    member = {"email": "member@example.test", "password": secrets.token_urlsafe(16)}
    created = (await admin.post("users", json=member)).json()
    headers = {
        "authorization": "Bearer "
        + (await admin.post("auth/login", json=member)).json()["access_token"]
    }
    question = {"question": "How often should we rotate encryption keys?"}
    assert (await admin.get("bases", headers=headers)).json() == []
    assert (
        await admin.post(f"bases/{base}/search", json=question, headers=headers)
    ).status_code == 404
    assert (await admin.get(f"documents/{indexed}/chunks", headers=headers)).status_code == 404
    assert (await admin.post("users", json=member, headers=headers)).status_code == 403
    with sessions() as db:
        assert retrieve(db, base, created["id"], Search(**question))["sources"] == []
    path = f"bases/{base}/members"
    invite = await admin.put(path, json={"email": member["email"], "role": "viewer"})
    assert invite.status_code == 200, invite.text
    assert len((await admin.get(path)).json()) == 2
    assert (await admin.delete(f"documents/{indexed}", headers=headers)).status_code == 403
    chat = await admin.post(f"bases/{base}/chat", json=question, headers=headers)
    assert chat.status_code == 200, chat.text
    saved = f"conversations/{chat.json()['conversation_id']}"
    assert (await admin.get(saved)).status_code == 404
    assert (await admin.get(saved, headers=headers)).status_code == 200
    assert (await admin.delete(f"{path}/{created['id']}")).status_code == 204
    assert (await admin.get(saved, headers=headers)).status_code == 404


async def test_ingestion_history_and_duplicate_detection(admin, base, indexed):
    resource = f"documents/{indexed}"
    history = (await admin.get(resource + "/history")).json()
    assert [row["status"] for row in history] == ["uploaded", "queued", "processing", "indexed"]
    process(indexed)
    assert len((await admin.get(resource + "/history")).json()) == 4
    other_name = ("different.txt", storage().read(indexed), "text/plain")
    duplicate = await admin.post(f"bases/{base}/documents", files={"file": other_name})
    assert duplicate.status_code == 409
    assert (await admin.patch(f"bases/{base}", json={"chunk_size": 64})).status_code == 422
    assert (
        await admin.patch(f"bases/{base}", json={"chunk_size": 64, "overlap": 12})
    ).status_code == 200
    assert (await admin.post(resource + "/reindex")).status_code == 202
    doc = (await admin.get(resource)).json()
    assert doc["version"] == 2
    assert doc["chunk_count"] == 2
    assert (await admin.get(f"bases/{base}")).json()["chunk_count"] == 2
    assert len((await admin.get(f"bases/{base}/documents")).json()) == 1
    assert len((await admin.get(resource + "/chunks?limit=1")).json()) == 1
    assert (await admin.delete(resource)).status_code == 204
    with pytest.raises(FileNotFoundError):
        storage().read(indexed)
    assert (await admin.get(resource)).status_code == 404
    assert (await admin.delete(f"bases/{base}")).status_code == 204
    with sessions() as db:
        assert db.get(Document, indexed) is None
        assert db.scalar(select(Audit).where(Audit.action == "document.deleted"))


async def test_corrupt_upload_visible_failure(admin, base):
    path = f"bases/{base}/documents"
    assert (
        await admin.post(path, files={"file": ("x.pdf", b"plain text", "application/pdf")})
    ).status_code == 422
    upload = await admin.post(path, files={"file": ("x.pdf", b"%PDF-not-a-pdf", "application/pdf")})
    resource = "documents/" + upload.json()["id"]
    status = (await admin.get(resource)).json()
    assert status["status"] == "failed" and status["error"]
    assert (await admin.post(resource + "/reindex")).status_code == 202
    assert len((await admin.get(resource + "/history")).json()) >= 7


@pytest.mark.parametrize("mode", ["bm25", "dense", "hybrid"])
async def test_retrieval_modes_and_metadata(admin, base, indexed, mode):
    config = {"mode": mode, "question": "Rotate encryption keys"}
    path = f"bases/{base}/search"
    result = await admin.post(path, json=config)
    assert result.status_code == 200, result.text
    source = result.json()["sources"][0]
    assert source["document_id"] == indexed and source["score"] > 0
    assert source["filename"] == "policy.txt" and "90 days" in source["excerpt"]
    assert source["chunk_id"] == (await admin.get(f"documents/{indexed}/chunks")).json()[0]["id"]
    filters = {"collection": "security", "metadata": {"topic": "keys"}}
    assert (await admin.post(path, json={**config, **filters})).json()["sources"] == []
    assert (await admin.patch(f"documents/{indexed}", json=filters)).status_code == 200
    assert (await admin.post(path, json={**config, **filters})).json()["sources"]
    assert (await admin.post(path, json={**config, "document_ids": ["unrelated"]})).json()[
        "sources"
    ] == []
    assert (await admin.post(path, json={**config, "rerank": True})).status_code == 422


async def test_embedding_mismatch_rejected(admin, base, indexed, monkeypatch):
    monkeypatch.setattr(settings, "embedding_dim", 512)
    q = {"question": "rotation keys"}
    assert (await admin.post(f"bases/{base}/search", json=q)).status_code == 409
    assert (await admin.post(f"bases/{base}/search", json={**q, "mode": "bm25"})).status_code == 200


async def test_stream_history_feedback_and_abstention(admin, base, indexed):
    question = {"question": "When do we rotate encryption keys?"}
    path = f"bases/{base}/chat"
    response = await admin.post(path, json={**question, "stream": True})
    assert response.headers["content-type"].startswith("text/event-stream"), response.text
    events = [
        json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")
    ]
    message = events[-1]["result"]
    assert "".join(e["delta"] for e in events[:-1]) == message["answer"]
    assert "90 days" in message["answer"] and "[1]" in message["answer"]
    assert message["sources"][0]["document_id"] == indexed
    conv = message["conversation_id"]
    assert (await admin.get(f"bases/{base}/conversations")).json()[0]["id"] == conv
    feedback = await admin.post(f"messages/{message['id']}/feedback", json={"value": 1})
    assert feedback.json()["feedback"] == 1
    follow = await admin.post(
        path, json={"question": "Who is the incident lead?", "conversation_id": conv}
    )
    assert follow.json()["diagnostics"]["history_used"]
    assert len((await admin.get("conversations/" + conv)).json()["messages"]) == 2
    assert (await admin.delete("conversations/" + conv)).status_code == 204
    assert (await admin.get("conversations/" + conv)).status_code == 404
    unrelated = await admin.post(path, json={"question": "Lunar cheese?", "mode": "bm25"})
    assert "insufficient" in unrelated.json()["answer"] and unrelated.json()["sources"] == []


async def test_evaluation_report_reproducibility(admin, base, indexed):
    data = {
        "name": "Offline baseline",
        "cases": [
            {
                "question": "How often rotate encryption keys?",
                "expected_answer": "90 days",
                "expected_document_ids": [indexed],
            }
        ],
    }
    path = f"bases/{base}/evaluations"
    result = await admin.post(path, json=data)
    assert result.status_code == 201, result.text
    report = result.json()
    assert report["metrics"]["recall"] == report["metrics"]["mrr"] == report["metrics"]["ndcg"] == 1
    assert report["results"][0]["sources"][0]["document_id"] == indexed
    assert report["config"]["documents"][0]["version"] == 1
    assert (await admin.get(path)).json() == [report]
    assert (await admin.get("evaluations/" + report["id"])).json() == report
    data["cases"][0]["expected_document_ids"] = ["foreign"]
    assert (await admin.post(path, json=data)).status_code == 422


async def test_operational_endpoints(admin):
    for path in ("/health", "/ready", "/metrics", "/openapi.json"):
        response = await admin.get("http://test" + path)
        assert response.status_code == 200 and response.headers["x-request-id"]

"""Always use an isolated database, even if a deployment .env exists."""

import os
import secrets
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

temp = tempfile.TemporaryDirectory()
os.environ.update(
    DATABASE_URL="sqlite:///" + (Path(temp.name) / "test.db").as_posix(),
    STORAGE_PATH=temp.name,
    REDIS_URL="",
    S3_ENDPOINT="",
    SETUP_TOKEN="",
    EMBEDDING_PROVIDER="hash",
    EMBEDDING_MODEL="hash-v1",
    EMBEDDING_DIM="384",
    LLM_PROVIDER="extractive",
    RERANKER_MODEL="",
    REQUESTS_PER_MINUTE="300",
)


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    from app.db import Base, engine
    from app.main import app, limits

    limits.counter.clear()
    Base.metadata.create_all(engine)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/"
    ) as c:
        yield c
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def credentials():
    return {"email": "admin@example.test", "password": secrets.token_urlsafe(24)}


@pytest.fixture
async def admin(client, credentials):
    result = await client.post("auth/setup", json=credentials)
    assert result.status_code == 201, result.text
    client.headers["authorization"] = "Bearer " + result.json()["access_token"]
    return client


@pytest.fixture
async def base(admin):
    response = await admin.post("bases", json={"name": "SRE runbooks"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.fixture
async def indexed(admin, base):
    response = await admin.post(
        f"bases/{base}/documents",
        files={
            "file": (
                "policy.txt",
                b"Rotate encryption keys every 90 days. Escalate to the incident lead.",
                "text/plain",
            )
        },
    )
    assert response.status_code == 202, response.text
    key = response.json()["id"]
    result = (await admin.get(f"documents/{key}")).json()
    assert result["status"] == "indexed", result
    return key

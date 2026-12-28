"""Opt-in black-box test. Only a disposable test knowledge base is modified."""

import os
from io import BytesIO
from time import monotonic, sleep
from uuid import uuid4

import httpx
import pymupdf
import pytest
from docx import Document

pytestmark = pytest.mark.external


@pytest.mark.skipif(not os.getenv("RAG_TEST_URL"), reason="Set RAG_TEST_URL and test credentials")
def test_deployed_stack():
    url = os.environ["RAG_TEST_URL"].rstrip("/")
    with httpx.Client(base_url=url + "/api/v1/", timeout=120) as client:
        client.get(url + "/ready").raise_for_status()
        auth = client.post(
            "auth/login",
            json={
                "email": os.environ["RAG_TEST_EMAIL"],
                "password": os.environ["RAG_TEST_PASSWORD"],
            },
        )
        client.headers["authorization"] = "Bearer " + auth.raise_for_status().json()["access_token"]
        base = (
            client.post("bases", json={"name": "Smoke " + str(uuid4())})
            .raise_for_status()
            .json()["id"]
        )
        try:
            pdf = pymupdf.open()
            pdf.new_page().insert_text((60, 60), "Emergency recovery requires two approvals.")
            pdf_content = pdf.tobytes()
            pdf.close()
            doc = Document()
            doc.add_paragraph("Cloud keys rotate every ninety days.")
            buffer = BytesIO()
            doc.save(buffer)
            for name, data, term in [
                ("policy.pdf", pdf_content, "recovery"),
                ("keys.docx", buffer.getvalue(), "rotate"),
            ]:
                key = (
                    client.post(f"bases/{base}/documents", files={"file": (name, data)})
                    .raise_for_status()
                    .json()["id"]
                )
                deadline = monotonic() + 120
                while monotonic() < deadline:
                    state = client.get(f"documents/{key}").raise_for_status().json()
                    if state["status"] in ("failed", "indexed"):
                        break
                    sleep(2)
                assert state["status"] == "indexed", state
                for mode in ("dense", "bm25", "hybrid"):
                    result = client.post(
                        f"bases/{base}/search",
                        json={"question": term, "mode": mode, "document_ids": [key]},
                    )
                    assert result.raise_for_status().json()["sources"][0]["document_id"] == key
                chat = client.post(
                    f"bases/{base}/chat",
                    json={"question": term, "stream": True, "document_ids": [key]},
                )
                assert "text/event-stream" in chat.raise_for_status().headers["content-type"]
                assert '"result"' in chat.text and key in chat.text
        finally:
            client.delete(f"bases/{base}").raise_for_status()
            client.post("auth/logout").raise_for_status()

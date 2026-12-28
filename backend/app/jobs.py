"""Durable job state in the database with Redis wake-ups and stale lease recovery."""

from collections import Counter
from datetime import timedelta
from functools import lru_cache
from time import perf_counter

from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import and_, delete, insert, or_, select, update
from sqlalchemy.orm import Session

from . import observability as obs
from .config import settings
from .contracts import Split
from .db import Chunk, Document, History, Posting, now, sessions, uid
from .documents import InvalidFile, parse
from .embeddings import ProviderError, embed, terms
from .storage import storage

QUEUE = "rag:ingest"
LEASE_MINUTES = 30


@lru_cache(maxsize=1)
def redis_client() -> Redis:
    return Redis.from_url(
        settings.redis_url, decode_responses=True, socket_timeout=8, socket_connect_timeout=3
    )


def notify(document_id: str) -> None:
    if settings.redis_url:
        try:
            redis_client().rpush(QUEUE, document_id)
        except RedisError:
            obs.emit("queue.notification_failed", document_id=document_id)


def transition(db: Session, doc: Document, status: str, detail: str = "") -> None:
    doc.status = status
    db.add(History(document_id=doc.id, status=status, detail=detail))


def eligible():
    return or_(
        Document.status == "queued",
        and_(
            Document.status == "processing",
            Document.claimed_at < now() - timedelta(minutes=LEASE_MINUTES),
        ),
    )


def next_job() -> str | None:
    with sessions() as db:
        return db.scalar(
            select(Document.id).where(eligible()).order_by(Document.created_at).limit(1)
        )


def claim(document_id: str, run_id: str) -> Document | None:
    with sessions.begin() as db:
        doc = db.scalar(
            update(Document)
            .where(Document.id == document_id, eligible())
            .values(
                status="processing", claimed_at=now(), run_id=run_id, attempts=Document.attempts + 1
            )
            .returning(Document)
        )
        if doc:
            transition(db, doc, "processing", f"Attempt {doc.attempts}")
        return doc


def current(db: Session, doc: Document) -> Document | None:
    return db.scalar(
        select(Document)
        .where(Document.id == doc.id, Document.run_id == doc.run_id)
        .with_for_update()
    )


@obs.ingestion.time()
def process(document_id: str) -> None:
    run_id = uid()
    obs.trace.set(run_id)
    doc = claim(document_id, run_id)
    if doc is None:
        return
    try:
        pieces, props = parse(doc.filename, storage().read(doc.id), Split(**doc.split))
        start = perf_counter()
        vectors = embed([piece.text for piece in pieces])
        props["embedding_ms"] = round((perf_counter() - start) * 1000, 3)
        with sessions.begin() as db:
            target = current(db, doc)
            if not target:
                return
            db.execute(delete(Chunk).where(Chunk.document_id == doc.id))
            postings: list[dict[str, str | int]] = []
            for pos, (section, vector) in enumerate(zip(pieces, vectors, strict=True)):
                freqs = Counter(terms(section.text))
                chunk = Chunk(
                    id=uid(),
                    document_id=doc.id,
                    position=pos,
                    page=section.page,
                    location=section.location,
                    text=section.text,
                    length=sum(freqs.values()),
                    embedding=vector,
                )
                db.add(chunk)
                postings.extend(
                    {"chunk_id": chunk.id, "term": term, "frequency": n}
                    for term, n in freqs.items()
                )
                if len(postings) >= 5000 or pos == len(pieces) - 1:
                    db.flush()
                    if postings:
                        db.execute(insert(Posting), postings)
                        postings.clear()
            target.properties = props
            target.fingerprint = settings.fingerprint
            target.chunk_count = len(pieces)
            target.error = None
            target.run_id = None
            transition(db, target, "indexed", f"Revision {doc.version} · {len(pieces)} chunks")
        obs.emit("ingestion.indexed", document_id=doc.id, chunks=len(pieces))
    except Exception as exc:
        obs.failed.inc()
        message = (
            str(exc)
            if isinstance(exc, (InvalidFile, ProviderError))
            else f"{type(exc).__name__} while processing document"
        )
        obs.emit("ingestion.error", document_id=doc.id, reason=message)
        retry = bool(settings.redis_url) and doc.attempts < 3 and not isinstance(exc, InvalidFile)
        with sessions.begin() as db:
            target = current(db, doc)
            if target:
                target.error = message
                target.run_id = None
                transition(db, target, "queued" if retry else "failed", message)
        if retry:
            notify(doc.id)

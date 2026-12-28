"""Permission-filtered exact cosine and BM25 retrieval with reciprocal rank fusion."""

import math
from collections import Counter
from time import perf_counter
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import observability as obs
from .config import settings
from .contracts import Search
from .db import Chunk, Document, Member
from .embeddings import ProviderError, embed, rerank, terms

Scores = dict[str, float]
# Stop words are used only for lexical ranking and extractive sentence selection.
STOP = frozenset(
    "a an and are as at be by can do does for from how i in is it of on or that the this to was we what when where which who why with".split()
)


def keywords(text: str) -> set[str]:
    return set(terms(text)) - STOP


def visible(base_id: str, user_id: str, query: Search):
    # Recheck membership in SQL so a direct service call never bypasses authorization.
    visible_docs = (
        select(Document.id)
        .join(Member, Member.base_id == Document.base_id)
        .where(Member.user_id == user_id, Document.base_id == base_id, Document.status == "indexed")
    )
    if query.document_ids:
        visible_docs = visible_docs.where(Document.id.in_(query.document_ids))
    if query.collection:
        visible_docs = visible_docs.where(Document.collection == query.collection)
    for key, value in query.metadata.items():
        visible_docs = visible_docs.where(Document.labels[key].as_string() == value)
    return visible_docs


def best(scores: Scores, k: int) -> Scores:
    return {i: scores[i] for i in sorted(scores, key=lambda i: (-scores[i], i))[:k]}


def cosine(db: Session, docs, query: Search) -> Scores:
    incompatible = db.scalar(
        select(Document.id)
        .where(Document.id.in_(docs), Document.fingerprint != settings.fingerprint)
        .limit(1)
    )
    if incompatible:
        raise HTTPException(
            409, "This index uses a different embedding configuration. Reindex before searching"
        )
    vector = embed([query.question])[0]
    if db.get_bind().dialect.name == "postgresql":
        distance = Chunk.embedding.cosine_distance(vector)
        stmt = (
            select(Chunk.id, distance)
            .where(Chunk.document_id.in_(docs))
            .order_by(distance, Chunk.id)
            .limit(query.candidates)
        )
        return {key: 1.0 - d for key, d in db.execute(stmt) if 1.0 - d > query.threshold}
    stmt = select(Chunk.id, Chunk.embedding).where(Chunk.document_id.in_(docs))
    scores = {}
    for key, embedding in db.execute(stmt).yield_per(256):
        score = math.sumprod(vector, embedding)
        if score > query.threshold:
            scores[key] = score
    return best(scores, query.candidates)


def bm25(db: Session, docs, query: Search) -> Scores:
    from .db import Posting

    words = sorted(keywords(query.question))[:128]
    if not words:
        return {}
    count, avg = db.execute(
        select(func.count(Chunk.id), func.avg(Chunk.length)).where(Chunk.document_id.in_(docs))
    ).one()
    if not count or not avg:
        return {}
    matched = (
        select(Posting.chunk_id, Posting.term, Posting.frequency, Chunk.length)
        .join(Chunk, Chunk.id == Posting.chunk_id)
        .where(Chunk.document_id.in_(docs), Posting.term.in_(words))
    )
    rows = db.execute(matched).all()
    df = Counter(row.term for row in rows)
    k, b = 1.2, 0.75
    scores: Scores = {}
    for key, term, tf, length in rows:
        idf = math.log1p((count - df[term] + 0.5) / (df[term] + 0.5))
        score = idf * tf * (k + 1) / (tf + k * (1 - b + b * length / float(avg)))
        scores[key] = scores.get(key, 0) + score
    return best(scores, query.candidates)


def fuse(lanes: list[Scores], limit: int) -> Scores:
    combined: Scores = {}
    for ranking in lanes:
        for i, key in enumerate(ranking, 1):
            combined[key] = combined.get(key, 0) + 1 / (60 + i)
    return best(combined, limit)


def retrieve(db: Session, base_id: str, user_id: str, query: Search) -> dict[str, Any]:
    start = perf_counter()
    if query.rerank and not settings.reranker_model:
        raise ProviderError("Configure RERANKER_MODEL and the ml extra to enable reranking")
    docs = visible(base_id, user_id, query)
    dense = cosine(db, docs, query) if query.mode != "bm25" else {}
    lexical = bm25(db, docs, query) if query.mode != "dense" else {}
    ranking = (
        fuse([dense, lexical], query.candidates) if query.mode == "hybrid" else dense or lexical
    )
    stmt = (
        select(Chunk, Document.filename)
        .join(Document)
        .where(Chunk.id.in_(ranking), Chunk.document_id.in_(docs))
    )
    rows = {chunk.id: (chunk, name) for chunk, name in db.execute(stmt)}
    ids = [key for key in ranking if key in rows]
    elapsed = perf_counter() - start
    obs.retrieval.observe(elapsed)
    reranked: Scores = {}
    extra = 0.0
    if query.rerank and ids:
        start = perf_counter()
        reranked = dict(
            zip(ids, rerank(query.question, [rows[i][0].text for i in ids]), strict=True)
        )
        ids = list(best(reranked, query.top_k))
        extra = perf_counter() - start
    sources = []
    for key in ids[: query.top_k]:
        chunk, name = rows[key]
        sources.append(
            {
                "chunk_id": key,
                "document_id": chunk.document_id,
                "filename": name,
                "page": chunk.page,
                "location": chunk.location,
                "excerpt": chunk.text,
                "score": ranking[key],
                "dense_score": dense.get(key),
                "bm25_score": lexical.get(key),
                "rerank_score": reranked.get(key),
            }
        )
    obs.results.inc(len(sources))
    return {
        "sources": sources,
        "diagnostics": {
            "retrieval_ms": round(elapsed * 1000, 3),
            "rerank_ms": round(extra * 1000, 3),
            "candidates": len(rows),
            "mode": query.mode,
            "embedding_model": settings.fingerprint,
            "reranker_model": settings.reranker_model if query.rerank else None,
        },
    }

import json
from collections.abc import Iterator
from time import perf_counter
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import DB, Actor, audit, require
from .config import settings
from .contracts import Chat, Evaluation, Feedback, Search
from .db import Conversation, Document, Experiment, Message, User, iso, uid
from .embeddings import ProviderError
from .evaluation import aggregate, measure
from .generation import generate, prepare
from .library import library, split_config
from .retrieval import retrieve

router = APIRouter(tags=["Retrieval and generation"])


def conversation(db: Session, user: User, key: str) -> Conversation:
    item = db.get(Conversation, key)
    if not item or item.user_id != user.id:
        raise HTTPException(404, "Conversation not found")
    require(db, user, item.base_id)
    return item


def conversation_view(item: Conversation):
    return {"id": item.id, "title": item.title, "created_at": iso(item.created_at)}


def message_view(item: Message):
    return {
        "id": item.id,
        "conversation_id": item.conversation_id,
        "question": item.question,
        "answer": item.answer,
        "sources": item.sources,
        "diagnostics": item.diagnostics,
        "feedback": item.feedback,
        "created_at": iso(item.created_at),
    }


def experiment_view(run: Experiment):
    return {
        "id": run.id,
        "name": run.name,
        "created_at": iso(run.created_at),
        "config": run.config,
        "metrics": run.metrics,
        "results": run.results,
    }


@router.post("/bases/{base_id}/search")
def search(base_id: str, payload: Search, db: DB, user: Actor):
    require(db, user, base_id)
    output = retrieve(db, base_id, user.id, payload)
    audit(db, user, "retrieval.search", base_id)
    db.commit()
    return output


@router.get("/bases/{base_id}/conversations")
def conversations(base_id: str, db: DB, user: Actor):
    require(db, user, base_id)
    return [
        conversation_view(c)
        for c in db.scalars(
            select(Conversation)
            .where(Conversation.base_id == base_id, Conversation.user_id == user.id)
            .order_by(Conversation.created_at.desc())
        )
    ]


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str, db: DB, user: Actor):
    item = conversation(db, user, conversation_id)
    rows = db.scalars(
        select(Message).where(Message.conversation_id == item.id).order_by(Message.created_at)
    )
    return {**conversation_view(item), "messages": [message_view(m) for m in rows]}


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str, db: DB, user: Actor) -> None:
    item = conversation(db, user, conversation_id)
    db.delete(item)
    audit(db, user, "conversation.deleted", item.id)
    db.commit()


@router.post("/messages/{message_id}/feedback")
def feedback(message_id: str, payload: Feedback, db: DB, user: Actor):
    item = db.get(Message, message_id)
    if not item:
        raise HTTPException(404, "Message not found")
    conversation(db, user, item.conversation_id)
    item.feedback = payload.value
    audit(db, user, "message.feedback", item.id)
    db.commit()
    return message_view(item)


def sse(events: Iterator[dict[str, Any]]) -> Iterator[str]:
    try:
        for event in events:
            yield "data: " + json.dumps(event) + "\n\n"
    except ProviderError as error:
        yield "data: " + json.dumps({"error": str(error)}) + "\n\n"
    except Exception:
        yield 'data: {"error":"Could not finish saving the answer"}\n\n'


@router.post("/bases/{base_id}/chat", responses={200: {"content": {"text/event-stream": {}}}})
def chat(base_id: str, payload: Chat, db: DB, user: Actor):
    start = perf_counter()
    require(db, user, base_id)
    history: list[str] = []
    if payload.conversation_id:
        item = conversation(db, user, payload.conversation_id)
        if item.base_id != base_id:
            raise HTTPException(404, "Conversation not found")
        history = list(
            db.scalars(
                select(Message.question)
                .where(Message.conversation_id == item.id)
                .order_by(Message.created_at.desc())
                .limit(2)
            )
        )[::-1]
    else:
        item = Conversation(
            id=uid(), user_id=user.id, base_id=base_id, title=payload.question[:100]
        )
    question = payload.question
    if history and len(question.split()) <= 8:
        question = question + "\n" + history[-1][:256]
    result = retrieve(db, base_id, user.id, payload.model_copy(update={"question": question}))
    packet = prepare(payload.question, history, result["sources"], payload.prompt_version)
    diagnostics = result["diagnostics"]
    diagnostics.update(prompt_version=payload.prompt_version, history_used=bool(history))
    db.commit()  # Avoid holding a pooled connection while waiting for the model.

    def events() -> Iterator[dict[str, Any]]:
        fragments = []
        for delta in generate(packet, diagnostics):
            fragments.append(delta)
            yield {"delta": delta}
        require(db, user, base_id)
        if not payload.conversation_id:
            db.add(item)
            db.flush()
        diagnostics["total_ms"] = round((perf_counter() - start) * 1000, 3)
        message = Message(
            conversation_id=item.id,
            question=payload.question,
            answer="".join(fragments),
            sources=packet.sources,
            diagnostics=diagnostics,
        )
        db.add(message)
        audit(db, user, "chat.answered", item.id)
        db.commit()
        yield {"result": message_view(message)}

    if payload.stream:
        return StreamingResponse(
            sse(events()),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    for event in events():
        if "result" in event:
            return event["result"]
    raise HTTPException(502, "Generation did not finish")


@router.post("/bases/{base_id}/evaluations", status_code=201, tags=["Evaluation"])
def evaluate(base_id: str, payload: Evaluation, db: DB, user: Actor):
    require(db, user, base_id, "editor")
    docs = db.execute(
        select(Document.id, Document.version, Document.fingerprint, Document.split).where(
            Document.base_id == base_id, Document.status == "indexed"
        )
    ).all()
    indexed = {row.id for row in docs}
    if any(not set(case.expected_document_ids) <= indexed for case in payload.cases):
        raise HTTPException(422, "Expected documents must be indexed in this knowledge base")
    options = payload.model_dump(exclude={"cases", "name"})
    config = {
        **options,
        **split_config(library(db, base_id)),
        "embedding_model": settings.fingerprint,
        "generation_provider": settings.llm_provider,
        "llm_model": settings.llm_model,
        "reranker_model": settings.reranker_model if payload.rerank else None,
        "documents": [
            {"id": d.id, "version": d.version, "split": d.split, "fingerprint": d.fingerprint}
            for d in docs
        ],
    }
    results = []
    for case in payload.cases:
        result = retrieve(db, base_id, user.id, Search(question=case.question, **options))
        packet = prepare(case.question, [], result["sources"], payload.prompt_version)
        db.commit()
        answer = "".join(generate(packet, result["diagnostics"]))
        results.append(
            {
                **case.model_dump(),
                "answer": answer,
                "sources": result["sources"],
                "diagnostics": result["diagnostics"],
                "metrics": measure(case, result["sources"], answer, payload.top_k),
            }
        )
    require(db, user, base_id, "editor")
    run = Experiment(
        name=payload.name,
        base_id=base_id,
        config=config,
        metrics=aggregate(results),
        results=results,
    )
    db.add(run)
    audit(db, user, "evaluation.completed", base_id)
    db.commit()
    return experiment_view(run)


@router.get("/bases/{base_id}/evaluations", tags=["Evaluation"])
def evaluations(base_id: str, db: DB, user: Actor):
    require(db, user, base_id)
    runs = db.scalars(
        select(Experiment)
        .where(Experiment.base_id == base_id)
        .order_by(Experiment.created_at.desc())
    )
    return [experiment_view(run) for run in runs]


@router.get("/evaluations/{run_id}", tags=["Evaluation"])
def report(run_id: str, db: DB, user: Actor):
    run = db.get(Experiment, run_id)
    if not run:
        raise HTTPException(404, "Evaluation not found")
    require(db, user, run.base_id)
    return experiment_view(run)

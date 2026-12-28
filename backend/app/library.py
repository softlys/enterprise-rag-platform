import hashlib

from fastapi import APIRouter, BackgroundTasks, HTTPException, UploadFile
from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .auth import DB, Actor, audit, require
from .config import settings
from .contracts import CreateBase, EditBase, EditDocument, Invite, Split
from .db import Chunk, Document, History, Library, Member, User, iso, uid
from .documents import InvalidFile, validate
from .jobs import notify, process, transition
from .storage import storage

router = APIRouter(tags=["Knowledge bases"])


def library(db: Session, key: str) -> Library:
    item = db.get(Library, key)
    if not item:
        raise HTTPException(404, "Knowledge base not found")
    return item


def base_view(db: Session, item: Library, role: str):
    count, chunks = db.execute(
        select(func.count(Document.id), func.sum(Document.chunk_count)).where(
            Document.base_id == item.id
        )
    ).one()
    return {
        "id": item.id,
        "name": item.name,
        "description": item.description,
        "strategy": item.strategy,
        "chunk_size": item.chunk_size,
        "overlap": item.overlap,
        "role": role,
        "document_count": count,
        "chunk_count": chunks or 0,
        "created_at": iso(item.created_at),
    }


def split_config(item: Library):
    return Split.model_validate(item, from_attributes=True).model_dump()


@router.get("/bases")
def bases(db: DB, user: Actor):
    rows = db.execute(
        select(Library, Member.role)
        .join(Member)
        .where(Member.user_id == user.id)
        .order_by(Library.created_at.desc())
    )
    return [base_view(db, base, role) for base, role in rows]


@router.post("/bases", status_code=201)
def create(payload: CreateBase, db: DB, user: Actor):
    item = Library(**payload.model_dump())
    db.add(item)
    db.flush()
    db.add(Member(base_id=item.id, user_id=user.id, role="owner"))
    audit(db, user, "base.created", item.id)
    db.commit()
    return base_view(db, item, "owner")


@router.get("/bases/{base_id}")
def get_base(base_id: str, db: DB, user: Actor):
    role = require(db, user, base_id)
    return base_view(db, library(db, base_id), role)


@router.patch("/bases/{base_id}")
def edit_base(base_id: str, payload: EditBase, db: DB, user: Actor):
    require(db, user, base_id, "owner")
    item = library(db, base_id)
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(item, field, value)
    try:
        split_config(item)
    except ValidationError as error:
        raise HTTPException(422, "Overlap must be smaller than chunk size") from error
    audit(db, user, "base.updated", base_id)
    db.commit()
    return base_view(db, item, "owner")


@router.delete("/bases/{base_id}", status_code=204)
def delete_base(base_id: str, db: DB, user: Actor) -> None:
    require(db, user, base_id, "owner")
    item = library(db, base_id)
    for key in db.scalars(select(Document.id).where(Document.base_id == base_id)):
        storage().delete(key)
    db.delete(item)
    audit(db, user, "base.deleted", base_id)
    db.commit()


@router.get("/bases/{base_id}/members")
def members(base_id: str, db: DB, user: Actor):
    require(db, user, base_id, "owner")
    return [
        dict(row)
        for row in db.execute(
            select(User.id, User.email, Member.role).join(Member).where(Member.base_id == base_id)
        ).mappings()
    ]


@router.put("/bases/{base_id}/members")
def invite(base_id: str, payload: Invite, db: DB, user: Actor):
    require(db, user, base_id, "owner")
    invited = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not invited:
        raise HTTPException(404, "User not registered")
    if invited.id == user.id:
        raise HTTPException(409, "Owners cannot change their own role")
    db.merge(Member(user_id=invited.id, base_id=base_id, role=payload.role))
    audit(db, user, "membership." + payload.role, base_id + "/" + invited.id)
    db.commit()
    return {"id": invited.id, "email": invited.email, "role": payload.role}


@router.delete("/bases/{base_id}/members/{user_id}", status_code=204)
def remove_member(base_id: str, user_id: str, db: DB, user: Actor) -> None:
    require(db, user, base_id, "owner")
    if user_id == user.id:
        raise HTTPException(409, "Owner cannot be removed")
    db.execute(delete(Member).where(Member.user_id == user_id, Member.base_id == base_id))
    audit(db, user, "membership.removed", base_id + "/" + user_id)
    db.commit()


def document_view(doc: Document):
    return {
        "id": doc.id,
        "base_id": doc.base_id,
        "filename": doc.filename,
        "status": doc.status,
        "size_bytes": doc.size_bytes,
        "chunk_count": doc.chunk_count,
        "version": doc.version,
        "created_at": iso(doc.created_at),
        "error": doc.error,
        "collection": doc.collection,
        "metadata": doc.labels,
        "properties": doc.properties,
        "split": doc.split,
        "embedding_model": doc.fingerprint,
    }


def document(db: Session, user: User, key: str, access: str = "viewer") -> Document:
    doc = db.get(Document, key)
    if not doc:
        raise HTTPException(404, "Document not found")
    require(db, user, doc.base_id, access)
    return doc


@router.get("/bases/{base_id}/documents")
def documents(base_id: str, db: DB, user: Actor):
    require(db, user, base_id)
    return [
        document_view(d)
        for d in db.scalars(
            select(Document).where(Document.base_id == base_id).order_by(Document.created_at.desc())
        )
    ]


def schedule(tasks: BackgroundTasks, doc: Document) -> None:
    if settings.redis_url:
        notify(doc.id)
    else:
        tasks.add_task(process, doc.id)


@router.post("/bases/{base_id}/documents", status_code=202)
def upload(base_id: str, file: UploadFile, db: DB, user: Actor, tasks: BackgroundTasks):
    require(db, user, base_id, "editor")
    limit = settings.upload_mb * 1024**2
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, "Upload too large")
    name = file.filename or ""
    try:
        validate(name, file.content_type or "", data)
    except InvalidFile as error:
        raise HTTPException(422, str(error)) from error
    doc = Document(
        id=uid(),
        base_id=base_id,
        digest=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        filename=name,
        status="uploaded",
        split=split_config(library(db, base_id)),
    )
    db.add(doc)
    try:
        db.flush()
    except IntegrityError as error:
        raise HTTPException(409, "Duplicate content in this knowledge base") from error
    transition(db, doc, "uploaded")
    storage().write(doc.id, data)
    try:
        transition(db, doc, "queued")
        audit(db, user, "document.uploaded", doc.id)
        db.commit()
    except Exception:
        storage().delete(doc.id)
        raise
    schedule(tasks, doc)
    return document_view(doc)


@router.get("/documents/{document_id}")
def get_document(document_id: str, db: DB, user: Actor):
    return document_view(document(db, user, document_id))


@router.patch("/documents/{document_id}")
def edit_document(document_id: str, payload: EditDocument, db: DB, user: Actor):
    doc = document(db, user, document_id, "editor")
    if payload.metadata is not None:
        doc.labels = payload.metadata
    if payload.collection is not None:
        doc.collection = payload.collection
    audit(db, user, "document.updated", document_id)
    db.commit()
    return document_view(doc)


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: str, db: DB, user: Actor) -> None:
    doc = document(db, user, document_id, "editor")
    storage().delete(doc.id)
    db.delete(doc)
    audit(db, user, "document.deleted", document_id)
    db.commit()


@router.post("/documents/{document_id}/reindex", status_code=202)
def reindex(document_id: str, db: DB, user: Actor, tasks: BackgroundTasks):
    doc = document(db, user, document_id, "editor")
    db.refresh(doc, with_for_update=True)
    if doc.status in ("processing", "queued"):
        return document_view(doc)
    doc.version += 1
    doc.split = split_config(library(db, doc.base_id))
    doc.attempts = 0
    doc.error = None
    transition(db, doc, "queued", f"Revision {doc.version}")
    audit(db, user, "document.reindexed", doc.id)
    db.commit()
    schedule(tasks, doc)
    return document_view(doc)


@router.get("/documents/{document_id}/history")
def history(document_id: str, db: DB, user: Actor):
    document(db, user, document_id)
    return [
        {"status": h.status, "created_at": iso(h.created_at), "detail": h.detail}
        for h in db.scalars(
            select(History).where(History.document_id == document_id).order_by(History.created_at)
        )
    ]


@router.get("/documents/{document_id}/chunks")
def chunks(document_id: str, db: DB, user: Actor, offset: int = 0, limit: int = 1000):
    document(db, user, document_id)
    stmt = (
        select(Chunk.id, Chunk.text, Chunk.page, Chunk.location, Chunk.position)
        .where(Chunk.document_id == document_id)
        .order_by(Chunk.position)
        .offset(max(0, offset))
        .limit(max(1, min(1000, limit)))
    )
    return [dict(c) for c in db.execute(stmt).mappings()]

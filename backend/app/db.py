from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, ForeignKey, Text, UniqueConstraint, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .config import settings


def now() -> datetime:
    # Store naïve UTC consistently across SQLite and PostgreSQL.
    return datetime.now(UTC).replace(tzinfo=None)


def iso(value: datetime) -> str:
    return value.isoformat() + "Z"


def uid() -> str:
    return str(uuid4())


engine = create_engine(settings.database_url, pool_pre_ping=True)
if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def configure(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=10000")


sessions = sessionmaker(bind=engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    with sessions() as db:
        yield db


class Base(DeclarativeBase):
    pass


class Record:
    id: Mapped[str] = mapped_column(primary_key=True, default=uid)
    created_at: Mapped[datetime] = mapped_column(default=now)


class User(Record, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(unique=True)
    password: Mapped[str]
    role: Mapped[str]
    bootstrap: Mapped[bool | None] = mapped_column(unique=True)


class Token(Base):
    __tablename__ = "tokens"
    digest: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires: Mapped[datetime] = mapped_column(index=True)


class Audit(Record, Base):
    __tablename__ = "audit"
    actor: Mapped[str]
    action: Mapped[str]
    target: Mapped[str]
    trace_id: Mapped[str]


class Library(Record, Base):
    __tablename__ = "bases"
    name: Mapped[str]
    description: Mapped[str]
    strategy: Mapped[str]
    chunk_size: Mapped[int]
    overlap: Mapped[int]


class Member(Base):
    __tablename__ = "members"
    base_id: Mapped[str] = mapped_column(
        ForeignKey("bases.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str]


class Document(Record, Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("base_id", "digest"),)
    base_id: Mapped[str] = mapped_column(ForeignKey("bases.id", ondelete="CASCADE"), index=True)
    digest: Mapped[str]
    filename: Mapped[str]
    size_bytes: Mapped[int]
    collection: Mapped[str] = mapped_column(default="")
    labels: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    properties: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(index=True)
    error: Mapped[str | None]
    chunk_count: Mapped[int] = mapped_column(default=0)
    version: Mapped[int] = mapped_column(default=1)
    fingerprint: Mapped[str | None]
    split: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    attempts: Mapped[int] = mapped_column(default=0)
    claimed_at: Mapped[datetime | None]
    run_id: Mapped[str | None]


class History(Record, Base):
    __tablename__ = "history"
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str]
    detail: Mapped[str]


class Chunk(Record, Base):
    __tablename__ = "chunks"
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    text: Mapped[str] = mapped_column(Text)
    page: Mapped[int | None]
    location: Mapped[str]
    position: Mapped[int]
    length: Mapped[int]
    embedding: Mapped[list[float]] = mapped_column(Vector().with_variant(JSON(), "sqlite"))


class Posting(Base):
    __tablename__ = "postings"
    chunk_id: Mapped[str] = mapped_column(
        ForeignKey("chunks.id", ondelete="CASCADE"), primary_key=True
    )
    term: Mapped[str] = mapped_column(primary_key=True, index=True)
    frequency: Mapped[int]


class Conversation(Record, Base):
    __tablename__ = "conversations"
    base_id: Mapped[str] = mapped_column(ForeignKey("bases.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str]


class Message(Record, Base):
    __tablename__ = "messages"
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    question: Mapped[str]
    answer: Mapped[str]
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    diagnostics: Mapped[dict[str, Any]] = mapped_column(JSON)
    feedback: Mapped[int | None]


class Experiment(Record, Base):
    __tablename__ = "experiments"
    base_id: Mapped[str] = mapped_column(ForeignKey("bases.id", ondelete="CASCADE"), index=True)
    name: Mapped[str]
    config: Mapped[dict[str, Any]] = mapped_column(JSON)
    metrics: Mapped[dict[str, float]] = mapped_column(JSON)
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSON)

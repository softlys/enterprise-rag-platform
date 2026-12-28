import hashlib
import secrets
from datetime import timedelta
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import observability as obs
from .config import settings
from .contracts import Login, Registration, Setup
from .db import Audit, Member, Token, User, get_db, now

router = APIRouter(tags=["Identity"])
hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_urlsafe(32))
DB = Annotated[Session, Depends(get_db)]
Credential = Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def active_user(db: DB, credentials: Credential) -> User:
    actor = db.scalar(
        select(User)
        .join(Token)
        .where(Token.digest == digest(credentials.credentials), Token.expires > now())
    )
    if actor is None:
        raise HTTPException(401, "Session expired or invalid")
    return actor


Actor = Annotated[User, Depends(active_user)]


def require(db: Session, user: User, base_id: str, access: str = "viewer") -> str:
    rank = {"viewer": 0, "editor": 1, "owner": 2}
    member = db.get(Member, (base_id, user.id))
    if not member:
        raise HTTPException(404, "Knowledge base not found")
    if rank[member.role] < rank[access]:
        raise HTTPException(403, "Insufficient knowledge base permissions")
    return member.role


def audit(db: Session, user: User, action: str, target: str) -> None:
    db.add(Audit(actor=user.id, action=action, target=target, trace_id=obs.trace.get()))


def view(user: User) -> dict[str, str]:
    return {"id": user.id, "email": user.email, "role": user.role}


def session(db: Session, user: User):
    key = secrets.token_urlsafe(40)
    db.execute(delete(Token).where(Token.expires < now()))
    db.add(
        Token(
            user_id=user.id,
            digest=digest(key),
            expires=now() + timedelta(hours=settings.session_hours),
        )
    )
    audit(db, user, "session.created", user.id)
    db.commit()
    return {"access_token": key, "token_type": "bearer", "user": view(user)}


@router.get("/auth/status")
def status(db: DB):
    return {
        "initialized": bool(db.scalar(select(User.id).limit(1))),
        "requires_token": bool(settings.setup_token.get_secret_value()),
    }


@router.post("/auth/setup", status_code=201)
def setup(payload: Setup, db: DB):
    token = settings.setup_token.get_secret_value()
    if token and not secrets.compare_digest(payload.setup_token.encode(), token.encode()):
        raise HTTPException(403, "Invalid setup token")
    if status(db)["initialized"]:
        raise HTTPException(409, "Administrator already initialized")
    user = User(
        email=payload.email.lower(),
        password=hasher.hash(payload.password),
        role="admin",
        bootstrap=True,
    )
    db.add(user)
    try:
        # A unique, nullable sentinel makes simultaneous first-time setup race-safe.
        db.flush()
    except IntegrityError as error:
        raise HTTPException(409, "Administrator already initialized") from error
    audit(db, user, "admin.bootstrap", user.id)
    return session(db, user)


@router.post("/auth/login")
def login(payload: Login, db: DB):
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    try:
        hasher.verify(user.password if user else dummy, payload.password)
    except VerifyMismatchError as error:
        obs.emit("session.rejected")
        raise HTTPException(401, "Incorrect credentials") from error
    if not user:
        raise HTTPException(401, "Incorrect credentials")
    if hasher.check_needs_rehash(user.password):
        user.password = hasher.hash(payload.password)
    return session(db, user)


@router.get("/auth/me")
def me(user: Actor):
    return view(user)


@router.post("/auth/logout", status_code=204)
def logout(user: Actor, credentials: Credential, db: DB) -> None:
    db.execute(delete(Token).where(Token.digest == digest(credentials.credentials)))
    audit(db, user, "session.revoked", user.id)
    db.commit()


@router.post("/users", status_code=201)
def create_user(payload: Registration, db: DB, user: Actor):
    if user.role != "admin":
        raise HTTPException(403, "Administrator access required")
    target = User(
        email=payload.email.lower(), password=hasher.hash(payload.password), role=payload.role
    )
    db.add(target)
    try:
        db.flush()
    except IntegrityError as error:
        raise HTTPException(409, "Email already registered") from error
    audit(db, user, "user.created", target.id)
    db.commit()
    return view(target)

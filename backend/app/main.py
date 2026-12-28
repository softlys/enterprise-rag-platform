from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter, time
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import assistant, auth, library
from . import observability as obs
from .config import settings
from .db import User, engine, sessions
from .embeddings import ProviderError
from .jobs import redis_client


class RateLimiter:
    def __init__(self):
        self.counter: dict[str, int] = {}
        self.minute = 0
        self.redis = (
            Redis.from_url(settings.redis_url, socket_timeout=3, socket_connect_timeout=3)
            if settings.redis_url
            else None
        )

    async def allow(self, key: str, limit: int) -> bool:
        minute = int(time()) // 60
        if self.redis:
            async with self.redis.pipeline() as commands:
                name = f"rag:limit:{minute}:{key}"
                commands.execute_command("INCR", name)
                commands.execute_command("EXPIRE", name, 120)
                result = await commands.execute()
                return result[0] <= limit
        if self.minute != minute:
            self.counter.clear()
            self.minute = minute
        self.counter[key] = self.counter.get(key, 0) + 1
        return self.counter[key] <= limit


limits = RateLimiter()


class Guard:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        start = perf_counter()
        trace = str(uuid4())
        obs.trace.set(trace)
        status = 500
        sent = False
        received = 0
        maximum = (settings.upload_mb + 1) * 1024**2

        async def bounded_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > maximum:
                raise HTTPException(413, "Request too large")
            return message

        async def respond(message: Message) -> None:
            nonlocal status, sent
            if message["type"] == "http.response.start":
                sent = True
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = trace
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Cache-Control"] = "no-store"
            await send(message)

        async def reject(code: int, detail: str):
            await JSONResponse({"detail": detail}, status_code=code)(scope, receive, respond)

        try:
            path = scope["path"]
            if path.startswith("/api/v1/"):
                headers = Headers(scope=scope)
                length = headers.get("content-length")
                if length and (not length.isdecimal() or int(length) > maximum):
                    return await reject(413, "Request too large")
                address = (scope.get("client") or ("anonymous",))[0]
                login = path.rstrip("/") in ("/api/v1/auth/login", "/api/v1/auth/setup")
                limit = 12 if login else settings.requests_per_minute
                if not await limits.allow(f"{address}:{login}", limit):
                    return await reject(429, "Rate limit reached. Retry next minute")
            await self.app(scope, bounded_receive, respond)
        except RedisError:
            if not sent:
                await reject(503, "Queue or rate limiter unavailable")
        except Exception as error:
            obs.emit("request.error", kind=type(error).__name__)
            if not sent:
                await reject(500, "Internal error. Consult logs using the request ID")
        finally:
            elapsed = perf_counter() - start
            route = getattr(scope.get("route"), "path", "unknown")
            obs.http.labels(method=scope["method"], route=route, status=str(status)).observe(
                elapsed
            )
            obs.emit(
                "request.completed",
                route=route,
                status=status,
                duration_ms=round(elapsed * 1000, 2),
            )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    if limits.redis:
        await limits.redis.aclose()
    if settings.redis_url:
        redis_client().close()
    engine.dispose()


app = FastAPI(title="Enterprise RAG", version="1.0.0", lifespan=lifespan)
app.add_middleware(Guard)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.frontend_origins.split(","),
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["X-Request-ID"],
)

for router in [auth.router, library.router, assistant.router]:
    app.include_router(router, prefix="/api/v1")


@app.exception_handler(ProviderError)
async def provider_error(request: Request, error: ProviderError):
    return JSONResponse(
        {"detail": str(error)}, status_code=422 if "RERANKER_MODEL" in str(error) else 502
    )


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    # FastAPI's default representation echoes invalid inputs, including passwords.
    errors = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in error.errors()]
    return JSONResponse({"detail": errors}, status_code=422)


@app.get("/health", tags=["Operations"])
def health():
    return {"status": "ok"}


@app.get("/ready", tags=["Operations"])
def ready():
    try:
        with sessions() as db:
            db.scalar(select(User.id).limit(1))
        if settings.redis_url:
            redis_client().ping()
    except Exception:
        return JSONResponse({"status": "unavailable"}, status_code=503)
    return {"status": "ready"}


@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

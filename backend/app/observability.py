import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime

from prometheus_client import Counter, Histogram

trace: ContextVar[str] = ContextVar("trace", default="")
log = logging.getLogger("evidence")
log.setLevel(logging.INFO)
if not log.handlers:
    log.addHandler(logging.StreamHandler())
log.propagate = False


def emit(event: str, **fields) -> None:
    log.info(
        json.dumps(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "trace_id": trace.get(),
                "event": event,
                **fields,
            }
        )
    )


def duration(name: str) -> Histogram:
    return Histogram(
        f"rag_{name}_seconds",
        f"Time spent in {name}",
        buckets=(0.005, 0.02, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120, 600),
    )


ingestion = duration("ingestion")
embedding = duration("embedding")
retrieval = duration("retrieval")
reranking = duration("reranking")
generation = duration("generation")
http = Histogram("rag_http_seconds", "HTTP time including streaming", ["method", "route", "status"])
tokens = Counter("rag_tokens_total", "Token estimates or provider counts", ["kind"])
failed = Counter("rag_failed_jobs_total", "Failed processing attempts")
results = Counter("rag_results_total", "Retrieved chunks")
llm_errors = Counter("rag_llm_errors_total", "Generation errors")

import signal
from threading import Event

from prometheus_client import start_http_server

from . import observability as obs
from .config import settings
from .jobs import QUEUE, next_job, process, redis_client


def main() -> None:
    if not settings.redis_url:
        raise RuntimeError("Workers require REDIS_URL")
    stopping = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *args: stopping.set())
    start_http_server(settings.worker_metrics_port)
    obs.emit("worker.started")
    while not stopping.is_set():
        try:
            queued = redis_client().blpop([QUEUE], timeout=3)
            key = queued[1] if queued else next_job()
            if key:
                process(key.decode() if isinstance(key, bytes) else key)
        except Exception as exc:
            obs.emit("worker.error", kind=type(exc).__name__)
            stopping.wait(5)
    obs.emit("worker.stopped")


if __name__ == "__main__":
    main()

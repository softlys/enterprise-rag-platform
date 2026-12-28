# syntax=docker/dockerfile:1
FROM python:3.12-slim-bookworm AS dependencies
WORKDIR /app
ARG ML=0
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    python -m pip install --no-cache-dir uv==0.14.0 && \
    if [ "$ML" = "1" ]; then uv sync --frozen --no-dev --extra ml; else uv sync --frozen --no-dev; fi

FROM python:3.12-slim-bookworm
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/home/service
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home service \
    && mkdir -p /app/data && chown service:service /app/data
COPY --from=dependencies /app/.venv/ .venv/
COPY alembic.ini ./
COPY migrations/ ./migrations/
COPY app/ ./app/
USER 10001:10001
EXPOSE 8200 9200
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8200", "--no-access-log"]

FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.10.12 /uv /usr/local/bin/uv

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY vendor/ ./vendor/
RUN uv sync --frozen --no-dev --extra docling --no-install-project

COPY src/ ./src/
COPY contracts/field-catalogue.json ./contracts/field-catalogue.json
RUN uv sync --frozen --no-dev --extra docling \
    && groupadd --system ingestion \
    && useradd --system --gid ingestion --home-dir /app ingestion \
    && chown -R ingestion:ingestion /app

USER ingestion
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).close()"]

CMD ["uvicorn", "ingestion.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

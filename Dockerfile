# syntax=docker/dockerfile:1.7

FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Install dependencies first for optimal BuildKit layer caching
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --no-dev

# Copy application source and install project into the venv
COPY src ./src
COPY README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

FROM python:3.13-slim-bookworm AS runtime

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN groupadd --system --gid 10001 prober && \
    useradd --system --uid 10001 --gid 10001 --home-dir /app --shell /sbin/nologin prober

WORKDIR /app

COPY --from=builder --chown=prober:prober /app/.venv /app/.venv
COPY --chown=prober:prober config.yaml /etc/otel-net-prober/config.yaml

USER prober

ENTRYPOINT ["otel-net-prober"]
CMD ["run", "--config", "/etc/otel-net-prober/config.yaml"]

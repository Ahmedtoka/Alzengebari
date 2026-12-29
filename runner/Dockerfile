# The assistant for a server that is always on. Build from the repository root:
#   docker build -f runner/Dockerfile .
FROM ghcr.io/astral-sh/uv:0.13.0@sha256:cdc6093146eb3ff6a40107b38f008b789e050e77ad87865e381d9917da55a168 AS uv

FROM python:3.12.14-slim-trixie@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f
COPY --from=uv /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends tzdata ca-certificates && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 1000 --user-group --no-create-home --home-dir /data --shell /usr/sbin/nologin assistant \
 && mkdir -p /data && chown assistant:assistant /data && chmod 0700 /data
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PYTHON=/usr/local/bin/python3.12 UV_COMPILE_BYTECODE=1
WORKDIR /app
COPY daemon ./daemon
COPY runner ./runner
RUN cd runner && uv sync --frozen --no-dev && rm /usr/local/bin/uv
ENV PATH=/app/runner/.venv/bin:$PATH AGENTRING_HOME=/data HOME=/data TZ=Africa/Cairo PYTHONUNBUFFERED=1
USER assistant
WORKDIR /data
VOLUME /data
ENTRYPOINT ["python", "-m", "alzengebari_runner.main"]

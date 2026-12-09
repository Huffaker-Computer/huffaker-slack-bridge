# syntax=docker/dockerfile:1
# Huffaker Slack Bridge — production image (Linux amd64 + arm64).
# Multi-stage: build wheels in a builder stage, run from a slim
# runtime with no compiler toolchain and no source-tree extras.
FROM python:3.13-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip wheel --wheel-dir /wheels .

FROM python:3.13-slim AS runtime
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    BRIDGE_DATABASE_PATH=/data/huffaker_slack_bridge.db \
    MCP_HTTP_HOST=0.0.0.0 \
    MCP_HTTP_PORT=8000

# Non-root runtime user; /data is the only writable operational path.
RUN groupadd --system --gid 10001 bridge \
    && useradd --system --uid 10001 --gid bridge --home-dir /nonexistent --no-create-home bridge \
    && mkdir -p /data && chown bridge:bridge /data

WORKDIR /app
COPY --from=builder /wheels /wheels
# Install the application wheel built in the builder stage. The runtime
# stage intentionally has no source tree, so `pip install .` would fail;
# install the wheel file(s) from /wheels instead (deps resolve from the
# same wheel dir via --find-links, no network needed at install time
# beyond the builder's wheel build).
RUN pip install --no-index --find-links /wheels /wheels/*.whl && rm -rf /wheels

USER bridge
VOLUME ["/data"]
EXPOSE 8000

# Liveness probe: hits the unauthenticated protected-resource route
# — no Slack credentials needed. See healthcheck.py.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-m", "huffaker_slack_bridge.healthcheck"]

# Default: stdio MCP (local clients). Compose overrides to HTTP.
CMD ["huffaker-slack-bridge", "serve", "--transport", "stdio"]

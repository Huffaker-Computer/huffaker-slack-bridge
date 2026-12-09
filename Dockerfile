FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    BRIDGE_DATABASE_PATH=/data/huffaker_slack_bridge.db

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install . && useradd --create-home --uid 10001 bridge \
    && mkdir -p /data && chown bridge:bridge /data

USER bridge
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import os,sys; sys.exit(0 if os.path.exists(os.environ.get('BRIDGE_DATABASE_PATH','/data/huffaker_slack_bridge.db')) else 1)"

CMD ["huffaker-slack-bridge", "serve", "--transport", "stdio"]

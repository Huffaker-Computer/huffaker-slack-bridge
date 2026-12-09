"""Optional FastAPI app: health endpoint + Slack Events webhook.

The MCP Streamable HTTP endpoint itself is served by FastMCP
(`mcp_server.run_server(..., transport="http")`). This app provides
`/health` for monitoring and `/slack/events` for operators who use
the HTTP Events API instead of Socket Mode. Signature verification
is mandatory when a signing secret is configured; without one the
webhook refuses requests rather than accepting unauthenticated
events.
"""

from __future__ import annotations

import json

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .config import Config
from .health import health_status
from .logging_setup import get_logger
from .slack_signature import verify_slack_signature
from .storage import Storage

logger = get_logger(__name__)


def create_http_app(config: Config, storage: Storage, router=None) -> FastAPI:
    app = FastAPI(title="Huffaker Slack Bridge", version="0.1.0")

    @app.get("/health")
    def health() -> dict:
        return health_status(config, storage)

    @app.post("/slack/events")
    async def slack_events(request: Request) -> JSONResponse:
        body = await request.body()
        if len(body) > config.max_request_bytes:
            return JSONResponse({"error": "request_too_large"}, status_code=413)
        if not config.slack_signing_secret:
            return JSONResponse(
                {"error": "signature_verification_not_configured"}, status_code=503
            )
        ok = verify_slack_signature(
            signing_secret=config.slack_signing_secret,
            timestamp=request.headers.get("X-Slack-Request-Timestamp", ""),
            body=body,
            signature=request.headers.get("X-Slack-Signature", ""),
        )
        if not ok:
            return JSONResponse({"error": "invalid_signature"}, status_code=401)
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return JSONResponse({"error": "invalid_json"}, status_code=400)
        if payload.get("type") == "url_verification":
            return JSONResponse({"challenge": payload.get("challenge", "")})
        event = payload.get("event", {}) or {}
        if router is not None and event.get("type") == "message":
            result = router.ingest_event(event)
            return JSONResponse(result)
        return JSONResponse({"status": "ignored"})

    return app

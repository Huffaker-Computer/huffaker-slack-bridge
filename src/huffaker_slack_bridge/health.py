"""Health monitoring."""

from __future__ import annotations

import time

from . import __version__
from .config import Config
from .storage import Storage

_STARTED_AT = time.time()


def health_status(config: Config, storage: Storage | None = None) -> dict:
    status: dict = {
        "status": "ok" if config.integration_enabled else "disabled",
        "version": __version__,
        "integration_enabled": config.integration_enabled,
        "uptime_seconds": round(time.time() - _STARTED_AT, 3),
        "config_problems": config.validate(),
        "remote_mcp_enabled": bool(
            config.mcp_http_enabled
            and (
                config.mcp_bearer_token
                if config.mcp_auth_mode == "bearer"
                else config.mcp_public_base_url
            )
        ),
        "mcp_auth_mode": config.mcp_auth_mode if config.mcp_http_enabled else "disabled",
    }
    if storage is not None:
        try:
            status["authorized_channels"] = len(storage.list_channels())
            status["pending_mentions"] = len(storage.list_pending_mentions(limit=200))
        except Exception:
            status["storage"] = "error"
    return status

"""Container healthcheck probe (no Slack credentials required).

Used by the Dockerfile HEALTHCHECK and Compose healthcheck. Probes
the MCP Streamable HTTP endpoint's protected-resource metadata
route, which the SDK serves without authentication, so liveness can
be checked even before OAuth is configured. Falls back to a TCP
connect when HTTP probing is unavailable.

Exit code 0 = healthy, 1 = unhealthy. Never prints credentials.
"""

from __future__ import annotations

import os
import socket
import sys
import urllib.error
import urllib.request


def _base_url() -> str:
    public = os.environ.get("MCP_PUBLIC_BASE_URL", "").rstrip("/")
    if public:
        return public
    host = os.environ.get("MCP_HTTP_HOST", "127.0.0.1")
    port = os.environ.get("MCP_HTTP_PORT", "8000")
    if host in ("0.0.0.0", "::", ""):
        host = "127.0.0.1"
    return f"http://{host}:{port}"


def check() -> bool:
    base = _base_url()
    url = f"{base}/.well-known/oauth-protected-resource/mcp"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=3) as resp:
            return resp.status == 200
    except urllib.error.HTTPError as exc:
        # Any HTTP response proves the server is up; 404 here means
        # OAuth mode is off (bearer/stdio), so fall through to TCP.
        if exc.code in (401, 403):
            return True
    except Exception:
        pass
    # Fallback: TCP connect to the MCP port.
    try:
        host = os.environ.get("MCP_HTTP_HOST", "127.0.0.1")
        if host in ("0.0.0.0", "::", ""):
            host = "127.0.0.1"
        port = int(os.environ.get("MCP_HTTP_PORT", "8000"))
        with socket.create_connection((host, port), timeout=3):
            return True
    except Exception:
        return False


def main() -> int:
    return 0 if check() else 1


if __name__ == "__main__":
    sys.exit(main())

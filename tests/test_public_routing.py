"""Public HTTP routing lockdown + container posture tests.

The public listener (behind Tailscale Funnel or any reverse proxy)
must expose only /mcp and the OAuth routes. Diagnostic/admin routes
(/healthz, FastAPI /health, /slack/events, docs/openapi) must never
be reachable through it. Also statically asserts the Dockerfile /
Compose security posture so regressions fail in CI without Docker.
"""

from __future__ import annotations

import pathlib

from huffaker_slack_bridge.config import Config
from huffaker_slack_bridge.mcp_server import (
    PUBLIC_HTTP_PATHS,
    build_mcp_server,
    public_route_paths,
)
from tests.conftest import ALLOWED

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _cfg(**overrides):
    base = dict(
        slack_bot_token="xoxb-fake", slack_app_token="xapp-fake",
        slack_allowed_channels=(ALLOWED,), bot_user_id="UBOT1",
    )
    base.update(overrides)
    return Config(**base)


def _paths(service, cfg):
    app = build_mcp_server(service, cfg)
    return public_route_paths(app)


def test_oauth_mode_exposes_only_public_allowlist(service):
    cfg = _cfg(
        mcp_http_enabled=True, mcp_auth_mode="oauth",
        mcp_public_base_url="http://127.0.0.1:8000",
    )
    paths = _paths(service, cfg)
    assert paths == set(PUBLIC_HTTP_PATHS)
    assert "/healthz" not in paths
    assert "/health" not in paths
    assert "/slack/events" not in paths
    assert "/docs" not in paths and "/openapi.json" not in paths


def test_bearer_mode_exposes_only_mcp_and_prm(service):
    cfg = _cfg(mcp_http_enabled=True, mcp_auth_mode="bearer", mcp_bearer_token="tok")
    paths = _paths(service, cfg)
    assert paths <= set(PUBLIC_HTTP_PATHS)
    assert "/mcp" in paths
    assert "/healthz" not in paths


def test_healthz_opt_in_only(service):
    cfg = _cfg(
        mcp_http_enabled=True, mcp_auth_mode="oauth",
        mcp_public_base_url="http://127.0.0.1:8000",
        mcp_healthz_enabled=True,
    )
    paths = _paths(service, cfg)
    assert "/healthz" in paths
    # Everything else still within allowlist + the one diagnostic route.
    assert paths - {"/healthz"} == set(PUBLIC_HTTP_PATHS)


def test_no_debug_or_docs_routes(service):
    cfg = _cfg(
        mcp_http_enabled=True, mcp_auth_mode="oauth",
        mcp_public_base_url="http://127.0.0.1:8000",
    )
    app = build_mcp_server(service, cfg)
    starlette_app = app.streamable_http_app()
    assert starlette_app.debug is False
    for path in public_route_paths(app):
        assert "debug" not in path and "admin" not in path and "docs" not in path


def test_dockerfile_installs_wheel_not_source():
    text = (ROOT / "Dockerfile").read_text()
    # The defect: runtime stage ran `pip install .` with no source tree.
    assert "pip install --no-index --find-links /wheels /wheels/*.whl" in text
    assert "pip install --no-index --find-links /wheels ." not in text
    # Builder still builds wheels from source.
    assert "pip wheel --wheel-dir /wheels ." in text
    # Non-root + healthcheck retained.
    assert "\nUSER bridge" in text
    assert "HEALTHCHECK" in text
    assert "huffaker_slack_bridge.healthcheck" in text


def test_compose_posture_static():
    text = (ROOT / "docker-compose.yml").read_text()
    assert "read_only: true" in text
    assert "127.0.0.1:" in text  # loopback bind
    assert "bridge-data:/data" in text
    assert "/var/run/docker.sock" not in text
    assert "cap_drop" in text and "ALL" in text
    assert "no-new-privileges:true" in text
    assert "stop_grace_period: 30s" in text
    assert "restart: unless-stopped" in text


def test_dockerignore_excludes_secrets():
    text = (ROOT / ".dockerignore").read_text()
    for needle in (".env", "AGENTS.md", "*.db", ".git"):
        assert needle in text

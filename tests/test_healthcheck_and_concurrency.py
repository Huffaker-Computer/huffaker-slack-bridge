"""Healthcheck probe + concurrent duplicate / isolation regression tests."""

from __future__ import annotations

import threading

import pytest

from huffaker_slack_bridge.config import Config
from huffaker_slack_bridge.errors import AuthError, AuthorizationError
from huffaker_slack_bridge.healthcheck import check as healthcheck_check
from huffaker_slack_bridge.storage import Storage
from tests.conftest import ALLOWED, BOT_ID, OTHER


def test_healthcheck_module_imports_and_fails_closed(monkeypatch):
    # No server listening -> unhealthy (exit 1 path), never raises.
    monkeypatch.setenv("MCP_HTTP_HOST", "127.0.0.1")
    monkeypatch.setenv("MCP_HTTP_PORT", "59999")
    monkeypatch.delenv("MCP_PUBLIC_BASE_URL", raising=False)
    assert healthcheck_check() is False


def test_healthz_route_registered(service, config):
    # /healthz is opt-in (MCP_HEALTHZ_ENABLED) for loopback/private
    # deployments only; it must NOT appear on the public listener by
    # default. See test_public_routing.py for the allowlist contract.
    from huffaker_slack_bridge.config import Config as Cfg
    from huffaker_slack_bridge.mcp_server import build_mcp_server

    app = build_mcp_server(service, config)
    starlette_app = app.streamable_http_app()
    paths = [getattr(r, "path", "") for r in starlette_app.routes]
    assert "/healthz" not in paths

    enabled = Cfg(
        slack_bot_token=config.slack_bot_token,
        slack_app_token=config.slack_app_token,
        slack_allowed_channels=config.slack_allowed_channels,
        bot_user_id=config.bot_user_id,
        mcp_healthz_enabled=True,
    )
    app2 = build_mcp_server(service, enabled)
    paths2 = [getattr(r, "path", "") for r in app2.streamable_http_app().routes]
    assert "/healthz" in paths2


def test_concurrent_duplicate_posts_deliver_once(service, fake_api):
    """N threads racing the same idempotency key -> exactly one Slack post."""
    results: list[dict] = []
    errors: list[Exception] = []

    def worker():
        try:
            results.append(
                service.post_message(
                    ALLOWED, "race me", idempotency_key="race-key-1"
                )
            )
        except Exception as exc:  # noqa: BLE001 - collected for assertion
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert errors == []
    assert len(results) == 8
    assert len(fake_api.posted) == 1
    fresh = [r for r in results if not r["duplicate"]]
    assert len(fresh) == 1
    # Every caller learns the same Slack ts (winner's, or empty while claimed).
    ts_values = {r["ts"] for r in results if r["ts"]}
    assert len(ts_values) == 1


def test_concurrent_content_derived_dedup(service, fake_api):
    def worker():
        service.post_message(ALLOWED, "identical concurrent text")

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert len(fake_api.posted) == 1


def test_concurrent_event_ingest_dedup(service):
    event = {
        "channel": ALLOWED, "ts": "1700000030.000001", "user": "U_HUMAN_1",
        "text": f"hey <@{BOT_ID}> concurrent",
    }
    statuses: list[str] = []

    def worker():
        statuses.append(service.router.ingest_event(dict(event))["status"])

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert statuses.count("recorded") == 1
    assert statuses.count("duplicate_event") == 5
    assert service.get_pending_mentions(channel_id=ALLOWED)["count"] == 1


def test_concurrent_channel_isolation(service, fake_api):
    """Authorized posts succeed while unauthorized ones are all rejected."""
    outcomes: list[str] = []

    def allowed_worker(i):
        try:
            service.post_message(ALLOWED, f"ok {i}", idempotency_key=f"ok-{i}")
            outcomes.append("allowed-ok")
        except Exception:
            outcomes.append("allowed-failed")

    def denied_worker(i):
        try:
            service.post_message(OTHER, f"no {i}", idempotency_key=f"no-{i}")
            outcomes.append("denied-leaked")
        except AuthorizationError:
            outcomes.append("denied-ok")

    threads = (
        [threading.Thread(target=allowed_worker, args=(i,)) for i in range(4)]
        + [threading.Thread(target=denied_worker, args=(i,)) for i in range(4)]
    )
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert outcomes.count("allowed-ok") == 4
    assert outcomes.count("denied-ok") == 4
    assert all(p["channel"] == ALLOWED for p in fake_api.posted)


def test_malformed_authorization_headers_rejected():
    from huffaker_slack_bridge.auth import authenticate_bearer

    cfg = Config(mcp_bearer_token="correct-token-value")
    bad_headers = [
        None, "", "Bearer", "Bearer ", "bearer", "Basic abc123",
        "Bearer wrong-token", "Token correct-token-value",
        "Bearer correct-token-value extra", "Bearer  ",
    ]
    for header in bad_headers:
        with pytest.raises(AuthError):
            authenticate_bearer(cfg, header)
    # Sanity: the exact token still works.
    assert authenticate_bearer(cfg, "Bearer correct-token-value").authenticated


def test_storage_creates_parent_directory(tmp_path):
    db = tmp_path / "nested" / "deep" / "state.db"
    s = Storage(db)
    try:
        s.upsert_channel(ALLOWED, "general")
        assert s.is_channel_authorized(ALLOWED)
    finally:
        s.close()
    assert db.exists()

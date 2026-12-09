import hashlib
import hmac

from huffaker_slack_bridge.auth import authenticate_bearer
from huffaker_slack_bridge.config import Config
from huffaker_slack_bridge.errors import AuthError
from huffaker_slack_bridge.logging_setup import redact
from huffaker_slack_bridge.slack_signature import verify_slack_signature
from huffaker_slack_bridge.storage import Storage


def test_bearer_auth_success_and_failure():
    cfg = Config(mcp_bearer_token="test-secret-token")
    principal = authenticate_bearer(cfg, "Bearer test-secret-token")
    assert principal.authenticated is True
    for bad in [None, "", "Bearer wrong", "Basic abc"]:
        try:
            authenticate_bearer(cfg, bad)
            raise AssertionError("should have raised")
        except AuthError:
            pass


def test_bearer_auth_not_configured():
    cfg = Config(mcp_bearer_token="")
    try:
        authenticate_bearer(cfg, "Bearer anything")
        raise AssertionError("should have raised")
    except AuthError as exc:
        assert exc.code == "auth_not_configured"


def test_credential_redaction():
    line = "token xoxb-1234567890-abcdef secret=supersecret Authorization: Bearer abc123"
    out = redact(line)
    assert "xoxb-1234567890" not in out
    assert "supersecret" not in out
    assert "abc123" not in out
    assert "[REDACTED]" in out


def test_slack_signature_verification():
    secret = "test-signing-secret"
    ts = "1700000000"
    body = b'{"type":"event_callback"}'
    base = b"v0:" + ts.encode() + b":" + body
    sig = "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
    assert verify_slack_signature(
        signing_secret=secret, timestamp=ts, body=body, signature=sig, now=1700000000
    )
    assert not verify_slack_signature(
        signing_secret=secret, timestamp=ts, body=b"tampered", signature=sig, now=1700000000
    )
    assert not verify_slack_signature(
        signing_secret=secret, timestamp=ts, body=body, signature=sig, now=1700000000 + 9999
    )


def test_database_initialization_and_state(tmp_path):
    db = tmp_path / "state.db"
    s = Storage(db)
    try:
        s.upsert_channel("C1", "general", enabled=True)
        assert s.is_channel_authorized("C1") is True
        assert s.is_channel_authorized("C2") is False
        assert s.record_mention(channel_id="C1", message_ts="1.1",
                                mentioned_user_id="U_BOT", snippet="hi") is True
        assert s.record_mention(channel_id="C1", message_ts="1.1",
                                mentioned_user_id="U_BOT", snippet="hi") is False
        assert len(s.list_pending_mentions()) == 1
        assert s.claim_delivery("k", "C1") is True
        assert s.claim_delivery("k", "C1") is False
        s.complete_delivery("k", "9.9")
        assert s.get_delivery("k")["slack_ts"] == "9.9"
        assert s.seen_event("e1") is True
        assert s.seen_event("e1") is False
        s.audit("test_event", channel_id="C1")
        assert s.list_audit()[0]["event_type"] == "test_event"
    finally:
        s.close()
    # Reopen: state persists in the file-backed database.
    s2 = Storage(db)
    try:
        assert s2.is_channel_authorized("C1") is True
    finally:
        s2.close()


def test_http_app_health_and_unsigned_webhook_rejected(config, storage):
    from fastapi.testclient import TestClient

    from huffaker_slack_bridge.http_app import create_http_app

    client = TestClient(create_http_app(config, storage))
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    # No signing secret configured -> webhook refuses (503), never accepts.
    resp = client.post("/slack/events", json={"type": "event_callback", "event": {}})
    assert resp.status_code == 503

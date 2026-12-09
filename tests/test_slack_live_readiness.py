"""Slack live-readiness regression tests (mocked, fictional).

Covers: bot identity verification, required-scope behavior, thread
retrieval, posting, rate-limit handling, and reading external bot
messages (Chattimus GPT) without automated response loops.
"""

import pytest

from huffaker_slack_bridge.errors import RateLimitError, SlackError
from huffaker_slack_bridge.routing import Router
from tests.conftest import ALLOWED, BOT_ID, THREAD_TS


def test_verify_bot_identity(service, fake_api):
    identity = service.slack.verify_bot_identity()
    assert identity["user_id"] == BOT_ID
    assert identity["team_id"] == "T_TEST"


def test_verify_bot_identity_invalid_auth(service, fake_api):
    # Simulate Slack rejecting the token.
    orig = fake_api.auth_test
    fake_api.auth_test = lambda **kw: _err("invalid_auth")
    try:
        with pytest.raises(SlackError) as exc:
            service.slack.verify_bot_identity()
        assert exc.value.code == "slack_invalid_auth"
        assert "xoxb" not in str(exc.value)
    finally:
        fake_api.auth_test = orig


def _err(code):
    from tests.conftest import FakeSlackResponse

    return FakeSlackResponse({"ok": False, "error": code})


def test_thread_retrieval_and_posting(service, fake_api):
    thread = service.read_thread(ALLOWED, THREAD_TS)
    assert thread["count"] == 2
    assert thread["messages"][1]["text"] == "thread reply"
    posted = service.reply_to_thread(ALLOWED, THREAD_TS, "live-ready reply")
    assert posted["ts"]
    assert fake_api.posted[-1]["thread_ts"] == THREAD_TS


def test_rate_limit_handling_recovers_then_fails_cleanly(service, fake_api):
    fake_api.rate_limit_next = 2
    result = service.read_messages(ALLOWED)
    assert result["count"] == 2
    fake_api.rate_limit_next = 99
    with pytest.raises(RateLimitError):
        service.read_messages(ALLOWED)


def test_external_bot_messages_readable_without_loop(service, fake_api):
    # Chattimus GPT (external bot) posts in an authorized channel.
    fake_api.messages[ALLOWED].append({
        "ts": "1700000020.000001", "user": "U_CHATGPT_BOT",
        "bot_id": "B_CHATGPT", "text": "Chattimus GPT answer",
    })
    result = service.read_messages(ALLOWED, limit=10)
    texts = [m["text"] for m in result["messages"]]
    assert "Chattimus GPT answer" in texts
    # Ingesting its event must not create a pending mention or loop.
    router: Router = service.router
    status = router.ingest_event({
        "channel": ALLOWED, "ts": "1700000020.000001", "user": "U_CHATGPT_BOT",
        "bot_id": "B_CHATGPT", "text": f"Chattimus GPT answer <@{BOT_ID}>",
    })
    assert status["status"] == "external_bot_message"
    assert status["pending_recorded"] == 0
    assert service.get_pending_mentions()["count"] == 0


def test_own_bot_messages_suppressed(service):
    status = service.router.ingest_event({
        "channel": ALLOWED, "ts": "1700000021.000001", "user": BOT_ID,
        "bot_id": "B_SELF", "text": f"<@{BOT_ID}> self mention",
    })
    assert status["status"] == "bot_loop_suppressed"
    assert service.get_pending_mentions()["count"] == 0


def test_human_mention_still_tracked(service):
    status = service.router.ingest_event({
        "channel": ALLOWED, "ts": "1700000022.000001", "user": "U_HUMAN_1",
        "text": f"please help <@{BOT_ID}>",
    })
    assert status["status"] == "recorded"
    assert status["pending_recorded"] == 1
    assert service.get_pending_mentions(channel_id=ALLOWED)["count"] == 1

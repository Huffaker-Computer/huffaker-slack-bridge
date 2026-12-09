import pytest

from huffaker_slack_bridge.config import Config
from huffaker_slack_bridge.errors import (
    AuthorizationError,
    BridgeError,
    DisabledError,
    RateLimitError,
    SearchUnavailableError,
    SlackError,
    ValidationError,
)
from tests.conftest import ALLOWED, BOT_ID, OTHER, THREAD_TS


def test_list_channels_only_authorized(service):
    result = service.list_channels()
    ids = [c["id"] for c in result["channels"]]
    assert ids == [ALLOWED]


def test_read_messages(service):
    result = service.read_messages(ALLOWED, limit=10)
    assert result["count"] == 2
    texts = [m["text"] for m in result["messages"]]
    assert any(t.startswith("hello") for t in texts)


def test_read_thread(service):
    result = service.read_thread(ALLOWED, THREAD_TS)
    assert result["count"] == 2
    assert result["thread_ts"] == THREAD_TS


def test_unauthorized_channel_rejected(service):
    with pytest.raises(AuthorizationError):
        service.read_messages(OTHER)
    with pytest.raises(AuthorizationError):
        service.post_message(OTHER, "hi")


def test_post_and_reply(service, fake_api):
    posted = service.post_message(ALLOWED, "Gemini reply")
    assert posted["ts"]
    assert posted["duplicate"] is False
    replied = service.reply_to_thread(ALLOWED, THREAD_TS, "thread reply")
    assert replied["thread_ts"] == THREAD_TS
    assert fake_api.posted[-1]["thread_ts"] == THREAD_TS


def test_idempotent_post(service, fake_api):
    first = service.post_message(ALLOWED, "same text", idempotency_key="k1")
    second = service.post_message(ALLOWED, "same text", idempotency_key="k1")
    assert second["duplicate"] is True
    assert second["ts"] == first["ts"]
    assert len(fake_api.posted) == 1


def test_content_derived_dedup(service, fake_api):
    service.post_message(ALLOWED, "identical")
    again = service.post_message(ALLOWED, "identical")
    assert again["duplicate"] is True
    assert len(fake_api.posted) == 1


def test_validation_errors(service):
    with pytest.raises(ValidationError):
        service.post_message(ALLOWED, "   ")
    with pytest.raises(ValidationError):
        service.post_message(ALLOWED, "x" * 4001)
    with pytest.raises(ValidationError):
        service.read_thread(ALLOWED, "")
    with pytest.raises(ValidationError):
        service.search_messages("")


def test_context_limit_bounded(service):
    result = service.read_messages(ALLOWED, limit=500)
    assert result["count"] <= service.config.max_context_messages


def test_search_filters_unauthorized_channels(service):
    result = service.search_messages("secret")
    assert result["count"] == 0  # match lives in OTHER channel


def test_search_unavailable_without_scope(service, fake_api):
    fake_api.search_error = "missing_scope"
    with pytest.raises(SearchUnavailableError):
        service.search_messages("hello")


def test_rate_limit_recovery(service, fake_api):
    fake_api.rate_limit_next = 1
    result = service.read_messages(ALLOWED)
    assert result["count"] == 2


def test_rate_limit_exhausted(service, fake_api):
    fake_api.rate_limit_next = 99
    with pytest.raises(RateLimitError):
        service.read_messages(ALLOWED)


def test_network_failure_wrapped(service, fake_api):
    fake_api.fail_next = 99
    with pytest.raises(SlackError) as exc:
        service.read_messages(ALLOWED)
    assert exc.value.code == "slack_network_error"
    assert "xoxb" not in str(exc.value)


def test_local_rate_limiter(config, storage, fake_api):
    from huffaker_slack_bridge.bridge import BridgeService
    from huffaker_slack_bridge.slack_client import SlackClient

    tight = Config(
        slack_bot_token="x", slack_app_token="y",
        slack_allowed_channels=(ALLOWED,), rate_limit_per_minute=2,
    )
    svc = BridgeService(tight, storage, SlackClient(api=fake_api, sleep=lambda s: None))
    svc.read_messages(ALLOWED)
    svc.read_messages(ALLOWED)
    with pytest.raises(BridgeError) as exc:
        svc.read_messages(ALLOWED)
    assert exc.value.code == "rate_limited_local"


def test_disable_control(config, storage, fake_api):
    from huffaker_slack_bridge.bridge import BridgeService
    from huffaker_slack_bridge.slack_client import SlackClient

    disabled = Config(
        slack_bot_token="x", slack_app_token="y", integration_enabled=False,
        slack_allowed_channels=(ALLOWED,),
    )
    svc = BridgeService(disabled, storage, SlackClient(api=fake_api, sleep=lambda s: None))
    with pytest.raises(DisabledError):
        svc.read_messages(ALLOWED)
    with pytest.raises(DisabledError):
        svc.post_message(ALLOWED, "hi")
    with pytest.raises(DisabledError):
        svc.list_channels()


def test_pending_mentions_and_participants(service):
    service.router.ingest_event({
        "channel": ALLOWED, "ts": "1700000009.000001", "user": "U_HUMAN_1",
        "text": f"hey <@{BOT_ID}> help",
    })
    pending = service.get_pending_mentions(channel_id=ALLOWED)
    assert pending["count"] == 1
    participants = service.get_participants()
    kinds = {p["kind"] for p in participants["participants"]}
    assert "gemini" in kinds
    assert "human" in kinds


def test_bot_loop_prevention(service):
    result = service.router.ingest_event({
        "channel": ALLOWED, "ts": "1700000010.000001", "user": BOT_ID,
        "text": f"<@{BOT_ID}> loop?",
    })
    assert result["status"] == "bot_loop_suppressed"
    assert service.get_pending_mentions()["count"] == 0


def test_duplicate_event_protection(service):
    event = {"channel": ALLOWED, "ts": "1700000011.000001", "user": "U_HUMAN_1",
             "text": f"<@{BOT_ID}> hi"}
    first = service.router.ingest_event(event)
    second = service.router.ingest_event(event)
    assert first["status"] == "recorded"
    assert second["status"] == "duplicate_event"
    assert service.get_pending_mentions()["count"] == 1

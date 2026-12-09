"""Shared fixtures: fictional Slack workspace, mocked API, no credentials."""

from __future__ import annotations

import pytest

from huffaker_slack_bridge.bridge import BridgeService
from huffaker_slack_bridge.config import Config
from huffaker_slack_bridge.slack_client import SlackClient
from huffaker_slack_bridge.storage import Storage

ALLOWED = "C0123ABC"
OTHER = "C9999ZZZ"
BOT_ID = "UBOT1"
THREAD_TS = "1700000000.000100"


class FakeSlackResponse(dict):
    def __init__(self, data, status_code=200, headers=None):
        super().__init__(data)
        self.data = data
        self.status_code = status_code
        self.headers = headers or {}


class FakeSlackApi:
    """In-memory stand-in for slack_sdk.WebClient."""

    def __init__(self):
        self.channels = [
            {"id": ALLOWED, "name": "general", "is_private": False,
             "is_member": True, "num_members": 3},
            {"id": OTHER, "name": "random", "is_private": False,
             "is_member": True, "num_members": 2},
        ]
        self.messages = {
            ALLOWED: [
                {"ts": "1700000000.000300", "user": "U_HUMAN_1",
                 "text": "hello <@UBOT1> please summarize"},
                {"ts": THREAD_TS, "user": "U_HUMAN_2", "text": "thread parent", "reply_count": 1},
            ],
            OTHER: [
                {"ts": "1700000001.000000", "user": "U_HUMAN_1", "text": "secret other channel"},
            ],
        }
        self.thread = [
            {"ts": THREAD_TS, "user": "U_HUMAN_2", "text": "thread parent"},
            {"ts": "1700000000.000200", "user": "U_HUMAN_1",
             "text": "thread reply", "thread_ts": THREAD_TS},
        ]
        self.users = [
            {"id": "U_HUMAN_1", "name": "alice", "profile": {"display_name": "Alice"}},
            {"id": "U_HUMAN_2", "name": "bob", "profile": {"display_name": "Bob"}},
            {"id": BOT_ID, "name": "gemini-bridge", "is_bot": True,
             "profile": {"display_name": "Gemini Bridge"}},
        ]
        self.posted = []
        self.rate_limit_next = 0
        self.fail_next = 0
        self.search_error = None

    def _maybe_fail(self):
        if self.fail_next > 0:
            self.fail_next -= 1
            raise ConnectionError("simulated network failure")
        if self.rate_limit_next > 0:
            self.rate_limit_next -= 1
            return FakeSlackResponse({"ok": False, "error": "ratelimited"}, status_code=429,
                                     headers={"Retry-After": "0"})
        return None

    def conversations_list(self, **kwargs):
        fail = self._maybe_fail()
        if fail is not None:
            return fail
        return FakeSlackResponse({"ok": True, "channels": self.channels})

    def conversations_history(self, channel=None, limit=10, **kwargs):
        fail = self._maybe_fail()
        if fail is not None:
            return fail
        msgs = list(reversed(self.messages.get(channel, [])))[:limit]
        return FakeSlackResponse({"ok": True, "messages": msgs})

    def conversations_replies(self, channel=None, ts=None, limit=50, **kwargs):
        fail = self._maybe_fail()
        if fail is not None:
            return fail
        return FakeSlackResponse({"ok": True, "messages": self.thread[:limit]})

    def chat_postMessage(self, channel=None, text=None, thread_ts=None, **kwargs):
        fail = self._maybe_fail()
        if fail is not None:
            return fail
        ts = f"1700000002.{len(self.posted):06d}"
        self.posted.append({"channel": channel, "text": text, "thread_ts": thread_ts, "ts": ts})
        return FakeSlackResponse({"ok": True, "channel": channel, "ts": ts})

    def search_messages(self, query=None, count=20, **kwargs):
        fail = self._maybe_fail()
        if fail is not None:
            return fail
        if self.search_error:
            return FakeSlackResponse({"ok": False, "error": self.search_error})
        matches = []
        for ch, msgs in self.messages.items():
            for m in msgs:
                if query and query.lower() in m.get("text", "").lower():
                    matches.append({**m, "channel": {"id": ch}})
        return FakeSlackResponse({"ok": True, "messages": {"matches": matches[:count]}})

    def users_list(self, limit=100, **kwargs):
        fail = self._maybe_fail()
        if fail is not None:
            return fail
        return FakeSlackResponse({"ok": True, "members": self.users[:limit]})

    def auth_test(self, **kwargs):
        return FakeSlackResponse({"ok": True, "user_id": BOT_ID, "team_id": "T_TEST"})


@pytest.fixture()
def fake_api():
    return FakeSlackApi()


@pytest.fixture()
def storage():
    s = Storage(":memory:")
    yield s
    s.close()


@pytest.fixture()
def config():
    return Config(
        slack_bot_token="xoxb-fake-token-for-tests",
        slack_app_token="xapp-fake-token-for-tests",
        slack_allowed_channels=(ALLOWED,),
        bot_user_id=BOT_ID,
        rate_limit_per_minute=1000,
    )


@pytest.fixture()
def service(config, storage, fake_api):
    slack = SlackClient(api=fake_api, sleep=lambda _s: None)
    return BridgeService(config, storage, slack)

"""Slack Web API client wrapper (official slack-sdk).

Only the specific methods the bridge needs are exposed — there is no
generic API-execution passthrough. Rate limits (HTTP 429 /
`ratelimited`) are honored with bounded exponential backoff using the
server-provided `Retry-After` when present. Errors are mapped to
structured BridgeError codes without leaking tokens.
"""

from __future__ import annotations

import time
from typing import Any, Protocol

from .errors import RateLimitError, SearchUnavailableError, SlackError
from .logging_setup import get_logger

logger = get_logger(__name__)


class SlackApi(Protocol):
    """Structural subset of slack_sdk.WebClient used by the bridge."""

    def conversations_list(self, **kwargs: Any) -> Any: ...
    def conversations_history(self, **kwargs: Any) -> Any: ...
    def conversations_replies(self, **kwargs: Any) -> Any: ...
    def chat_postMessage(self, **kwargs: Any) -> Any: ...
    def search_messages(self, **kwargs: Any) -> Any: ...
    def users_list(self, **kwargs: Any) -> Any: ...
    def auth_test(self, **kwargs: Any) -> Any: ...


def _response_data(resp: Any) -> dict:
    if isinstance(resp, dict):
        return resp
    data = getattr(resp, "data", None)
    if isinstance(data, dict):
        return data
    try:
        return dict(resp)  # SlackResponse is mapping-like
    except Exception:
        return {}


def _error_code(resp: Any) -> str:
    data = _response_data(resp)
    return str(data.get("error", "") or "")


def _retry_after(resp: Any) -> float | None:
    headers = getattr(resp, "headers", None) or {}
    try:
        value = headers.get("Retry-After") or headers.get("retry-after")
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


class SlackClient:
    def __init__(
        self,
        api: SlackApi | None = None,
        *,
        token: str = "",
        max_retries: int = 3,
        backoff_base: float = 0.5,
        sleep=time.sleep,
    ):
        if api is None:
            from slack_sdk import WebClient

            api = WebClient(token=token)
        self._api = api
        self._max_retries = max_retries
        self._backoff_base = backoff_base
        self._sleep = sleep

    # -- internal ---------------------------------------------------------
    def _call(self, method: str, **kwargs: Any) -> dict:
        fn = getattr(self._api, method)
        attempt = 0
        while True:
            try:
                resp = fn(**kwargs)
            except Exception as exc:  # network / transport failure
                if attempt < self._max_retries:
                    attempt += 1
                    self._sleep(self._backoff_base * (2 ** (attempt - 1)))
                    continue
                raise SlackError(
                    "slack_network_error",
                    "Slack request failed due to a network or transport error.",
                    retryable=True,
                ) from exc
            data = _response_data(resp)
            error = _error_code(resp)
            status = getattr(resp, "status_code", 200)
            if error == "ratelimited" or status == 429:
                if attempt < self._max_retries:
                    attempt += 1
                    delay = _retry_after(resp)
                    if delay is None:
                        delay = self._backoff_base * (2 ** (attempt - 1))
                    logger.warning("Slack rate limited; retrying after %.1fs", delay)
                    self._sleep(delay)
                    continue
                raise RateLimitError(
                    "slack_rate_limited",
                    "Slack rate limit exceeded; retry later.",
                    retryable=True,
                )
            if error:
                if error in {"missing_scope", "not_allowed", "channel_not_found",
                             "not_in_channel", "invalid_auth", "account_inactive"}:
                    raise SlackError(
                        f"slack_{error}", f"Slack API error: {error}.", retryable=False
                    )
                raise SlackError(f"slack_{error}", f"Slack API error: {error}.", retryable=True)
            return data

    # -- operations -------------------------------------------------------
    def auth_test(self) -> dict:
        return self._call("auth_test")

    def verify_bot_identity(self) -> dict:
        """Verify bot identity via auth.test (live-integration readiness).

        Returns the bot's user/team identity. Raises SlackError with a
        structured code (e.g. slack_invalid_auth) on failure — never
        leaks the token. Used by `check --live` and the checklist.
        """
        data = self.auth_test()
        return {
            "user_id": data.get("user_id", ""),
            "team_id": data.get("team_id", ""),
            "user": data.get("user", ""),
            "team": data.get("team", ""),
            "is_enterprise_install": bool(data.get("is_enterprise_install", False)),
        }

    def list_channels(self, *, limit: int = 100) -> list[dict]:
        data = self._call(
            "conversations_list",
            types="public_channel,private_channel",
            exclude_archived=True,
            limit=max(1, min(int(limit), 200)),
        )
        channels = []
        for ch in data.get("channels", []) or []:
            channels.append(
                {
                    "id": ch.get("id", ""),
                    "name": ch.get("name", ""),
                    "is_private": bool(ch.get("is_private", False)),
                    "is_member": bool(ch.get("is_member", False)),
                    "num_members": ch.get("num_members"),
                }
            )
        return channels

    def history(self, channel_id: str, *, limit: int = 10, latest: str | None = None,
                oldest: str | None = None) -> list[dict]:
        kwargs: dict[str, Any] = {"channel": channel_id, "limit": max(1, min(int(limit), 200))}
        if latest:
            kwargs["latest"] = latest
        if oldest:
            kwargs["oldest"] = oldest
        data = self._call("conversations_history", **kwargs)
        return [self._normalize(m) for m in (data.get("messages", []) or [])]

    def replies(self, channel_id: str, thread_ts: str, *, limit: int = 50) -> list[dict]:
        data = self._call(
            "conversations_replies",
            channel=channel_id,
            ts=thread_ts,
            limit=max(1, min(int(limit), 200)),
        )
        return [self._normalize(m) for m in (data.get("messages", []) or [])]

    def post_message(self, channel_id: str, text: str, *, thread_ts: str | None = None) -> dict:
        kwargs: dict[str, Any] = {"channel": channel_id, "text": text}
        if thread_ts:
            kwargs["thread_ts"] = thread_ts
        data = self._call("chat_postMessage", **kwargs)
        return {
            "channel": data.get("channel", channel_id),
            "ts": data.get("ts", ""),
            "thread_ts": thread_ts or data.get("ts", ""),
        }

    def search_messages(self, query: str, *, count: int = 20) -> list[dict]:
        try:
            data = self._call(
                "search_messages", query=query, count=max(1, min(int(count), 100)), sort="timestamp"
            )
        except SlackError as exc:
            if exc.code in {"slack_missing_scope", "slack_not_allowed"}:
                raise SearchUnavailableError(
                    "search_unavailable",
                    "Slack message search is unavailable with the current bot "
                    "permissions (search:read not granted). Read channels "
                    "directly with read_messages instead.",
                ) from exc
            raise
        messages = ((data.get("messages") or {}).get("matches", []) or [])
        out = []
        for m in messages:
            norm = self._normalize(m)
            ch = m.get("channel")
            norm["channel"] = ch.get("id", "") if isinstance(ch, dict) else ""
            out.append(norm)
        return out

    def list_users(self, *, limit: int = 100) -> list[dict]:
        data = self._call("users_list", limit=max(1, min(int(limit), 200)))
        users = []
        for u in data.get("members", []) or []:
            if u.get("deleted") or u.get("is_bot"):
                continue
            profile = u.get("profile", {}) or {}
            users.append(
                {
                    "id": u.get("id", ""),
                    "name": u.get("name", ""),
                    "display_name": profile.get("display_name", ""),
                    "is_bot": bool(u.get("is_bot", False)),
                }
            )
        return users

    @staticmethod
    def _normalize(message: dict) -> dict:
        return {
            "ts": message.get("ts", ""),
            "thread_ts": message.get("thread_ts", ""),
            "user": message.get("user", ""),
            "bot_id": message.get("bot_id", ""),
            "text": message.get("text", ""),
            "reply_count": message.get("reply_count", 0),
            "is_bot_message": bool(
                message.get("bot_id") or message.get("subtype") == "bot_message"
            ),
        }

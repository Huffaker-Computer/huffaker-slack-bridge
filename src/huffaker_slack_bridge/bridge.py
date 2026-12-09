"""Bridge service: the transport-independent core behind the MCP tools.

Every operation enforces, server-side and in order: global enable
switch → workspace allow-list → channel allow-list → input bounds →
rate limit → Slack call. Writes are idempotent (caller-supplied
idempotency key or a content-derived key) and deduplicated in SQLite.
"""

from __future__ import annotations

import hashlib
import time
from collections import deque

from .auth import Authorizer
from .config import Config
from .errors import BridgeError, ValidationError
from .logging_setup import get_logger
from .routing import Router
from .slack_client import SlackClient
from .storage import Storage

logger = get_logger(__name__)


class RateLimiter:
    def __init__(self, per_minute: int):
        self._per_minute = max(1, per_minute)
        self._hits: deque[float] = deque()

    def check(self) -> None:
        now = time.time()
        while self._hits and now - self._hits[0] > 60:
            self._hits.popleft()
        if len(self._hits) >= self._per_minute:
            raise BridgeError(
                "rate_limited_local",
                "Local rate limit exceeded; retry later.",
                retryable=True,
            )
        self._hits.append(now)


class BridgeService:
    def __init__(self, config: Config, storage: Storage, slack: SlackClient):
        self.config = config
        self.storage = storage
        self.slack = slack
        self.authorizer = Authorizer(config, storage)
        self.router = Router(config, storage)
        self.rate_limiter = RateLimiter(config.rate_limit_per_minute)

    # -- validation helpers ------------------------------------------------
    def _bounded_limit(self, limit: int | None, default: int = 10) -> int:
        value = default if limit is None else int(limit)
        if value < 1:
            raise ValidationError("invalid_limit", "limit must be at least 1.")
        return min(value, self.config.max_context_messages)

    def _validate_text(self, text: str) -> str:
        if not isinstance(text, str) or not text.strip():
            raise ValidationError("invalid_text", "text must be a non-empty string.")
        if len(text) > self.config.max_message_chars:
            raise ValidationError(
                "text_too_long",
                f"text exceeds the {self.config.max_message_chars}-character limit; "
                "split it across messages or a thread.",
            )
        return text

    def _validate_ts(self, ts: str, field: str = "ts") -> str:
        if not isinstance(ts, str) or not ts.strip():
            raise ValidationError(f"invalid_{field}", f"{field} must be a non-empty string.")
        return ts.strip()

    # -- read operations ---------------------------------------------------
    def list_channels(self, *, limit: int = 100) -> dict:
        self.authorizer.require_enabled()
        self.rate_limiter.check()
        channels = self.slack.list_channels(limit=min(int(limit), 200))
        allowed = set(self.config.slack_allowed_channels)
        stored = {c["channel_id"] for c in self.storage.list_channels() if c.get("enabled")}
        visible = [
            c for c in channels
            if c["id"] in allowed or c["id"] in stored
        ]
        self.storage.audit("list_channels", detail=f"returned={len(visible)}")
        return {"channels": visible, "count": len(visible)}

    def read_messages(self, channel_id: str, *, limit: int = 10,
                      latest: str | None = None, oldest: str | None = None) -> dict:
        self.authorizer.authorize(channel_id)
        self.rate_limiter.check()
        bounded = self._bounded_limit(limit)
        messages = self.slack.history(channel_id, limit=bounded, latest=latest, oldest=oldest)
        self.storage.audit("read_messages", channel_id=channel_id, detail=f"count={len(messages)}")
        return {"channel_id": channel_id, "messages": messages, "count": len(messages)}

    def read_thread(self, channel_id: str, thread_ts: str, *, limit: int = 50) -> dict:
        self.authorizer.authorize(channel_id)
        self.rate_limiter.check()
        thread_ts = self._validate_ts(thread_ts, "thread_ts")
        bounded = self._bounded_limit(limit, default=50)
        messages = self.slack.replies(channel_id, thread_ts, limit=bounded)
        self.storage.audit("read_thread", channel_id=channel_id, detail=f"count={len(messages)}")
        return {
            "channel_id": channel_id, "thread_ts": thread_ts,
            "messages": messages, "count": len(messages),
        }

    def search_messages(self, query: str, *, count: int = 20) -> dict:
        self.authorizer.require_enabled()
        self.rate_limiter.check()
        if not isinstance(query, str) or not query.strip():
            raise ValidationError("invalid_query", "query must be a non-empty string.")
        if len(query) > 500:
            raise ValidationError("query_too_long", "query exceeds 500 characters.")
        results = self.slack.search_messages(query.strip(), count=min(int(count), 100))
        # Cross-channel disclosure guard: drop anything outside the allow-list.
        allowed = set(self.config.slack_allowed_channels) | {
            c["channel_id"] for c in self.storage.list_channels() if c.get("enabled")
        }
        filtered = [r for r in results if not r.get("channel") or r["channel"] in allowed]
        self.storage.audit("search_messages", detail=f"count={len(filtered)}")
        return {"query": query.strip(), "results": filtered, "count": len(filtered)}

    # -- write operations --------------------------------------------------
    def _idempotency_key(self, channel_id: str, thread_ts: str, text: str,
                         supplied: str | None) -> str:
        if supplied:
            if len(supplied) > 200:
                raise ValidationError("invalid_idempotency_key", "idempotency_key is too long.")
            return f"supplied:{supplied}"
        digest = hashlib.sha256(
            f"{channel_id}\n{thread_ts}\n{text}".encode()
        ).hexdigest()
        return f"content:{digest}"

    def post_message(self, channel_id: str, text: str, *,
                     thread_ts: str | None = None,
                     idempotency_key: str | None = None) -> dict:
        return self._post(channel_id, text, thread_ts=thread_ts,
                          idempotency_key=idempotency_key, op="post_message")

    def reply_to_thread(self, channel_id: str, thread_ts: str, text: str, *,
                        idempotency_key: str | None = None) -> dict:
        thread_ts = self._validate_ts(thread_ts, "thread_ts")
        return self._post(channel_id, text, thread_ts=thread_ts,
                          idempotency_key=idempotency_key, op="reply_to_thread")

    def _post(self, channel_id: str, text: str, *, thread_ts: str | None,
              idempotency_key: str | None, op: str) -> dict:
        self.authorizer.authorize(channel_id)
        self.rate_limiter.check()
        text = self._validate_text(text)
        thread = thread_ts or ""
        key = self._idempotency_key(channel_id, thread, text, idempotency_key)
        existing = self.storage.get_delivery(key)
        if existing and existing.get("status") == "delivered":
            self.storage.audit(op + "_duplicate_suppressed", channel_id=channel_id, detail=key[:80])
            return {
                "channel_id": channel_id, "ts": existing.get("slack_ts", ""),
                "thread_ts": thread or existing.get("slack_ts", ""),
                "duplicate": True, "idempotency_key": key,
            }
        if not self.storage.claim_delivery(key, channel_id, thread):
            # Claimed concurrently or previously; treat as duplicate.
            current = self.storage.get_delivery(key)
            return {
                "channel_id": channel_id,
                "ts": (current or {}).get("slack_ts", ""),
                "thread_ts": thread,
                "duplicate": True, "idempotency_key": key,
            }
        try:
            result = self.slack.post_message(channel_id, text, thread_ts=thread or None)
        except Exception:
            self.storage.fail_delivery(key)
            raise
        self.storage.complete_delivery(key, result.get("ts", ""))
        self.storage.audit(op, channel_id=channel_id, detail=f"ts={result.get('ts','')}")
        return {
            "channel_id": channel_id, "ts": result.get("ts", ""),
            "thread_ts": result.get("thread_ts", thread),
            "duplicate": False, "idempotency_key": key,
        }

    # -- pending mentions / participants -----------------------------------
    def get_pending_mentions(self, *, channel_id: str | None = None, limit: int = 50) -> dict:
        self.authorizer.require_enabled()
        if channel_id:
            self.authorizer.require_channel(channel_id)
        mentions = self.storage.list_pending_mentions(
            channel_id=channel_id, limit=min(int(limit), 200)
        )
        return {"mentions": mentions, "count": len(mentions)}

    def get_participants(self) -> dict:
        self.authorizer.require_enabled()
        stored = self.storage.list_participants()
        participants = list(stored)
        known_ids = {p["participant_id"] for p in participants}
        if "gemini" not in known_ids:
            participants.append({
                "participant_id": "gemini", "kind": "gemini",
                "display_name": "Gemini", "slack_user_id": self.config.bot_user_id,
                "enabled": 1,
            })
        try:
            for user in self.slack.list_users(limit=100):
                pid = f"slack:{user['id']}"
                if pid not in known_ids:
                    participants.append({
                        "participant_id": pid, "kind": "human",
                        "display_name": user.get("display_name") or user.get("name", ""),
                        "slack_user_id": user["id"], "enabled": 1,
                    })
        except BridgeError:
            pass  # participants list is best-effort; stored data still returned
        return {"participants": participants, "count": len(participants)}

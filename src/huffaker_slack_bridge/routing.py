"""Message routing and conversation controls.

Controls implemented here (all server-side):
- explicit human initiation only (no auto-replies to Slack events),
- bot-loop prevention (never treat the bridge bot's own messages, or
  other bots' messages when configured, as pending mentions),
- duplicate-event protection via storage.seen_event,
- pending-mention tracking for messages that mention the bot,
- thread-aware routing helpers.
"""

from __future__ import annotations

import re

from .config import Config
from .logging_setup import get_logger
from .storage import Storage

logger = get_logger(__name__)

_MENTION_RE = re.compile(r"<@([A-Z0-9]+)(?:\|[^>]*)?>")


def extract_mentions(text: str) -> list[str]:
    return _MENTION_RE.findall(text or "")


class Router:
    def __init__(self, config: Config, storage: Storage):
        self.config = config
        self.storage = storage

    def is_bot_loop_message(self, message: dict) -> bool:
        """True for messages the bridge must never react to as prompts.

        Covers this bridge's own bot identity. Other bots' messages
        (e.g. Chattimus GPT / ChatGPT's Slack connector) are *readable*
        via read_messages/read_thread but are never recorded as pending
        mentions and never trigger automated responses — initiation is
        always manual in Gemini Chat.
        """
        if self.config.bot_user_id and message.get("user") == self.config.bot_user_id:
            return True
        if message.get("bot_id") and message.get("user") == self.config.bot_user_id:
            return True
        # Messages authored by this bridge's bot identity.
        if message.get("is_bot_message") and self.config.bot_user_id \
                and message.get("user") == self.config.bot_user_id:
            return True
        return False

    @staticmethod
    def is_external_bot_message(message: dict) -> bool:
        """True for messages from other bots (readable, never auto-answered)."""
        return bool(message.get("bot_id") or message.get("is_bot_message")
                    or message.get("subtype") == "bot_message")

    def ingest_event(self, event: dict) -> dict:
        """Record a Slack message event for pending-mention tracking.

        Returns a small status dict. Never triggers an AI response —
        initiation always happens manually in Gemini Chat.
        """
        channel_id = str(event.get("channel", ""))
        ts = str(event.get("ts", ""))
        text = str(event.get("text", ""))
        user = str(event.get("user", ""))
        thread_ts = str(event.get("thread_ts", "") or "")
        event_key = f"slack:{channel_id}:{ts}:{user}"
        if not self.storage.seen_event(event_key):
            return {"status": "duplicate_event", "channel_id": channel_id, "ts": ts}
        if self.is_bot_loop_message(event):
            self.storage.audit("bot_loop_suppressed", channel_id=channel_id, detail=ts)
            return {"status": "bot_loop_suppressed", "channel_id": channel_id, "ts": ts}
        if not self.config.channel_allowed(channel_id) \
                and not self.storage.is_channel_authorized(channel_id):
            return {"status": "channel_not_authorized", "channel_id": channel_id, "ts": ts}
        mentions = extract_mentions(text)
        bot_id = self.config.bot_user_id
        recorded = 0
        # External bots (e.g. Chattimus GPT) may be read, but their
        # messages never become pending mentions / auto-prompts.
        if self.is_external_bot_message(event):
            self.storage.audit(
                "external_bot_message_read", actor=user,
                channel_id=channel_id, detail=ts,
            )
            return {
                "status": "external_bot_message",
                "channel_id": channel_id,
                "ts": ts,
                "mentions": mentions,
                "pending_recorded": 0,
            }
        if bot_id and bot_id in mentions:
            if self.storage.record_mention(
                channel_id=channel_id, message_ts=ts, thread_ts=thread_ts,
                mentioned_user_id=bot_id, source_user_id=user, snippet=text,
            ):
                recorded += 1
        self.storage.audit(
            "event_ingested", actor=user, channel_id=channel_id,
            detail=f"mentions={len(mentions)} recorded={recorded}",
        )
        return {
            "status": "recorded",
            "channel_id": channel_id,
            "ts": ts,
            "mentions": mentions,
            "pending_recorded": recorded,
        }

    @staticmethod
    def thread_parent(message: dict) -> str:
        return str(message.get("thread_ts") or message.get("ts") or "")

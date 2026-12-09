"""SQLite operational storage.

Slack remains the primary conversation store. This database holds only
operational state: authorized channels, participants, pending mentions,
message/delivery identifiers, deduplication keys, and audit events.
Complete Slack conversations are deliberately not stored here.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS authorized_channels (
    channel_id TEXT PRIMARY KEY,
    channel_name TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS participants (
    participant_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    slack_user_id TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS pending_mentions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id TEXT NOT NULL,
    thread_ts TEXT NOT NULL DEFAULT '',
    message_ts TEXT NOT NULL,
    mentioned_user_id TEXT NOT NULL DEFAULT '',
    source_user_id TEXT NOT NULL DEFAULT '',
    snippet TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    created_at REAL NOT NULL,
    UNIQUE(channel_id, message_ts, mentioned_user_id)
);
CREATE TABLE IF NOT EXISTS deliveries (
    idempotency_key TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL,
    thread_ts TEXT NOT NULL DEFAULT '',
    slack_ts TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS seen_events (
    event_key TEXT PRIMARY KEY,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT '',
    channel_id TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
"""


class Storage:
    def __init__(self, path: str | Path = ":memory:"):
        self.path = str(path)
        if self.path != ":memory:":
            parent = Path(self.path).parent
            if str(parent):
                parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- channels ---------------------------------------------------------
    def upsert_channel(self, channel_id: str, name: str = "", enabled: bool = True) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO authorized_channels(channel_id, channel_name, enabled, created_at)"
                " VALUES(?,?,?,?) ON CONFLICT(channel_id) DO UPDATE SET"
                " channel_name=excluded.channel_name, enabled=excluded.enabled",
                (channel_id, name, int(enabled), time.time()),
            )
            self._conn.commit()

    def list_channels(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT channel_id, channel_name, enabled FROM authorized_channels"
                " ORDER BY channel_id"
            ).fetchall()
        return [dict(r) for r in rows]

    def is_channel_authorized(self, channel_id: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT enabled FROM authorized_channels WHERE channel_id=?", (channel_id,)
            ).fetchone()
        return bool(row and row["enabled"])

    # -- participants -----------------------------------------------------
    def upsert_participant(
        self, participant_id: str, kind: str, display_name: str = "",
        slack_user_id: str = "", enabled: bool = True,
    ) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO participants(participant_id, kind, display_name, slack_user_id,"
                " enabled, created_at) VALUES(?,?,?,?,?,?) ON CONFLICT(participant_id)"
                " DO UPDATE SET kind=excluded.kind, display_name=excluded.display_name,"
                " slack_user_id=excluded.slack_user_id, enabled=excluded.enabled",
                (participant_id, kind, display_name, slack_user_id, int(enabled), time.time()),
            )
            self._conn.commit()

    def list_participants(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT participant_id, kind, display_name, slack_user_id, enabled"
                " FROM participants ORDER BY participant_id"
            ).fetchall()
        return [dict(r) for r in rows]

    # -- pending mentions -------------------------------------------------
    def record_mention(
        self, *, channel_id: str, message_ts: str, thread_ts: str = "",
        mentioned_user_id: str = "", source_user_id: str = "", snippet: str = "",
    ) -> bool:
        """Return True if newly recorded, False if duplicate."""
        with self._lock:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO pending_mentions(channel_id, thread_ts, message_ts,"
                " mentioned_user_id, source_user_id, snippet, created_at)"
                " VALUES(?,?,?,?,?,?,?)",
                (channel_id, thread_ts, message_ts, mentioned_user_id,
                 source_user_id, snippet[:280], time.time()),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def list_pending_mentions(
        self, *, channel_id: str | None = None, limit: int = 50
    ) -> list[dict]:
        limit = max(1, min(int(limit), 200))
        with self._lock:
            if channel_id:
                rows = self._conn.execute(
                    "SELECT * FROM pending_mentions WHERE status='pending' AND channel_id=?"
                    " ORDER BY created_at DESC LIMIT ?",
                    (channel_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM pending_mentions WHERE status='pending'"
                    " ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [dict(r) for r in rows]

    def ack_mention(self, mention_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE pending_mentions SET status='acknowledged' WHERE id=? AND status='pending'",
                (mention_id,),
            )
            self._conn.commit()
            return cur.rowcount > 0

    # -- deliveries / dedup ----------------------------------------------
    def claim_delivery(self, idempotency_key: str, channel_id: str, thread_ts: str = "") -> bool:
        """Atomically claim an idempotency key. False if already claimed."""
        with self._lock:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO deliveries(idempotency_key, channel_id, thread_ts,"
                " status, created_at) VALUES(?,?,?,'claimed',?)",
                (idempotency_key, channel_id, thread_ts, time.time()),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def complete_delivery(self, idempotency_key: str, slack_ts: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE deliveries SET status='delivered', slack_ts=? WHERE idempotency_key=?",
                (slack_ts, idempotency_key),
            )
            self._conn.commit()

    def fail_delivery(self, idempotency_key: str) -> None:
        with self._lock:
            self._conn.execute(
                "DELETE FROM deliveries WHERE idempotency_key=? AND status='claimed'",
                (idempotency_key,),
            )
            self._conn.commit()

    def get_delivery(self, idempotency_key: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM deliveries WHERE idempotency_key=?", (idempotency_key,)
            ).fetchone()
        return dict(row) if row else None

    def seen_event(self, event_key: str) -> bool:
        """True if event_key is new (and now recorded)."""
        with self._lock:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO seen_events(event_key, created_at) VALUES(?,?)",
                (event_key, time.time()),
            )
            self._conn.commit()
            return cur.rowcount > 0

    # -- audit ------------------------------------------------------------
    def audit(
        self, event_type: str, *, actor: str = "", channel_id: str = "", detail: str = ""
    ) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO audit_events(event_type, actor, channel_id, detail, created_at)"
                " VALUES(?,?,?,?,?)",
                (event_type, actor, channel_id, detail[:500], time.time()),
            )
            self._conn.commit()

    def list_audit(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT event_type, actor, channel_id, detail, created_at FROM audit_events"
                " ORDER BY id DESC LIMIT ?",
                (max(1, min(int(limit), 200)),),
            ).fetchall()
        return [dict(r) for r in rows]

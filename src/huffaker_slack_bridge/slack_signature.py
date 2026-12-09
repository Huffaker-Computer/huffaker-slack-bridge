"""Slack HTTP signature verification (Events API / webhooks).

Implements Slack's documented scheme: HMAC-SHA256 over
``v0:{timestamp}:{raw_body}`` with the app signing secret, compared
in constant time, rejecting timestamps older than 5 minutes.
"""

from __future__ import annotations

import hashlib
import hmac
import time


def verify_slack_signature(
    *, signing_secret: str, timestamp: str, body: bytes, signature: str,
    tolerance_seconds: int = 300, now: float | None = None,
) -> bool:
    if not signing_secret or not timestamp or not signature:
        return False
    try:
        ts = int(timestamp)
    except ValueError:
        return False
    current = time.time() if now is None else now
    if abs(current - ts) > tolerance_seconds:
        return False
    base = b"v0:" + timestamp.encode() + b":" + body
    expected = "v0=" + hmac.new(
        signing_secret.encode(), base, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)

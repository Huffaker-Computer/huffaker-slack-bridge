"""Environment-based configuration for Huffaker Slack Bridge."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Config:
    slack_bot_token: str = ""
    slack_app_token: str = ""
    slack_allowed_channels: tuple[str, ...] = field(default_factory=tuple)
    gemini_model: str = "gemini-2.0-flash"

    @classmethod
    def from_env(cls) -> "Config":
        channels = os.environ.get("SLACK_ALLOWED_CHANNELS", "")
        return cls(
            slack_bot_token=os.environ.get("SLACK_BOT_TOKEN", ""),
            slack_app_token=os.environ.get("SLACK_APP_TOKEN", ""),
            slack_allowed_channels=tuple(
                c.strip() for c in channels.split(",") if c.strip()
            ),
            gemini_model=os.environ.get("GEMINI_MODEL", "gemini-2.0-flash"),
        )

    def missing_required(self) -> list[str]:
        missing = []
        if not self.slack_bot_token:
            missing.append("SLACK_BOT_TOKEN")
        if not self.slack_app_token:
            missing.append("SLACK_APP_TOKEN")
        return missing

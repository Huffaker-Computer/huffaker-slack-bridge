"""Participant adapter interface.

A participant is any actor in a Slack conversation: a human, the
Gemini bot identity, or a future AI participant (ChatGPT via its
existing Slack connector, GitHub Copilot, Codex, local systems).
Adapters only *describe* participants and format their messages;
they never perform model inference and never require AI API keys.
Only the Gemini MCP + Slack bridge is implemented in this release.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Participant:
    participant_id: str
    kind: str  # human | gemini | chatgpt | copilot | codex | local-ai | bot
    display_name: str = ""
    slack_user_id: str = ""


class ParticipantAdapter(Protocol):
    """Lightweight interface future integrations implement."""

    kind: str

    def describe(self) -> Participant: ...

    def format_outgoing(self, text: str) -> str:
        """Return Slack-ready text for this participant (identity prefix etc.)."""
        ...


class HumanAdapter:
    kind = "human"

    def __init__(self, participant: Participant):
        self._participant = participant

    def describe(self) -> Participant:
        return self._participant

    def format_outgoing(self, text: str) -> str:
        return text


class GeminiAdapter:
    """The Gemini bot identity used when Gemini publishes via MCP."""

    kind = "gemini"

    def __init__(self, display_name: str = "Gemini", slack_user_id: str = ""):
        self._participant = Participant(
            participant_id="gemini", kind=self.kind,
            display_name=display_name, slack_user_id=slack_user_id,
        )

    def describe(self) -> Participant:
        return self._participant

    def format_outgoing(self, text: str) -> str:
        return text


class ExternalConnectorAdapter:
    """Placeholder for participants that already speak Slack natively
    (e.g. ChatGPT's existing Slack connector). No custom MCP access
    is required of them; they participate via ordinary messages."""

    def __init__(self, kind: str, display_name: str = "", slack_user_id: str = ""):
        self.kind = kind
        self._participant = Participant(
            participant_id=kind, kind=kind,
            display_name=display_name, slack_user_id=slack_user_id,
        )

    def describe(self) -> Participant:
        return self._participant

    def format_outgoing(self, text: str) -> str:
        return text


def default_adapters() -> dict[str, ParticipantAdapter]:
    return {
        "gemini": GeminiAdapter(),
        "chatgpt": ExternalConnectorAdapter("chatgpt", "ChatGPT"),
        "copilot": ExternalConnectorAdapter("copilot", "GitHub Copilot"),
        "codex": ExternalConnectorAdapter("codex", "Codex"),
    }

"""Authentication and authorization.

Two distinct concerns:

* Remote MCP authentication — bearer-token verification for the
  Streamable HTTP transport (Gemini-supported OAuth/DCR is an
  operator deployment requirement; see docs/GEMINI_MCP_SETUP.md).
  Unauthenticated remote access is refused.
* Per-operation authorization — every MCP tool call re-checks the
  global enable switch, workspace allow-list, and channel allow-list
  server-side. Slack message content is never trusted as authority.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import dataclass

from .config import Config
from .errors import AuthError, AuthorizationError, DisabledError
from .storage import Storage


@dataclass(frozen=True)
class Principal:
    actor: str = "local-stdio"
    authenticated: bool = True


class BearerTokenVerifier:
    """Static bearer-token verifier (MCP_AUTH_MODE=bearer).

    Compatible with FastMCP's TokenVerifier protocol. The SDK calls
    ``verify_token`` which may be awaited, so this is async; the SDK's
    BearerAuthBackend handles both sync and async verifiers.
    """

    def __init__(self, expected_token: str):
        self._expected_hash = (
            hashlib.sha256(expected_token.encode()).digest() if expected_token else b""
        )

    async def verify_token(self, token: str):  # noqa: ANN201 - duck-typed for FastMCP
        if not self._expected_hash or not token:
            return None
        candidate = hashlib.sha256(token.encode()).digest()
        if not hmac.compare_digest(candidate, self._expected_hash):
            return None
        from mcp.server.auth.provider import AccessToken

        return AccessToken(
            token=token,
            client_id="huffaker-slack-bridge-client",
            scopes=["slack:bridge"],
            expires_at=int(time.time()) + 3600,
        )


def authenticate_bearer(config: Config, authorization_header: str | None) -> Principal:
    if not config.mcp_bearer_token:
        raise AuthError("auth_not_configured", "Remote MCP authentication is not configured.")
    if not authorization_header:
        raise AuthError("invalid_authentication", "Missing or malformed Authorization header.")
    parts = authorization_header.split()
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1]:
        raise AuthError("invalid_authentication", "Missing or malformed Authorization header.")
    presented = parts[1]
    expected = hashlib.sha256(config.mcp_bearer_token.encode()).digest()
    candidate = hashlib.sha256(presented.encode()).digest()
    if not hmac.compare_digest(candidate, expected):
        raise AuthError("invalid_authentication", "Invalid credentials.")
    return Principal(actor="remote-mcp-client", authenticated=True)


class Authorizer:
    def __init__(self, config: Config, storage: Storage):
        self.config = config
        self.storage = storage

    def require_enabled(self) -> None:
        if not self.config.integration_enabled:
            raise DisabledError(
                "integration_disabled",
                "The Slack bridge integration is disabled by configuration (BRIDGE_ENABLED).",
            )

    def require_workspace(self, team_id: str = "") -> None:
        allowed = self.config.slack_allowed_workspaces
        if allowed and team_id and team_id not in allowed:
            raise AuthorizationError(
                "workspace_not_authorized", "This Slack workspace is not authorized."
            )

    def require_channel(self, channel_id: str) -> None:
        if not channel_id:
            raise AuthorizationError("channel_required", "A channel_id is required.")
        if self.config.channel_allowed(channel_id):
            return
        if self.storage.is_channel_authorized(channel_id):
            return
        raise AuthorizationError(
            "channel_not_authorized",
            "This channel is not in the configured allow-list.",
        )

    def authorize(self, channel_id: str, *, team_id: str = "") -> None:
        self.require_enabled()
        self.require_workspace(team_id)
        self.require_channel(channel_id)

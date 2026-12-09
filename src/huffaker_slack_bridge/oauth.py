"""OAuth 2.1 authorization server for remote MCP (Gemini-compatible).

Implements the MCP Python SDK's OAuthAuthorizationServerProvider
protocol so FastMCP serves, from the official SDK routes:

- ``GET /.well-known/oauth-authorization-server`` — discovery metadata
  including ``registration_endpoint`` (required by Gemini), ``code``
  response type, ``authorization_code``/``refresh_token`` grants and
  ``code_challenge_methods_supported: ["S256"]`` (PKCE).
- ``POST /register`` — Dynamic Client Registration (RFC 7591).
- ``GET|POST /authorize`` — authorization endpoint. The SDK handler
  validates client, redirect_uri, scopes and PKCE challenge, then
  calls :meth:`authorize` here. This bridge is a single-operator
  personal integration: the "user" is the operator who deployed it,
  so authorize() issues a code immediately (the SDK has already
  validated the request). No passwords or browser cookies are ever
  collected. Operators who need multi-user consent should front
  this with a real IdP instead (see docs/GEMINI_MCP_SETUP.md).
- ``POST /token`` — authorization-code exchange (SDK verifies PKCE
  ``code_verifier`` against the stored challenge, expiry, client and
  redirect_uri) and refresh-token grant.
- ``POST /revoke`` — token revocation.

Security properties:

- Authorization codes are single-use: ``load_authorization_code``
  pops the code, so replay fails even if exchange is retried.
- Access/refresh tokens are opaque random values stored hashed
  (SHA-256) — the raw token is never persisted.
- Codes and tokens expire (configurable TTLs); expired entries are
  purged on access.
- Refresh tokens rotate on use *except* the refresh token value is
  preserved per Google's Persistent Linking guidance: exchange
  returns the same refresh token with extended expiry. (The SDK
  TokenHandler calls exchange_refresh_token; we re-issue the same
  refresh token string and extend its stored expiry.)
- Clients, codes and tokens live in memory. Restarting the server
  requires re-linking in Gemini — acceptable for a personal bridge;
  documented in docs/GEMINI_MCP_SETUP.md.

Redirect URIs: DCR clients register their own; the pre-registered
manual client (MCP_OAUTH_CLIENT_ID/SECRET) is allowlisted to
Gemini's redirect prefixes plus loopback for local testing.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from urllib.parse import urlencode

from .config import Config
from .logging_setup import get_logger

logger = get_logger(__name__)

SCOPES = ["slack:bridge"]

# Gemini Connected Apps redirect prefixes (official Google docs) plus
# loopback for local MCP clients / tests.
GEMINI_REDIRECT_PREFIXES = (
    "https://oauth-redirect.googleusercontent.com/r/",
    "https://oauth-redirect.googleusercontent.com/a/",
    "https://oauth-redirect-sandbox.googleusercontent.com/r/",
    "https://oauth-redirect-sandbox.googleusercontent.com/a/",
    "https://oauth-redirect-test.googleusercontent.com/r/",
    "https://oauth-redirect-test.googleusercontent.com/a/",
    "https://vertexaisearch.cloud.google.com/oauth-redirect",
)
LOOPBACK_REDIRECT_PREFIXES = (
    "http://127.0.0.1:",
    "http://localhost:",
    "http://[::1]:",
)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _is_allowed_redirect(uri: str) -> bool:
    return uri.startswith(GEMINI_REDIRECT_PREFIXES + LOOPBACK_REDIRECT_PREFIXES)


class BridgeOAuthProvider:
    """In-memory OAuthAuthorizationServerProvider implementation."""

    def __init__(self, config: Config):
        self.config = config
        self._clients: dict[str, object] = {}
        self._codes: dict[str, dict] = {}  # code -> record
        self._access: dict[str, dict] = {}  # token hash -> record
        self._refresh: dict[str, dict] = {}  # token hash -> record
        if config.mcp_oauth_client_id:
            self._register_static_client()

    # -- static (manual-credential) client --------------------------------
    def _register_static_client(self) -> None:
        from mcp.shared.auth import OAuthClientInformationFull
        from pydantic import AnyUrl

        client = OAuthClientInformationFull(
            client_id=self.config.mcp_oauth_client_id,
            client_secret=self.config.mcp_oauth_client_secret,
            client_id_issued_at=int(time.time()),
            redirect_uris=[AnyUrl(u) for u in (
                "https://oauth-redirect.googleusercontent.com/r/bridge",
                "https://oauth-redirect.googleusercontent.com/a/bridge",
                "https://vertexaisearch.cloud.google.com/oauth-redirect",
                "http://127.0.0.1:3000/callback",
                "http://localhost:3000/callback",
            )],
            token_endpoint_auth_method="client_secret_post",
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
            scope=" ".join(SCOPES),
            client_name="Gemini (manual client)",
        )
        self._clients[client.client_id] = client
        logger.info("registered static OAuth client %s", client.client_id)

    # -- SDK provider protocol --------------------------------------------
    async def get_client(self, client_id: str):
        return self._clients.get(client_id)

    async def register_client(self, client_info) -> None:
        self._clients[client_info.client_id] = client_info
        logger.info("DCR registered OAuth client %s", client_info.client_id)

    async def authorize(self, client, params) -> str:
        """Issue a single-use authorization code and redirect back.

        The SDK has already validated client, redirect_uri, scopes
        and PKCE challenge before calling this. Single-operator
        bridge: consent is implicit in deploying the server.
        """
        from mcp.server.auth.provider import AuthorizationCode

        code_value = secrets.token_urlsafe(32)
        record = AuthorizationCode(
            code=code_value,
            scopes=params.scopes or list(SCOPES),
            expires_at=int(time.time()) + self.config.mcp_oauth_code_ttl_seconds,
            client_id=client.client_id,
            code_challenge=params.code_challenge,
            redirect_uri=params.redirect_uri,
            redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
            resource=params.resource,
            subject="bridge-operator",
        )
        self._codes[code_value] = {"model": record, "used": False}
        query = {"code": code_value}
        if params.state:
            query["state"] = params.state
        separator = "&" if "?" in str(params.redirect_uri) else "?"
        return f"{params.redirect_uri}{separator}{urlencode(query)}"

    async def load_authorization_code(self, client, authorization_code: str):
        """Pop the code (single-use / replay protection)."""
        entry = self._codes.pop(authorization_code, None)
        if entry is None:
            return None
        record = entry["model"]
        if record.expires_at < time.time():
            return None
        return record

    async def exchange_authorization_code(self, client, authorization_code):

        return self._issue_tokens(
            client_id=client.client_id,
            scopes=list(authorization_code.scopes or SCOPES),
            resource=authorization_code.resource,
            subject=authorization_code.subject or "bridge-operator",
        )

    async def load_refresh_token(self, client, refresh_token: str):
        from mcp.server.auth.provider import RefreshToken

        entry = self._refresh.get(_hash_token(refresh_token))
        if entry is None:
            return None
        if entry["expires_at"] and entry["expires_at"] < time.time():
            self._refresh.pop(_hash_token(refresh_token), None)
            return None
        return RefreshToken(
            token=refresh_token,
            client_id=entry["client_id"],
            scopes=entry["scopes"],
            expires_at=entry["expires_at"],
            resource=entry.get("resource"),
            subject=entry.get("subject"),
        )

    async def exchange_refresh_token(self, client, refresh_token, scopes):
        """Issue a new access token; preserve the refresh token value
        with extended expiry (Google Persistent Linking guidance)."""
        from mcp.shared.auth import OAuthToken

        entry = self._refresh.get(_hash_token(refresh_token.token))
        if entry is None:
            from mcp.server.auth.provider import TokenError

            raise TokenError(error="invalid_grant", error_description="refresh token revoked")
        entry["expires_at"] = (
            int(time.time()) + self.config.mcp_oauth_refresh_ttl_seconds
        )
        access = self._mint_access(
            client_id=entry["client_id"],
            scopes=list(scopes or entry["scopes"]),
            resource=entry.get("resource"),
            subject=entry.get("subject"),
        )
        return OAuthToken(
            access_token=access,
            token_type="Bearer",
            expires_in=self.config.mcp_oauth_token_ttl_seconds,
            scope=" ".join(scopes or entry["scopes"]),
            refresh_token=refresh_token.token,
        )

    async def load_access_token(self, token: str):
        from mcp.server.auth.provider import AccessToken

        entry = self._access.get(_hash_token(token))
        if entry is None:
            return None
        if entry["expires_at"] is not None and entry["expires_at"] < time.time():
            self._access.pop(_hash_token(token), None)
            return None
        return AccessToken(
            token=token,
            client_id=entry["client_id"],
            scopes=entry["scopes"],
            expires_at=entry["expires_at"],
            resource=entry.get("resource"),
            subject=entry.get("subject"),
        )

    async def revoke_token(self, token) -> None:
        raw = getattr(token, "token", None) or str(token)
        hashed = _hash_token(raw)
        self._access.pop(hashed, None)
        self._refresh.pop(hashed, None)
        logger.info("revoked OAuth token")

    # -- helpers ------------------------------------------------------------
    def _mint_access(self, *, client_id: str, scopes: list[str],
                     resource=None, subject=None) -> str:
        token = secrets.token_urlsafe(32)
        self._access[_hash_token(token)] = {
            "client_id": client_id,
            "scopes": list(scopes),
            "expires_at": int(time.time()) + self.config.mcp_oauth_token_ttl_seconds,
            "resource": resource,
            "subject": subject,
        }
        return token

    def _issue_tokens(self, *, client_id: str, scopes: list[str],
                      resource=None, subject=None):
        from mcp.shared.auth import OAuthToken

        access = self._mint_access(
            client_id=client_id, scopes=scopes, resource=resource, subject=subject
        )
        refresh = secrets.token_urlsafe(32)
        self._refresh[_hash_token(refresh)] = {
            "client_id": client_id,
            "scopes": list(scopes),
            "expires_at": int(time.time()) + self.config.mcp_oauth_refresh_ttl_seconds,
            "resource": resource,
            "subject": subject,
        }
        return OAuthToken(
            access_token=access,
            token_type="Bearer",
            expires_in=self.config.mcp_oauth_token_ttl_seconds,
            scope=" ".join(scopes),
            refresh_token=refresh,
        )

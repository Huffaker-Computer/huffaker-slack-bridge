"""Environment-based configuration for Huffaker Slack Bridge.

Backward compatible with the initial scaffold fields
(`slack_bot_token`, `slack_app_token`, `slack_allowed_channels`,
`gemini_model`, `missing_required()`), extended with operational
controls. All values come from the environment; no workspace- or
channel-specific defaults are hardcoded.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from .errors import ConfigError


def _bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError("invalid_config", f"{name} must be an integer.") from exc


def _csv(name: str) -> tuple[str, ...]:
    raw = os.environ.get(name, "")
    return tuple(c.strip() for c in raw.split(",") if c.strip())


@dataclass(frozen=True)
class Config:
    slack_bot_token: str = ""
    slack_app_token: str = ""
    slack_signing_secret: str = ""
    slack_allowed_channels: tuple[str, ...] = field(default_factory=tuple)
    slack_allowed_workspaces: tuple[str, ...] = field(default_factory=tuple)
    gemini_model: str = "gemini-2.0-flash"
    # Operational controls
    integration_enabled: bool = True
    database_path: str = "data/huffaker_slack_bridge.db"
    max_context_messages: int = 50
    max_message_chars: int = 4000
    max_request_bytes: int = 1_048_576
    rate_limit_per_minute: int = 60
    bot_user_id: str = ""
    # Remote MCP (Streamable HTTP). Disabled unless explicitly enabled
    # AND authentication is configured — never unauthenticated.
    # auth_mode "oauth" (default when HTTP enabled): full OAuth 2.1 +
    # PKCE + DCR authorization server (Gemini-compatible).
    # auth_mode "bearer": legacy static bearer token (local testing).
    mcp_http_enabled: bool = False
    mcp_http_host: str = "127.0.0.1"
    mcp_http_port: int = 8000
    mcp_bearer_token: str = ""
    mcp_auth_mode: str = "oauth"
    # Public base URL of this server, e.g. https://mcp.example.com
    # Required in oauth mode: used as issuer + resource_server_url.
    mcp_public_base_url: str = ""
    mcp_oauth_token_ttl_seconds: int = 3600
    mcp_oauth_code_ttl_seconds: int = 600
    mcp_oauth_refresh_ttl_seconds: int = 2_592_000
    # Optional pre-registered (non-DCR) OAuth client for manual
    # credential entry in Gemini ("Advanced features").
    mcp_oauth_client_id: str = ""
    mcp_oauth_client_secret: str = ""
    # Diagnostic liveness route (/healthz) on the MCP HTTP app.
    # Default OFF: the public listener (e.g. behind Tailscale Funnel)
    # must expose only /mcp + OAuth routes. Enable only when the HTTP
    # app is reachable solely via loopback / private Serve.
    mcp_healthz_enabled: bool = False
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> Config:
        return cls(
            slack_bot_token=os.environ.get("SLACK_BOT_TOKEN", ""),
            slack_app_token=os.environ.get("SLACK_APP_TOKEN", ""),
            slack_signing_secret=os.environ.get("SLACK_SIGNING_SECRET", ""),
            slack_allowed_channels=_csv("SLACK_ALLOWED_CHANNELS"),
            slack_allowed_workspaces=_csv("SLACK_ALLOWED_WORKSPACES"),
            gemini_model=os.environ.get("GEMINI_MODEL", "gemini-2.0-flash"),
            integration_enabled=_bool("BRIDGE_ENABLED", True),
            database_path=os.environ.get(
                "BRIDGE_DATABASE_PATH", "data/huffaker_slack_bridge.db"
            ),
            max_context_messages=_int("BRIDGE_MAX_CONTEXT_MESSAGES", 50),
            max_message_chars=_int("BRIDGE_MAX_MESSAGE_CHARS", 4000),
            max_request_bytes=_int("BRIDGE_MAX_REQUEST_BYTES", 1_048_576),
            rate_limit_per_minute=_int("BRIDGE_RATE_LIMIT_PER_MINUTE", 60),
            bot_user_id=os.environ.get("SLACK_BOT_USER_ID", ""),
            mcp_http_enabled=_bool("MCP_HTTP_ENABLED", False),
            mcp_http_host=os.environ.get("MCP_HTTP_HOST", "127.0.0.1"),
            mcp_http_port=_int("MCP_HTTP_PORT", 8000),
            mcp_bearer_token=os.environ.get("MCP_BEARER_TOKEN", ""),
            mcp_auth_mode=os.environ.get("MCP_AUTH_MODE", "oauth").strip().lower(),
            mcp_public_base_url=os.environ.get("MCP_PUBLIC_BASE_URL", "").rstrip("/"),
            mcp_oauth_token_ttl_seconds=_int("MCP_OAUTH_TOKEN_TTL_SECONDS", 3600),
            mcp_oauth_code_ttl_seconds=_int("MCP_OAUTH_CODE_TTL_SECONDS", 600),
            mcp_oauth_refresh_ttl_seconds=_int(
                "MCP_OAUTH_REFRESH_TTL_SECONDS", 2_592_000
            ),
            mcp_oauth_client_id=os.environ.get("MCP_OAUTH_CLIENT_ID", ""),
            mcp_oauth_client_secret=os.environ.get("MCP_OAUTH_CLIENT_SECRET", ""),
            mcp_healthz_enabled=_bool("MCP_HEALTHZ_ENABLED", False),
            log_level=os.environ.get("BRIDGE_LOG_LEVEL", "INFO"),
        )

    def missing_required(self) -> list[str]:
        missing = []
        if not self.slack_bot_token:
            missing.append("SLACK_BOT_TOKEN")
        if not self.slack_app_token:
            missing.append("SLACK_APP_TOKEN")
        return missing

    def validate(self) -> list[str]:
        """Return human-readable problems (empty list means OK)."""
        problems = list(self.missing_required())
        if not (1 <= self.max_context_messages <= 200):
            problems.append("BRIDGE_MAX_CONTEXT_MESSAGES must be between 1 and 200.")
        if not (1 <= self.max_message_chars <= 4000):
            problems.append("BRIDGE_MAX_MESSAGE_CHARS must be between 1 and 4000.")
        if self.max_request_bytes < 1024:
            problems.append("BRIDGE_MAX_REQUEST_BYTES must be at least 1024.")
        if self.rate_limit_per_minute < 1:
            problems.append("BRIDGE_RATE_LIMIT_PER_MINUTE must be at least 1.")
        if self.mcp_http_enabled:
            if self.mcp_auth_mode not in {"oauth", "bearer"}:
                problems.append("MCP_AUTH_MODE must be 'oauth' or 'bearer'.")
            elif self.mcp_auth_mode == "bearer" and not self.mcp_bearer_token:
                problems.append(
                    "MCP_HTTP_ENABLED with MCP_AUTH_MODE=bearer requires "
                    "MCP_BEARER_TOKEN; unauthenticated remote MCP is refused."
                )
            elif self.mcp_auth_mode == "oauth":
                if not self.mcp_public_base_url:
                    problems.append(
                        "MCP_HTTP_ENABLED with MCP_AUTH_MODE=oauth requires "
                        "MCP_PUBLIC_BASE_URL (public HTTPS base URL, e.g. "
                        "https://mcp.example.com); unauthenticated remote "
                        "MCP is refused."
                    )
                elif not self.mcp_public_base_url.startswith("https://") and not (
                    self.mcp_public_base_url.startswith("http://127.0.0.1")
                    or self.mcp_public_base_url.startswith("http://localhost")
                ):
                    problems.append(
                        "MCP_PUBLIC_BASE_URL must use https:// for OAuth mode "
                        "(http:// loopback is allowed only for local testing)."
                    )
                if self.mcp_oauth_token_ttl_seconds < 1:
                    problems.append("MCP_OAUTH_TOKEN_TTL_SECONDS must be at least 1.")
                if self.mcp_oauth_code_ttl_seconds < 1:
                    problems.append("MCP_OAUTH_CODE_TTL_SECONDS must be at least 1.")
                if bool(self.mcp_oauth_client_id) != bool(self.mcp_oauth_client_secret):
                    problems.append(
                        "MCP_OAUTH_CLIENT_ID and MCP_OAUTH_CLIENT_SECRET "
                        "must be set together (or both left empty for DCR)."
                    )
        return problems

    @property
    def mcp_resource_url(self) -> str:
        """Canonical MCP endpoint URL used as OAuth resource/audience."""
        return f"{self.mcp_public_base_url}/mcp" if self.mcp_public_base_url else ""

    def channel_allowed(self, channel_id: str) -> bool:
        """Empty allow-list means 'any channel the bot can see' is NOT
        assumed: with no allow-list configured, nothing is authorized
        until the operator configures channels (fail closed)."""
        return bool(channel_id) and channel_id in self.slack_allowed_channels

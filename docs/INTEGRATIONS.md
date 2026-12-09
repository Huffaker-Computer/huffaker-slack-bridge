# Official integration research

Verified against official Google, Slack, and Model Context Protocol
documentation in December 2026. This file records what is supported,
what is not, and what remains unresolved. It is **not** legal advice.

## Gemini Chat (consumer Gemini Apps) — custom MCP

Source: Google Support, "Connect & manage custom apps for Gemini Apps"
(support.google.com/gemini/answer/17209137) and Gemini Enterprise help
(support.google.com/g/answer/17106276).

Verified capabilities:

- A personal Google Account holder (18+, US, History on, English UI)
  can add a custom app by entering its **MCP server URL** in
  Gemini web app → Settings → Connected Apps → Custom apps. The app is
  then usable in Gemini web and mobile. Connection can only be created
  in the web app.
- The server must follow the standard MCP specification. Gemini
  Enterprise documentation states **Streamable HTTP only**; the legacy
  SSE transport is not supported there. Consumer docs do not name a
  transport explicitly, so Streamable HTTP is the only safe target.
- The MCP server must be reachable at a **public HTTPS endpoint**
  (URL typically ends in `/mcp`). Localhost / stdio servers cannot be
  connected from Gemini Chat.
- Authentication: if the server does not support **Dynamic Client
  Registration**, the user enters credentials manually under
  "Advanced features" during connection. Gemini Enterprise requires
  OAuth 2.0 with a publicly reachable Identity Provider and a
  registered OAuth client (redirect
  `https://vertexaisearch.cloud.google.com/oauth-redirect` for that
  edition). Consumer Gemini Apps likewise expects OAuth client
  registration or manually entered credentials — there is no
  supported "no-auth public endpoint" mode, and this bridge must
  never offer one.
- **Write confirmation:** "Currently, Gemini requires manual
  confirmation for any write actions." Read tools may run directly;
  `post_message` / `reply_to_thread` will prompt the user.
- Invocation is **user-initiated**: the user types in Gemini Chat
  (optionally `@`-mentioning the custom app) and Gemini decides to
  call tools. There is no supported webhook/push API by which an
  external Slack message can trigger a consumer Gemini Chat response.

Unsupported / not assumed:

- No automatic initiation of a Gemini Chat conversation by external
  messages. This bridge therefore implements **manual initiation
  only**: a human asks Gemini, Gemini calls MCP tools, Gemini posts
  back to Slack.
- No Gemini API substitution: using the Gemini API (API key, model
  inference) is a different product and is explicitly out of scope.
- Work/school Google Accounts, non-English UI, and History-off
  accounts cannot connect custom apps (per Google docs).

Resolved in code (issue #002), remaining operator steps:

1. OAuth 2.1 + PKCE + DCR authorization server is now implemented in
   this codebase (`src/huffaker_slack_bridge/oauth.py`), serving the
   discovery metadata, `/register`, `/authorize`, `/token` and
   `/revoke` endpoints Google's Connected Apps guide requires.
   Verified end-to-end locally over real Streamable HTTP with the
   official MCP client (`tests/test_mcp_http_integration.py`).
2. A public HTTPS Streamable HTTP endpoint is still operator-supplied
   (zero-cost tunnel options documented in
   `docs/LIVE_INTEGRATION_CHECKLIST.md`; nothing is activated by
   this project). Remote stays **disabled by default** and fails
   closed without `MCP_PUBLIC_BASE_URL`.
3. A personal Google Account in a supported region to perform the
   connection. No credentials are collected by this project.

## Slack application

Sources: Slack Developer Docs (docs.slack.dev) — app manifest
reference, Web API rate limits, Socket Mode.

Verified capabilities:

- A Slack app manifest declares `botScopes`. Minimum scopes for this
  bridge: `channels:read`, `groups:read` (private channels),
  `channels:history`, `groups:history`, `chat:write`,
  `chat:write.public` (post to public channels without joining),
  `users:read`, `users:read.email` (optional, participant display),
  `app_mentions:read` (pending-mention tracking via Socket Mode).
  `search:read` is **not** requested by default: `search.messages`
  requires it, but many workspaces/plans restrict it; when absent,
  `search_messages` returns a structured `search_unavailable` error
  instead of failing (see Limitations).
- The bot must be invited to each channel it reads/posts in (private
  channels especially). `chat:write.public` only covers public
  channels.
- **Rate limits:** Web API tiers are per-method/per-workspace/per-app
  (Tier 2 ≈ 20+/min for most methods). `chat.postMessage` is limited
  to ~1 message/second/channel. Exceeding a limit returns HTTP 429
  with `Retry-After`; the client honors it with bounded backoff.
  Slack also documents a stricter limit (1 req/min, max 15 objects)
  on `conversations.history`/`conversations.replies` for new apps
  distributed outside the Marketplace since 2025-05-29 — operators
  should expect history reads to be slow on new apps and keep
  `limit` small (this bridge caps at 50, default 10).
- Message text should stay ≤ 4,000 characters (Slack guidance);
  longer text risks truncation/disconnect. The bridge rejects longer
  posts with a validation error rather than splitting silently.
- **Socket Mode** (app-level token `xapp-…`, `connections:write`
  scope) receives events over a persistent outbound WebSocket — no
  public webhook URL needed. Suitable for pending-mention tracking
  on a self-hosted box. HTTP Events API requires a public HTTPS
  request URL and Slack signature verification
  (`v0:` HMAC-SHA256 with the signing secret, 5-minute tolerance).
- Free-plan workspaces can install custom apps and use bot tokens;
  some features (e.g. certain search/retention behaviors) vary by
  plan. Nothing in this bridge requires a paid Slack plan, but
  `search.messages` availability is workspace-dependent.

## MCP Python SDK

Source: py.sdk.modelcontextprotocol.io.

- Package `mcp` on PyPI. Current v2 line requires **Python 3.11+**;
  the v1 line (`mcp>=1.28,<2`, used here) declares `Requires-Python
  >=3.10` in its metadata but its server transports (Starlette/
  Uvicorn) and FastAPI now require 3.11+. **Therefore this project
  raises its minimum to Python 3.11** (see `pyproject.toml`).
- `FastMCP` provides `@tool()` registration with automatic JSON
  Schema generation from type hints, `list_tools`/`call_tool`, and
  transports: stdio, Streamable HTTP (`/mcp`), and SSE (legacy —
  not used for Gemini).
- FastMCP accepts `auth_server_provider` + `AuthSettings` to serve a
  full authorization server (discovery, DCR, authorize, token,
  revoke) alongside the resource server, or a `token_verifier` for
  static bearer tokens. This bridge implements both
  (`MCP_AUTH_MODE=oauth|bearer`); OAuth is the default. The SDK
  auto-wraps the provider with `ProviderTokenVerifier`, enforces
  PKCE S256, single-use codes (via this provider's pop-on-load),
  expiry, and `validate_token_resource` audience binding.
  Unauthenticated HTTP is refused (401).

## Summary table

| Capability | Status |
| --- | --- |
| Gemini Chat → custom MCP via URL (web app) | Supported (personal accounts) |
| Streamable HTTP transport | Supported (Enterprise docs; assumed for consumer) |
| Public HTTPS endpoint required | Yes |
| OAuth 2.1 + PKCE (S256), DCR or manual credentials | Implemented in this codebase; public HTTPS still operator-supplied |
| Manual confirmation for write tools | Yes (Gemini side) |
| External message auto-triggers Gemini Chat | **Not supported** — manual initiation only |
| Slack bot posting/reading with minimum scopes | Supported, incl. Free plan |
| Slack `search.messages` | Workspace/scope dependent — degrades gracefully |
| Socket Mode event intake | Supported (`xapp-` token) |
| Local stdio MCP (dev/tests/other clients) | Supported |

# Gemini Chat MCP setup

This bridge connects to **Gemini Chat** (the Gemini app) as a custom
MCP app. It does **not** use the Gemini API, API keys, or model
inference of any kind — Gemini generates responses inside Gemini
Chat, and this bridge only transports Slack messages to and from it.

## How the workflow works

1. A human posts in Slack (optionally mentioning the bridge bot).
2. A human opens Gemini Chat and asks Gemini to check Slack
   (initiation is always manual — Gemini Chat cannot be triggered
   automatically by external messages).
3. Gemini calls `get_pending_mentions` / `read_messages` /
   `read_thread` through MCP.
4. Gemini writes its response in chat; the user confirms the write
   action (Gemini requires manual confirmation for writes).
5. The bridge posts via `post_message` / `reply_to_thread`; the
   reply appears in Slack for everyone, including participants using
   other Slack-native AI connectors (e.g. ChatGPT's existing Slack
   connector) — no custom MCP access is required of them.

## Requirements (official Google documentation)

From Google Support, "Connect & manage custom apps for Gemini Apps":

- Personal Google Account, 18+, US, Gemini History on, English UI.
  Work/school accounts cannot connect custom apps.
- Connect the app in the **Gemini web app**: Settings → Connected
  Apps → Custom apps → enter the MCP server URL. Use `@` in a chat
  to invoke the custom app explicitly.
- The MCP server must follow the standard MCP specification and be
  reachable at a **public HTTPS URL** (Streamable HTTP; the URL
  typically ends in `/mcp`). Localhost and stdio servers cannot be
  reached by Gemini Chat.
- Authentication: OAuth 2.0. If your server supports Dynamic Client
  Registration (DCR), Gemini registers automatically; otherwise you
  enter the OAuth client credentials under "Advanced features"
  during connection. Gemini Enterprise additionally requires the IdP
  to be publicly reachable and the redirect URI
  `https://vertexaisearch.cloud.google.com/oauth-redirect` to be
  registered.

## What this codebase provides

- ✅ MCP server with the eight bridge tools over stdio (local MCP
  clients, development, tests) and Streamable HTTP (`/mcp`).
- ✅ **OAuth 2.1 authorization server built in** (`MCP_AUTH_MODE=oauth`,
  the default): discovery at `/.well-known/oauth-authorization-server`
  (including `registration_endpoint`, `response_types_supported: ["code"]`,
  `code_challenge_methods_supported: ["S256"]`), Dynamic Client
  Registration at `/register` (RFC 7591), authorization-code flow with
  mandatory PKCE (S256) at `/authorize` + `/token`, refresh tokens
  preserved across refreshes (Google Persistent Linking), and
  revocation at `/revoke`. Protected-resource metadata is served at
  `/.well-known/oauth-protected-resource/mcp`. This matches Google's
  Connected Apps OAuth 2.1 guide exactly.
- ✅ Optional pre-registered client (`MCP_OAUTH_CLIENT_ID` /
  `MCP_OAUTH_CLIENT_SECRET`) for manual credential entry under
  "Advanced features" instead of DCR.
- ✅ Static bearer mode (`MCP_AUTH_MODE=bearer` + `MCP_BEARER_TOKEN`)
  retained for local testing.
- ✅ HTTP transport **refuses to start** unless `MCP_HTTP_ENABLED=true`
  AND the selected auth mode is fully configured. Unauthenticated
  remote MCP is never exposed; unauthenticated `/mcp` requests get 401.
- Authorization codes are single-use (replay fails), access/refresh
  tokens are stored hashed and expire, and revoked tokens are refused.
  State is in-memory: restarting the bridge requires re-linking.
- The authorize step is single-operator by design (the deployer is the
  user); no passwords or browser cookies are ever collected. For
  multi-user consent, front the bridge with a real IdP instead.
- Still required from the operator: a **public HTTPS** endpoint
  (zero-cost tunnel options in `docs/LIVE_INTEGRATION_CHECKLIST.md`
  step 5 — documented, not activated by this project) and
  `MCP_PUBLIC_BASE_URL` set to it.

## Local (stdio) usage

Any local MCP client can run:

```bash
huffaker-slack-bridge serve            # stdio transport
```

Example client configuration (generic MCP JSON):

```json
{
  "mcpServers": {
    "huffaker-slack-bridge": {
      "command": "huffaker-slack-bridge",
      "args": ["serve"],
      "env": {
        "SLACK_BOT_TOKEN": "xoxb-...",
        "SLACK_APP_TOKEN": "xapp-...",
        "SLACK_ALLOWED_CHANNELS": "C0123ABC"
      }
    }
  }
}
```

## Remote (Streamable HTTP) usage

```bash
MCP_HTTP_ENABLED=true MCP_AUTH_MODE=oauth \
MCP_PUBLIC_BASE_URL=https://your-host.example.com \
huffaker-slack-bridge serve --transport http
```

Gemini then discovers the authorization server, registers via DCR
(or uses your manual client credentials), and completes the PKCE
flow against this bridge directly — no separate IdP needed for
single-operator use. Terminate TLS at your tunnel/reverse proxy.
Full operator steps: `docs/LIVE_INTEGRATION_CHECKLIST.md`.

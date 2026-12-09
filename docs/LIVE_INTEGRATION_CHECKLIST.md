# Live integration checklist (operator)

Step-by-step path from this codebase to a live Gemini Chat ↔ Slack
session. Nothing here is activated automatically — every step that
exposes the bridge publicly is yours to run, with your accounts.

Prerequisites: Python 3.11+ (3.12 recommended; see
"Reproducible environment" below), a Slack workspace where you can
install apps, and a personal Google Account (18+, US, Gemini History
on) for the Gemini side.

## 0. Reproducible environment (outside iCloud)

Editable installs inside iCloud-synced folders intermittently lose
their `.pth` link (the package imports as "not found"). Keep the
virtualenv outside synced storage:

```bash
# from the repo root, using a stable Python (3.12 recommended)
python3.12 -m venv ~/.venvs/huffaker-slack-bridge
~/.venvs/huffaker-slack-bridge/bin/pip install -e ".[dev]"
~/.venvs/huffaker-slack-bridge/bin/python -m pytest -q   # expect all passing
```

On this machine only Python 3.15 was available via Homebrew; 3.15
works, but 3.11–3.13 are the CI-tested stable versions. If imports
suddenly fail with `ModuleNotFoundError: huffaker_slack_bridge`,
re-run the `pip install -e ".[dev]"` line above (do not use
`editable_mode=compat` — its `.pth` files are skipped by Python).

Version reconciliation: `pyproject.toml` requires Python ≥3.11
because current FastAPI/Starlette/Uvicorn require 3.11+ (the MCP
SDK 1.30 metadata allows ≥3.10, slack-sdk ≥3.7). CI tests
3.11/3.12/3.13. The bridge pins `mcp>=1.28,<2` (v1 line, whose
`FastMCP` + `mcp.server.auth` routes this code uses).

## 1. Create the Slack app

1. <https://api.slack.com/apps> → **Create New App** → **From a
   manifest** → paste [`slack-app-manifest.yaml`](../slack-app-manifest.yaml).
2. **Socket Mode** → enable → generate app-level token (`xapp-…`,
   scope `connections:write`).
3. **OAuth & Permissions** → **Install to Workspace** → copy bot
   token (`xoxb-…`). Scopes granted are exactly the manifest's
   minimum set; `search:read` is intentionally absent (see
   `docs/SLACK_SETUP.md`).
4. In each target channel: `/invite @Gemini Bridge`.

## 2. Configure the bridge (local first)

```bash
cp .env.example .env
# SLACK_BOT_TOKEN=xoxb-...
# SLACK_APP_TOKEN=xapp-...
# SLACK_ALLOWED_CHANNELS=C0123ABC,...        (your channel IDs)
# SLACK_BOT_USER_ID=U...                     (bot's user ID, from auth.test)
huffaker-slack-bridge check
huffaker-slack-bridge check --live   # verifies bot identity via auth.test
huffaker-slack-bridge health
```

`check --live` prints the bot user/team from Slack `auth.test`.
A `slack_invalid_auth` error means the bot token is wrong/revoked.

## 3. Verify locally over stdio

```bash
huffaker-slack-bridge serve   # stdio MCP for a local client
```

From any local MCP client: `list_channels` → `read_messages` →
`post_message` in an allowed channel. Confirm the message appears
in Slack. (Gemini Chat cannot use stdio — continue to step 4.)

## 4. Enable authenticated remote MCP (still local)

```bash
MCP_HTTP_ENABLED=true MCP_AUTH_MODE=oauth \
MCP_PUBLIC_BASE_URL=http://127.0.0.1:8000 \
huffaker-slack-bridge serve --transport http
```

Verify discovery and the full OAuth flow locally:

```bash
curl -s http://127.0.0.1:8000/.well-known/oauth-authorization-server
curl -s http://127.0.0.1:8000/.well-known/oauth-protected-resource/mcp
```

Expected: `registration_endpoint`, `response_types_supported: ["code"]`,
`code_challenge_methods_supported: ["S256"]`, grant types
`authorization_code` + `refresh_token`. Unauthenticated `POST /mcp`
must return 401. The automated equivalent is
`tests/test_mcp_http_integration.py` (real MCP client over HTTP).

## 5. Zero-cost public HTTPS (operator-run, not activated here)

Gemini Chat can only reach a public HTTPS Streamable HTTP endpoint.
Pick one (documented, **not** started by this project):

| Option | Command sketch | Notes |
| --- | --- | --- |
| Cloudflare Tunnel | `cloudflared tunnel --url http://127.0.0.1:8000` | Free; needs a Cloudflare account + domain for a stable hostname |
| **Tailscale Funnel (recommended)** | `tailscale funnel --bg --https=443 http://127.0.0.1:8000` | Free, all plans; ports 443/8443/10000 only; Serve (private) vs Funnel (public) + disable steps: `docs/TAILSCALE.md` |
| ngrok | `ngrok http 8000` | Free tier URL rotates per restart — re-link Gemini each time |

Then set `MCP_PUBLIC_BASE_URL=https://<your-public-host>` and restart
the bridge with `MCP_HTTP_ENABLED=true`. The issuer, discovery URLs
and OAuth resource all derive from this value. Never expose the
port without `MCP_HTTP_ENABLED` + OAuth configured — the server
refuses to start its HTTP transport otherwise (fail closed).

## 6. Connect Gemini Chat

1. Gemini web app → Settings → **Connected Apps** → Custom apps →
   enter `https://<your-public-host>/mcp`.
2. Gemini discovers `/.well-known/oauth-authorization-server`,
   registers dynamically via `/register` (DCR), and starts the
   authorization-code + PKCE flow. Allowlisted redirect:
   `https://oauth-redirect.googleusercontent.com/r/*` (and `/a/*`).
   Alternatively use **Advanced features** with
   `MCP_OAUTH_CLIENT_ID` / `MCP_OAUTH_CLIENT_SECRET` if you set them.
3. Approve access in the browser. Tokens are issued by this bridge;
   refresh tokens are preserved across access-token refreshes
   (Google Persistent Linking), so re-linking is rare. Restarting
   the bridge invalidates in-memory tokens — Gemini will re-link.
4. In a chat, `@`-mention the custom app and ask it to read Slack.

## 7. First live exchange (manual initiation)

1. Human posts in an allowed Slack channel (optionally mentioning
   the bot — it lands in `get_pending_mentions`).
2. Human asks Gemini in chat to check Slack.
3. Gemini calls `get_pending_mentions` / `read_messages` /
   `read_thread` (Chattimus GPT and other bots' messages are
   readable; they never auto-trigger replies).
4. Gemini drafts a reply; **confirm the write prompt** in Gemini.
5. `post_message` / `reply_to_thread` publishes to Slack. Retries
   with the same idempotency key return the original `ts`.

## 8. Rollback / disable

- Global kill switch: `BRIDGE_ENABLED=false` (all tools return
  `integration_disabled`).
- Remote: unset `MCP_HTTP_ENABLED` (HTTP transport refuses to start).
- Gemini side: Connected Apps → disconnect/unlink the custom app
  (revokes via `/revoke`).
- Slack side: remove the bot from channels or uninstall the app.

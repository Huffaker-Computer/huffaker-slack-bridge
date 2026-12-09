# Hosting and deployment

## Native Python (local execution)

Requires Python 3.11+ (the official MCP Python SDK v2 line and
current FastAPI/Starlette require 3.11; see `docs/INTEGRATIONS.md`).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install .
cp .env.example .env   # fill in Slack tokens + allowed channels
huffaker-slack-bridge check
huffaker-slack-bridge serve            # stdio MCP (local clients)
```

For the authenticated Streamable HTTP transport (binds loopback by
default; OAuth 2.1 + PKCE + DCR is built in — see below):

```bash
MCP_HTTP_ENABLED=true MCP_AUTH_MODE=oauth MCP_PUBLIC_BASE_URL=https://your-host.example.com \
  huffaker-slack-bridge serve --transport http
```

## Docker (optional)

```bash
docker compose up --build
```

The image runs as a non-root user, exposes only the MCP port
(loopback-bound by default in `docker-compose.yml`), persists the
SQLite database in a named volume, and defines a health check
against the bridge's health command. No credentials are embedded in
the image — pass them via environment / `.env` (never committed).

## Secure HTTPS connectivity for Gemini Chat

Gemini Chat can only reach a **public HTTPS** MCP endpoint speaking
Streamable HTTP, with OAuth 2.0 (or Dynamic Client Registration).
Viable zero-cost options and their limitations:

| Option | How | Limitations |
| --- | --- | --- |
| Cloudflare Tunnel (`cloudflared`) | Outbound tunnel to a domain you control; TLS terminated by Cloudflare | Free tier OK for personal use; domain/DNS required; set MCP_PUBLIC_BASE_URL to the public origin |
| Tailscale Funnel | Exposes a local service on your tailnet hostname | HTTPS via `*.ts.net`; hostname constraints; set MCP_PUBLIC_BASE_URL to the public origin |
| ngrok free | Quick HTTPS URL | URL rotates on restart; interstitials/limits on free tier; set MCP_PUBLIC_BASE_URL to the public origin |
| Self-hosted VPS + Caddy/Traefik | Your domain, automatic Let's Encrypt TLS | Small monthly cost; you patch/maintain it |
| Cloud Run / Fly.io / Render free tiers | Managed HTTPS endpoint | Cold starts / sleep; set MCP_PUBLIC_BASE_URL to the public origin |

In all cases: terminate TLS at the edge and set
`MCP_PUBLIC_BASE_URL` to the public HTTPS origin — the bridge then
serves OAuth discovery, DCR, PKCE authorize/token and revocation
itself (single-operator model; see `docs/GEMINI_MCP_SETUP.md`).
**Do not** expose the bridge without authentication — the server
refuses to start its HTTP transport unless `MCP_HTTP_ENABLED` and
the selected auth mode (`oauth` + public URL, or `bearer` + token)
are fully configured. Step-by-step: `docs/LIVE_INTEGRATION_CHECKLIST.md`.

This project does not create tunnels, public endpoints, or external
accounts for you; those steps require your authorization and your
accounts.

## Configuration reference

See `.env.example` for the full list. Key controls:
`BRIDGE_ENABLED` (global kill switch), `SLACK_ALLOWED_CHANNELS`,
`SLACK_ALLOWED_WORKSPACES`, `BRIDGE_MAX_CONTEXT_MESSAGES`,
`BRIDGE_MAX_MESSAGE_CHARS`, `BRIDGE_RATE_LIMIT_PER_MINUTE`,
`BRIDGE_DATABASE_PATH`, `MCP_HTTP_ENABLED`, `MCP_AUTH_MODE`,
`MCP_PUBLIC_BASE_URL`, `MCP_BEARER_TOKEN`.

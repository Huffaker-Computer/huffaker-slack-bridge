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

## Docker (recommended for servers)

```bash
cp .env.example .env   # fill in fictional->real values locally; never commit
docker compose up -d --build
docker compose ps      # expect: healthy
```

Production posture (see `docker-compose.yml`):

- Multi-stage image (`python:3.13-slim`, builds on Linux **amd64 and
  arm64**), non-root user `bridge` (uid 10001), no compiler toolchain
  in the runtime stage. The builder stage runs `pip wheel`; the
  runtime stage installs the resulting wheel file
  (`pip install --no-index --find-links /wheels /wheels/*.whl`) — it
  has no source tree, so `pip install .` there would fail. CI builds
  both architectures and smoke-tests startup, non-root execution,
  read-only rootfs, health, route lockdown, and volume persistence
  (`.github/workflows/ci.yml`, `docker` job).
- **Read-only root filesystem** (`read_only: true`); the only writable
  paths are the `/data` volume (SQLite) and a 64 MB `/tmp` tmpfs.
- SQLite persists in the named volume `huffaker-slack-bridge-data`.
- MCP port bound to **host loopback** (`127.0.0.1:8000`) by default.
- Healthcheck probes the unauthenticated protected-resource route
  (`huffaker_slack_bridge.healthcheck`) — no Slack credentials needed.
- `restart: unless-stopped`, CPU/memory limits (1 CPU / 512 MB),
  `stop_grace_period: 30s`, log rotation (10 MB × 3), `cap_drop: ALL`,
  `no-new-privileges`.
- **No** Docker socket, host filesystem, or unrelated mounts.
- Credentials come from `.env`/environment only — never baked into
  the image (`.dockerignore` excludes `.env`, DBs, and `AGENTS.md`).

The Compose default command is the authenticated HTTP transport; with
`MCP_HTTP_ENABLED=false` (the default) the container exits
fail-closed by design. Set `MCP_HTTP_ENABLED=true` +
`MCP_PUBLIC_BASE_URL` in `.env` for remote use.

Backup/restore/update/rollback/shutdown: `docs/OPERATIONS.md`.

## Secure HTTPS connectivity for Gemini Chat

Gemini Chat can only reach a **public HTTPS** MCP endpoint speaking
Streamable HTTP, with OAuth 2.0 (or Dynamic Client Registration).
Viable zero-cost options and their limitations:

| Option | How | Limitations |
| --- | --- | --- |
| Cloudflare Tunnel (`cloudflared`) | Outbound tunnel to a domain you control; TLS terminated by Cloudflare | Free tier OK for personal use; domain/DNS required; set MCP_PUBLIC_BASE_URL to the public origin |
| **Tailscale Funnel (recommended)** | Host-level `tailscale funnel --https=443 http://127.0.0.1:8000`; TLS terminated by Tailscale | Ports 443/8443/10000 only; beta; bandwidth limits — full guide: `docs/TAILSCALE.md` |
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

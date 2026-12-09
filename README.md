# Huffaker Slack Bridge

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![CI](https://github.com/Huffaker-Computer/huffaker-slack-bridge/actions/workflows/ci.yml/badge.svg)](https://github.com/Huffaker-Computer/huffaker-slack-bridge/actions/workflows/ci.yml)

An independently developed, open-source bridge connecting **Gemini
Chat** to **Slack** via **MCP** (Model Context Protocol). Slack is
the user interface — there is no separate chat application, and no
model-inference API is involved: Gemini generates responses inside
Gemini Chat, and this bridge transports Slack messages to and from
it through eight narrowly-scoped MCP tools.

Not affiliated with or endorsed by Slack, Google, OpenAI, or GitHub.

## Status

First functional release candidate (on the `develop` branch).
Manual initiation only: a human asks Gemini in chat, Gemini reads
Slack via MCP, and publishes its reply back to Slack. Gemini Chat
cannot be triggered automatically by external messages.

> **Remote MCP:** OAuth 2.1 + PKCE + Dynamic Client Registration is
> built in (`MCP_AUTH_MODE=oauth`, the default) and verified locally
> over real Streamable HTTP. Remote stays disabled by default and
> fails closed; the operator only supplies a public HTTPS URL
> (`MCP_PUBLIC_BASE_URL`, zero-cost tunnel options documented).
> See [docs/GEMINI_MCP_SETUP.md](docs/GEMINI_MCP_SETUP.md) and
> [docs/LIVE_INTEGRATION_CHECKLIST.md](docs/LIVE_INTEGRATION_CHECKLIST.md).

## Architecture

```mermaid
flowchart LR
    H[Human in Slack] -->|message / mention| S[Slack Workspace]
    G[Gemini Chat] -->|MCP Streamable HTTP| B[Huffaker Slack Bridge]
    B -->|Slack Web API| S
    S -->|Socket Mode / Events| B
    B -->|MCP tools| G
    C[Other AI participants<br/>e.g. ChatGPT Slack connector] -->|ordinary Slack messages| S
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for modules,
security model, and conversation controls.

## MCP tools

`list_channels` · `read_messages` · `read_thread` · `post_message` ·
`reply_to_thread` · `search_messages` · `get_pending_mentions` ·
`get_participants`

All tools have validated schemas, structured responses, server-side
authorization (workspace/channel allow-lists), bounded context, and
meaningful errors. Writes are idempotent; duplicate Slack events are
suppressed; the bot's own messages never loop back as prompts. There
is no generic Slack API execution tool.

## Quick start

Requires Python 3.11+ (3.12 recommended; current FastAPI/Starlette
require 3.11+). Keep the virtualenv **outside** iCloud-synced
storage — editable installs there intermittently lose their `.pth`
link:

```bash
python3.12 -m venv ~/.venvs/huffaker-slack-bridge
~/.venvs/huffaker-slack-bridge/bin/pip install -e ".[dev]"
```

Or with Docker (non-root, read-only rootfs, loopback-bound, healthchecked):

```bash
docker compose up -d --build
```

```bash
git clone https://github.com/Huffaker-Computer/huffaker-slack-bridge.git
cd huffaker-slack-bridge
python3 -m venv .venv
source .venv/bin/activate
pip install .
cp .env.example .env   # fill in your Slack tokens + allowed channels
huffaker-slack-bridge check
huffaker-slack-bridge serve   # stdio MCP server for local clients
```

### Slack app

Create the app from [`slack-app-manifest.yaml`](slack-app-manifest.yaml)
(minimum scopes, Socket Mode), install it, invite the bot to your
channels, and copy the `xoxb-…` / `xapp-…` tokens into `.env`.
Full steps: [docs/SLACK_SETUP.md](docs/SLACK_SETUP.md).

### Configuration

| Variable | Description |
| --- | --- |
| `SLACK_BOT_TOKEN` | Bot token (`xoxb-…`) |
| `SLACK_APP_TOKEN` | App-level token (`xapp-…`, Socket Mode) |
| `SLACK_ALLOWED_CHANNELS` | Comma-separated authorized channel IDs (fail-closed: empty = none authorized) |
| `SLACK_ALLOWED_WORKSPACES` | Optional workspace/team ID allow-list |
| `SLACK_BOT_USER_ID` | Bot user ID (bot-loop prevention) |
| `BRIDGE_ENABLED` | Global kill switch (`false` disables all tools) |
| `BRIDGE_DATABASE_PATH` | SQLite operational state path |
| `BRIDGE_MAX_CONTEXT_MESSAGES` | Context bound per read (default 50) |
| `MCP_HTTP_ENABLED` / `MCP_AUTH_MODE` / `MCP_PUBLIC_BASE_URL` | Authenticated remote MCP: OAuth 2.1+PKCE+DCR (default) or static bearer |

Never commit `.env` — it is covered by `.gitignore`.

## Documentation

- [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md) — verified official
  Gemini/Slack/MCP capabilities, limitations, blockers
- [docs/SLACK_SETUP.md](docs/SLACK_SETUP.md) — Slack app installation
- [docs/GEMINI_MCP_SETUP.md](docs/GEMINI_MCP_SETUP.md) — Gemini Chat connection
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — design & security model
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — native/Docker hosting, HTTPS options
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)
- [docs/LIVE_INTEGRATION_CHECKLIST.md](docs/LIVE_INTEGRATION_CHECKLIST.md) — step-by-step live setup
- [docs/TAILSCALE.md](docs/TAILSCALE.md) — Tailscale Serve (private) vs Funnel (public) deployment
- [docs/OPERATIONS.md](docs/OPERATIONS.md) — backup, restore, update, rollback, emergency shutdown

## Development

```bash
python3.12 -m venv ~/.venvs/huffaker-slack-bridge   # outside iCloud!
~/.venvs/huffaker-slack-bridge/bin/pip install -e ".[dev]"
~/.venvs/huffaker-slack-bridge/bin/python -m pytest -q
~/.venvs/huffaker-slack-bridge/bin/python -m compileall -q src tests
~/.venvs/huffaker-slack-bridge/bin/python -m ruff check src tests
```

Tests use mocked Slack integrations and fictional messages — no real
credentials or paid services required. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Repository layout

```text
src/huffaker_slack_bridge/   # MCP server, Slack client, auth, storage, routing
tests/                       # test suite (mocked Slack)
docs/                        # integrations, setup, architecture, deployment
slack-app-manifest.yaml      # distributable Slack app manifest
.github/workflows/ci.yml     # CI (Python 3.11–3.13)
```

## License

Licensed under the [Apache License, Version 2.0](LICENSE). See
[NOTICE](NOTICE) and [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

Copyright 2026 Tyler Huffaker

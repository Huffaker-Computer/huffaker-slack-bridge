# Huffaker Slack Bridge

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![CI](https://github.com/tylerhuffaker2-EH/huffaker-slack-bridge/actions/workflows/ci.yml/badge.svg)](https://github.com/tylerhuffaker2-EH/huffaker-slack-bridge/actions/workflows/ci.yml)

A public bridge connecting **Gemini (chat)** to **Slack** via **MCP**
(Model Context Protocol).

Huffaker Slack Bridge exposes Slack messaging as MCP tools so a Gemini
chat session can read from and post to Slack channels, and relays Slack
events back into the chat context. It is designed to run locally or as a
small service next to your MCP host.

## Status

Initial project scaffold. The MCP server, Slack client, and Gemini
integration are under active development — see the roadmap below.

## Architecture

```mermaid
flowchart LR
    G[Gemini Chat] -->|MCP client| B[Huffaker Slack Bridge]
    B -->|Slack Web API| S[Slack Workspace]
    S -->|Events / Socket Mode| B
    B -->|MCP tools| G
```

## Features (planned)

- MCP server exposing Slack tools (`post_message`, `list_channels`,
  `read_history`, `search_messages`, …) to Gemini chat
- Slack Socket Mode listener for real-time events (no public webhook URL
  required)
- Configurable channel allow-list and per-channel routing
- Environment-based secrets — no credentials in source

## Quick start

```bash
git clone https://github.com/tylerhuffaker2-EH/huffaker-slack-bridge.git
cd huffaker-slack-bridge
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env   # fill in your Slack tokens
huffaker-slack-bridge --help
```

### Configuration

Copy `.env.example` to `.env` and set:

| Variable | Description |
| --- | --- |
| `SLACK_BOT_TOKEN` | Slack bot token (`xoxb-…`) with `chat:write`, `channels:read`, `channels:history`, `search:read` scopes |
| `SLACK_APP_TOKEN` | Slack app-level token (`xapp-…`) for Socket Mode |
| `SLACK_ALLOWED_CHANNELS` | Comma-separated channel IDs the bridge may access (optional) |
| `GEMINI_MODEL` | Gemini model name used by the chat side (optional) |

Never commit `.env` — it is covered by `.gitignore`.

## Development

```bash
pip install -e ".[dev]"
python -m pytest
python -m compileall src
```

## Repository layout

```text
src/huffaker_slack_bridge/   # bridge package (MCP server + Slack client)
tests/                       # test suite
.github/workflows/ci.yml     # CI
```

## License

Licensed under the [Apache License, Version 2.0](LICENSE). See `LICENSE`
for the full text.

Copyright 2026 Tyler Huffaker

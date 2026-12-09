# Changelog

All notable changes to this project are documented here. The format
is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic
Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- First functional release candidate of Huffaker Slack Bridge:
  MCP server (official MCP Python SDK / FastMCP) exposing
  `list_channels`, `read_messages`, `read_thread`, `post_message`,
  `reply_to_thread`, `search_messages`, `get_pending_mentions`, and
  `get_participants`.
- Slack client wrapper (official slack-sdk) with Retry-After-aware
  rate-limit handling and structured errors.
- Server-side authorization (workspace/channel allow-lists), global
  `BRIDGE_ENABLED` kill switch, bounded context/request sizes, and
  local rate limiting.
- Idempotent message delivery and duplicate-event protection backed
  by SQLite operational storage; pending-mention tracking; bot-loop
  prevention.
- Participant adapter interface for future AI integrations (only the
  Gemini MCP + Slack bridge is implemented).
- Optional FastAPI health endpoint and signature-verified Slack
  Events webhook; credential-redacting logging.
- Distributable Slack app manifest (`slack-app-manifest.yaml`) with
  minimum scopes, plus setup/deployment/troubleshooting docs.
- Optional Docker support (non-root, health check, persistent volume).
- Open-source readiness files: CONTRIBUTING, SECURITY, CODE_OF_CONDUCT,
  NOTICE, THIRD_PARTY_LICENSES, issue/PR templates.

### Changed

- Minimum supported Python raised from 3.10 to **3.11**: the official
  MCP Python SDK v2 line and current FastAPI/Starlette/Uvicorn
  require Python 3.11+. See `docs/INTEGRATIONS.md`.
- CI now tests Python 3.11, 3.12, and 3.13 and runs lint + compile
  checks.

### Known limitations

- Gemini Chat requires a public HTTPS Streamable HTTP endpoint with
  OAuth 2.0 / Dynamic Client Registration. Until an operator
  supplies that front door, the remote HTTP transport stays disabled
  (stdio works locally). See `docs/GEMINI_MCP_SETUP.md`.
- Gemini Chat cannot be triggered automatically by external Slack
  messages; initiation is manual by design.
- Slack `search_messages` requires the `search:read` scope, which
  is not requested by default; without it the tool returns
  `search_unavailable`.

## [0.1.0] - 2026-12-08

### Added

- Initial project scaffold: Apache-2.0 LICENSE, Python package
  (`huffaker_slack_bridge`) with configuration and CLI entry point,
  smoke tests, and GitHub Actions CI.

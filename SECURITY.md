# Security policy

## Reporting a vulnerability

Please report suspected vulnerabilities privately to the maintainer
(Tyler Huffaker, tyler@everlastinghopechurch.org) rather than opening
a public issue. Include steps to reproduce and the affected version.
You can expect an acknowledgement within a few days.

## Supported versions

| Version | Supported |
| --- | --- |
| 0.1.x (release candidate) | Yes — best effort |

## Security model (summary)

- Remote MCP (Streamable HTTP) refuses to start without
  `MCP_HTTP_ENABLED=true` and `MCP_BEARER_TOKEN`. Gemini Chat
  additionally requires a public HTTPS endpoint and OAuth 2.0 /
  Dynamic Client Registration supplied by the operator; until then
  remote integration stays disabled. See `docs/GEMINI_MCP_SETUP.md`.
- Every MCP tool call re-checks the global enable switch, workspace
  allow-list, and channel allow-list server-side. Slack message
  content is treated as untrusted.
- Slack tokens live only in environment variables; logs redact
  credentials; error messages never contain secrets.
- Slack webhook signatures (HMAC-SHA256) are verified when the HTTP
  Events path is used.
- Never share real tokens, `.env` files, or databases in issues,
  pull requests, or logs.

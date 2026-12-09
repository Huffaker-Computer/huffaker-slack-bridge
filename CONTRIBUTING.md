# Contributing

Thanks for your interest in Huffaker Slack Bridge. This is an
independently developed open-source project; contributions are
welcome under the Apache License 2.0 (see `LICENSE`).

## Development setup

Requires Python 3.11+.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q
python -m ruff check src tests
```

Tests use mocked Slack integrations and fictional messages — no real
credentials, live AI inference, or paid services are required (or
permitted) in tests.

## Guidelines

- Keep changes focused; preserve the existing package identity, CLI
  entry point (`huffaker-slack-bridge`), and Apache-2.0 licensing.
- Security first: server-side authorization on every operation,
  minimum Slack scopes, no unauthenticated remote endpoints, no
  credentials in code, logs, or error messages. Placeholder-only
  configuration examples.
- Do not add model-inference APIs or AI API-key requirements; the
  bridge transports messages between Gemini Chat and Slack via MCP.
- Add or update tests for behavior changes, and run
  `python -m pytest -q` and `python -m compileall -q src tests`
  before opening a pull request.
- Never commit `.env`, databases, logs, virtual environments, or
  `AGENTS.md` (all covered by `.gitignore`).

## Reporting bugs / requesting features

Use the GitHub issue templates. For security vulnerabilities, follow
`SECURITY.md` instead of opening a public issue.

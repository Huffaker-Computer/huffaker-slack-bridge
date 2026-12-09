# Third-party dependency licensing

Huffaker Slack Bridge is licensed under the Apache License 2.0 (see
`LICENSE`). Runtime and development dependencies, with their
licenses (verify against each project's own LICENSE file):

| Dependency | Purpose | License |
| --- | --- | --- |
| [mcp](https://pypi.org/project/mcp/) (official MCP Python SDK) | MCP server / FastMCP transports | MIT |
| [slack-sdk](https://pypi.org/project/slack-sdk/) (official Slack SDK for Python) | Slack Web API + Socket Mode | MIT |
| [fastapi](https://pypi.org/project/fastapi/) | Optional health/webhook HTTP app | MIT |
| [uvicorn](https://pypi.org/project/uvicorn/) | ASGI server for HTTP transports | BSD-3-Clause |
| [pydantic](https://pypi.org/project/pydantic/) (transitive via mcp/fastapi) | Schema validation | MIT |
| [starlette](https://pypi.org/project/starlette/) (transitive) | ASGI framework | BSD-3-Clause |
| [httpx](https://pypi.org/project/httpx/) (dev/test) | HTTP client for tests | BSD-3-Clause |
| [pytest](https://pypi.org/project/pytest/) (dev) | Test framework | MIT |
| [ruff](https://pypi.org/project/ruff/) (dev) | Linter | MIT |

Transitive dependencies inherit their own licenses; run
`pip install -e ".[dev]"` and consult each package's metadata
(`pip show <package>`) for authoritative terms. No dependency is
vendored into this repository.

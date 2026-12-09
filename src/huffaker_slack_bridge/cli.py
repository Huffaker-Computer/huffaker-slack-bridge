"""Command-line entry point for Huffaker Slack Bridge."""

from __future__ import annotations

import argparse

from . import __version__
from .config import Config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="huffaker-slack-bridge",
        description="Bridge connecting Gemini chat to Slack via MCP.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)

    config = Config.from_env()
    missing = config.missing_required()
    if missing:
        print(
            "Huffaker Slack Bridge: missing required environment "
            f"variable(s): {', '.join(missing)}. "
            "Copy .env.example to .env and fill in your Slack tokens."
        )
        return 2

    print(
        "Huffaker Slack Bridge: configuration OK "
        f"(model={config.gemini_model}, "
        f"allowed_channels={len(config.slack_allowed_channels)}). "
        "MCP server implementation is under development."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

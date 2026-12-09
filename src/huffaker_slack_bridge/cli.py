"""Command-line entry point for Huffaker Slack Bridge.

Subcommands:
  check    Validate configuration and print health (default when no
           subcommand is given, preserving the original scaffold
           behavior of reporting missing variables with exit code 2).
  serve    Run the MCP server (stdio by default; --transport http
           for authenticated Streamable HTTP).
  health   Print the JSON health status.
"""

from __future__ import annotations

import argparse
import json

from . import __version__
from .config import Config
from .logging_setup import configure_logging, get_logger

logger = get_logger(__name__)


def _load_config() -> Config:
    config = Config.from_env()
    configure_logging(config.log_level)
    return config


def _check(config: Config) -> int:
    problems = config.validate()
    missing = config.missing_required()
    if missing:
        print(
            "Huffaker Slack Bridge: missing required environment "
            f"variable(s): {', '.join(missing)}. "
            "Copy .env.example to .env and fill in your Slack tokens."
        )
        return 2
    if problems:
        for problem in problems:
            print(f"Huffaker Slack Bridge: configuration problem: {problem}")
        return 2
    print(
        "Huffaker Slack Bridge: configuration OK "
        f"(model={config.gemini_model}, "
        f"allowed_channels={len(config.slack_allowed_channels)}, "
        f"enabled={config.integration_enabled})."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="huffaker-slack-bridge",
        description="Bridge connecting Gemini chat to Slack via MCP.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")
    check = sub.add_parser("check", help="Validate configuration (default).")
    check.add_argument(
        "--live", action="store_true",
        help="Also verify Slack bot identity via auth.test (live call).",
    )
    serve = sub.add_parser("serve", help="Run the MCP server.")
    serve.add_argument(
        "--transport", choices=["stdio", "http"], default="stdio",
        help="stdio (local, default) or http (authenticated Streamable HTTP).",
    )
    sub.add_parser("health", help="Print JSON health status.")
    args = parser.parse_args(argv)

    config = _load_config()

    if args.command == "health":
        from .health import health_status
        from .storage import Storage

        storage = Storage(config.database_path)
        try:
            print(json.dumps(health_status(config, storage), indent=2))
        finally:
            storage.close()
        return 0

    if args.command == "check" and getattr(args, "live", False):
        rc = _check(config)
        if rc != 0:
            return rc
        from .errors import BridgeError
        from .slack_client import SlackClient

        try:
            identity = SlackClient(token=config.slack_bot_token).verify_bot_identity()
        except BridgeError as exc:
            print(
                f"Huffaker Slack Bridge: live Slack check failed: "
                f"{exc.code} - {exc.message}"
            )
            return 2
        user_label = identity["user"] or identity["user_id"]
        team_label = identity["team"] or identity["team_id"]
        print(
            "Huffaker Slack Bridge: live Slack identity OK "
            f"(user={user_label}, team={team_label})."
        )
        return 0

    if args.command == "serve":
        problems = config.validate()
        if problems:
            for problem in problems:
                print(f"Huffaker Slack Bridge: configuration problem: {problem}")
            return 2
        from .mcp_server import run_server

        return run_server(config, transport=args.transport)

    return _check(config)


if __name__ == "__main__":
    raise SystemExit(main())

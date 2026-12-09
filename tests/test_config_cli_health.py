import json

from huffaker_slack_bridge.cli import main
from huffaker_slack_bridge.config import Config
from huffaker_slack_bridge.health import health_status


def test_config_defaults_missing(monkeypatch):
    for var in ["SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "SLACK_ALLOWED_CHANNELS",
                "MCP_HTTP_ENABLED", "MCP_BEARER_TOKEN", "BRIDGE_ENABLED"]:
        monkeypatch.delenv(var, raising=False)
    cfg = Config.from_env()
    assert cfg.missing_required() == ["SLACK_BOT_TOKEN", "SLACK_APP_TOKEN"]
    assert cfg.integration_enabled is True
    assert cfg.mcp_http_enabled is False


def test_config_http_requires_token():
    # Default mode is oauth: enabling HTTP without a public base URL fails closed.
    cfg = Config(slack_bot_token="x", slack_app_token="y", mcp_http_enabled=True)
    assert any("MCP_PUBLIC_BASE_URL" in p for p in cfg.validate())
    # Bearer mode still requires the token.
    bearer = Config(
        slack_bot_token="x", slack_app_token="y", mcp_http_enabled=True,
        mcp_auth_mode="bearer",
    )
    assert any("MCP_BEARER_TOKEN" in p for p in bearer.validate())


def test_config_bounds_validated():
    cfg = Config(slack_bot_token="x", slack_app_token="y", max_context_messages=9999)
    assert any("BRIDGE_MAX_CONTEXT_MESSAGES" in p for p in cfg.validate())


def test_config_channel_fail_closed():
    cfg = Config()
    assert cfg.channel_allowed("C1") is False
    cfg2 = Config(slack_allowed_channels=("C1",))
    assert cfg2.channel_allowed("C1") is True
    assert cfg2.channel_allowed("C2") is False


def test_cli_check_missing_returns_2(monkeypatch, capsys):
    monkeypatch.delenv("SLACK_BOT_TOKEN", raising=False)
    monkeypatch.delenv("SLACK_APP_TOKEN", raising=False)
    assert main(["check"]) == 2
    assert "SLACK_BOT_TOKEN" in capsys.readouterr().out


def test_cli_check_ok(monkeypatch):
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-test")
    monkeypatch.setenv("SLACK_APP_TOKEN", "xapp-test")
    assert main(["check"]) == 0


def test_cli_health_json(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-test")
    monkeypatch.setenv("SLACK_APP_TOKEN", "xapp-test")
    monkeypatch.setenv("BRIDGE_DATABASE_PATH", str(tmp_path / "h.db"))
    assert main(["health"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "ok"
    assert payload["remote_mcp_enabled"] is False


def test_health_status_disabled(config, storage):
    disabled = Config(
        slack_bot_token="x", slack_app_token="y", integration_enabled=False,
        slack_allowed_channels=config.slack_allowed_channels,
    )
    status = health_status(disabled, storage)
    assert status["status"] == "disabled"
    assert status["integration_enabled"] is False

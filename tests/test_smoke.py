from huffaker_slack_bridge import __version__
from huffaker_slack_bridge.config import Config


def test_version_present():
    assert __version__


def test_config_from_env_defaults(monkeypatch):
    monkeypatch.delenv("SLACK_BOT_TOKEN", raising=False)
    monkeypatch.delenv("SLACK_APP_TOKEN", raising=False)
    monkeypatch.delenv("SLACK_ALLOWED_CHANNELS", raising=False)
    config = Config.from_env()
    assert config.missing_required() == ["SLACK_BOT_TOKEN", "SLACK_APP_TOKEN"]


def test_config_parses_channels(monkeypatch):
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-test")
    monkeypatch.setenv("SLACK_APP_TOKEN", "xapp-test")
    monkeypatch.setenv("SLACK_ALLOWED_CHANNELS", "C1, C2,,C3")
    config = Config.from_env()
    assert config.slack_allowed_channels == ("C1", "C2", "C3")
    assert config.missing_required() == []

import json

from kicktipp_bot.config import Config


def test_reload_from_env_handles_empty_ints(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "KICKTIPP_RUN_EVERY_X_MINUTES": "",
                "KICKTIPP_HOURS_UNTIL_GAME": "",
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(Config, "CONFIG_FILE_PATH", str(config_path))
    Config.reload_from_env()

    assert Config.RUN_EVERY_X_MINUTES == 60
    assert Config.HOURS_UNTIL_GAME == 2


def test_validate_required_config():
    Config.EMAIL = None
    Config.PASSWORD = None
    Config.NAME_OF_COMPETITION = None
    assert Config.validate_required_config() is False

    Config.EMAIL = "user@example.com"
    Config.PASSWORD = "secret"
    Config.NAME_OF_COMPETITION = "league"
    assert Config.validate_required_config() is True


def test_interactive_login_only_requires_competition(monkeypatch):
    monkeypatch.setattr(Config, "BROWSER_URL", "http://browser:4444")
    monkeypatch.setattr(Config, "EMAIL", None)
    monkeypatch.setattr(Config, "PASSWORD", None)
    monkeypatch.setattr(Config, "NAME_OF_COMPETITION", "league")
    assert Config.validate_required_config() is True
    monkeypatch.setattr(Config, "NAME_OF_COMPETITION", "")
    assert Config.validate_required_config() is False

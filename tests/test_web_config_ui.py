import json
from contextlib import contextmanager
from unittest.mock import Mock

import requests

from kicktipp_bot import web_config_ui
from kicktipp_bot.core.authentication import AuthenticationError, LoginRequiredError
from kicktipp_bot.health import HealthStatus
from kicktipp_bot.webdriver.webdriver_manager import BrowserBusyError


def test_desktop_ui_downloads_extension_without_requesting_login_password(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    config_path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(web_config_ui, "CONFIG_FILE_PATH", str(config_path))
    monkeypatch.setattr(web_config_ui.Config, "EXECUTION_MODE", "desktop")
    driver = Mock()
    monkeypatch.setattr(web_config_ui.WebDriverManager, "create_driver", driver)
    client = web_config_ui.app.test_client()
    page = client.get("/").get_data(as_text=True)
    assert 'href="/desktop-extension.zip"' in page
    assert 'name="KICKTIPP_NAME_OF_COMPETITION"' in page
    assert 'name="KICKTIPP_EMAIL"' not in page and 'name="KICKTIPP_PASSWORD"' not in page
    assert 'id="browser-open-btn"' not in page and 'id="login-test-btn"' not in page
    assert client.post("/test-login").status_code == 409
    driver.assert_not_called()


def test_save_updates_config(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    config_path.write_text("{}", encoding="utf-8")

    monkeypatch.setattr(web_config_ui, "CONFIG_FILE_PATH", str(config_path))

    client = web_config_ui.app.test_client()
    response = client.post(
        "/save",
        data={
            "KICKTIPP_EMAIL": "user@example.com",
            "KICKTIPP_PASSWORD": "secret",
            "KICKTIPP_NAME_OF_COMPETITION": "league",
            "TIP_SCHEMA": "balanced",
        },
    )

    assert response.status_code == 302
    payload = json.loads(config_path.read_text(encoding="utf-8"))
    assert payload["KICKTIPP_EMAIL"] == "user@example.com"


def test_export_env_writes_env_file(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    config_path.write_text("{}", encoding="utf-8")

    monkeypatch.setattr(web_config_ui, "CONFIG_FILE_PATH", str(config_path))
    monkeypatch.chdir(tmp_path)

    client = web_config_ui.app.test_client()
    response = client.post(
        "/export-env",
        data={
            "KICKTIPP_EMAIL": "user@example.com",
            "KICKTIPP_PASSWORD": "secret",
            "KICKTIPP_NAME_OF_COMPETITION": "league",
            "TIP_SCHEMA": "balanced",
        },
    )

    assert response.status_code == 302
    env_path = tmp_path / ".env"
    assert env_path.exists()
    env_text = env_path.read_text(encoding="utf-8")
    assert "KICKTIPP_EMAIL=user@example.com" in env_text


def test_test_endpoint_rejects_invalid_quotes():
    client = web_config_ui.app.test_client()
    response = client.post(
        "/test",
        data={
            "home_team": "A",
            "away_team": "B",
            "quotes": "1.0,2.0",
        },
    )

    assert response.status_code == 400


def test_test_login_missing_config(monkeypatch):
    monkeypatch.setattr(web_config_ui.Config, "validate_required_config", lambda: False)
    client = web_config_ui.app.test_client()
    response = client.post("/test-login")

    assert response.status_code == 400


def test_test_login_auth_failure(monkeypatch, caplog):
    monkeypatch.setattr(web_config_ui.Config, "validate_required_config", lambda: True)

    class DummyDriver:
        def quit(self):
            return None

    monkeypatch.setattr(web_config_ui.WebDriverManager, "create_driver", lambda headless_override=True: DummyDriver())

    def fake_login(_self):
        raise AuthenticationError("bad creds")

    monkeypatch.setattr(web_config_ui.Authenticator, "login", fake_login)

    client = web_config_ui.app.test_client()
    response = client.post("/test-login")

    assert response.status_code == 401
    assert response.get_json()["error"] == "Login fehlgeschlagen: bad creds"
    assert "Login test failed: bad creds" in caplog.text


def test_test_pushover_handles_request_error(monkeypatch):
    monkeypatch.setattr(web_config_ui.Config, "PUSHOVER_USER_KEY", "user")
    monkeypatch.setattr(web_config_ui.Config, "PUSHOVER_API_TOKEN", "token")
    monkeypatch.setattr(web_config_ui.Config, "reload_from_env", classmethod(lambda cls: None))

    def fake_post(*_args, **_kwargs):
        raise requests.RequestException("fail")

    monkeypatch.setattr(web_config_ui.requests, "post", fake_post)

    client = web_config_ui.app.test_client()
    response = client.post("/test-pushover", json={"message": "hello"})

    assert response.status_code == 502


def test_manual_login_confirmation_and_expiry(monkeypatch):
    monkeypatch.setattr(web_config_ui.Config, "BROWSER_URL", "http://browser:4444")
    health = HealthStatus()
    monkeypatch.setattr(web_config_ui, "health_status", health)
    notification = Mock()
    monkeypatch.setattr(web_config_ui.NotificationManager, "send_login_required_notification", notification)
    confirm = Mock(side_effect=LoginRequiredError("Please log in"))
    monkeypatch.setattr(web_config_ui.Authenticator, "confirm_login", confirm)
    driver = Mock()

    @contextmanager
    def session(**kwargs):
        yield driver

    monkeypatch.setattr(web_config_ui.WebDriverManager, "browser_session", session)
    client = web_config_ui.app.test_client()
    for _ in range(2):
        response = client.post("/api/browser/confirm")
        assert response.status_code == 409
        assert response.get_json()["status"] == "login_required"
    notification.assert_called_once()
    assert health.run_requested is False

    confirm.side_effect = None
    response = client.post("/api/browser/confirm")
    assert response.status_code == 200
    assert health.login_required is False
    assert health.run_requested is True
    driver.quit.assert_not_called()


def test_login_confirmation_reports_busy_browser(monkeypatch):
    monkeypatch.setattr(web_config_ui.Config, "BROWSER_URL", "http://browser:4444")

    @contextmanager
    def session(**kwargs):
        raise BrowserBusyError("busy")
        yield

    monkeypatch.setattr(web_config_ui.WebDriverManager, "browser_session", session)
    response = web_config_ui.app.test_client().post("/api/browser/confirm")
    assert response.status_code == 409
    assert response.get_json()["error"] == "busy"


def test_browser_controls_reject_cross_origin_requests():
    client = web_config_ui.app.test_client()
    response = client.post("/api/browser/confirm", headers={"Origin": "https://untrusted.example"})
    assert response.status_code == 403

from datetime import datetime
from unittest.mock import Mock

import requests

from kicktipp_bot.config import Config
from kicktipp_bot.core.notifications import NotificationManager


def test_notifications_skip_on_dry_run(monkeypatch):
    Config.DRY_RUN = True
    Config.PUSHOVER_USER_KEY = "user"
    Config.PUSHOVER_API_TOKEN = "token"

    called = {"count": 0}

    def fake_post(*_args, **_kwargs):
        called["count"] += 1
        class Resp:
            def raise_for_status(self):
                return None
        return Resp()

    monkeypatch.setattr("requests.post", fake_post)

    manager = NotificationManager()
    manager.send_all_notifications(
        datetime.now(),
        "Home",
        "Away",
        ["1", "2", "3"],
        (1, 0),
    )

    assert called["count"] == 0


def test_notifications_send_pushover(monkeypatch):
    Config.DRY_RUN = False
    Config.PUSHOVER_USER_KEY = "user"
    Config.PUSHOVER_API_TOKEN = "token"
    Config.PUSHOVER_DEVICE = None
    Config.PUSHOVER_PRIORITY = None
    Config.PUSHOVER_SOUND = None

    called = {"count": 0, "payload": None}

    def fake_post(_url, data=None, timeout=0):
        called["count"] += 1
        called["payload"] = data
        class Resp:
            def raise_for_status(self):
                return None
        return Resp()

    monkeypatch.setattr("requests.post", fake_post)

    manager = NotificationManager()
    manager.send_all_notifications(
        datetime.now(),
        "Home",
        "Away",
        ["1", "2", "3"],
        (1, 0),
    )

    assert called["count"] == 1
    assert called["payload"]["user"] == "user"
    assert called["payload"]["token"] == "token"


def test_notifications_handle_request_failure(monkeypatch):
    Config.DRY_RUN = False
    Config.PUSHOVER_USER_KEY = "user"
    Config.PUSHOVER_API_TOKEN = "token"

    def fake_post(*_args, **_kwargs):
        raise Exception("network down")

    monkeypatch.setattr("requests.post", fake_post)

    manager = NotificationManager()
    manager.send_all_notifications(
        datetime.now(),
        "Home",
        "Away",
        ["1", "2", "3"],
        (1, 0),
    )


def test_manual_login_notification_uses_configured_pushover_and_logs_failure(monkeypatch, caplog):
    monkeypatch.setattr(Config, "DRY_RUN", False)
    monkeypatch.setattr(Config, "PUSHOVER_USER_KEY", "test-user")
    monkeypatch.setattr(Config, "PUSHOVER_API_TOKEN", "test-token")
    post = Mock(return_value=Mock())
    monkeypatch.setattr("requests.post", post)
    manager = NotificationManager()
    manager.send_login_required_notification("Please log in")
    assert post.call_args.kwargs["data"]["message"] == "Please log in"
    post.return_value.raise_for_status.assert_called_once()
    post.side_effect = requests.RequestException("network down")
    manager.send_login_required_notification("Please log in")
    assert "Could not send manual login notification" in caplog.text

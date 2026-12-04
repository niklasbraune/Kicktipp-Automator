from contextlib import contextmanager
from unittest.mock import Mock

import pytest

from kicktipp_bot import main
from kicktipp_bot.core.authentication import LoginRequiredError
from kicktipp_bot.health import HealthStatus


def test_login_required_pauses_tipping_and_notifies_once(monkeypatch):
    health = HealthStatus()
    monkeypatch.setattr(main, "health_status", health)
    notification = Mock()
    monkeypatch.setattr(main.NotificationManager, "send_login_required_notification", notification)
    monkeypatch.setattr(main.Authenticator, "login", Mock(side_effect=LoginRequiredError("login needed")))
    tipper = Mock()
    monkeypatch.setattr(main, "GameTipper", tipper)

    @contextmanager
    def session():
        yield Mock()

    monkeypatch.setattr(main.WebDriverManager, "browser_session", session)
    for _ in range(2):
        with pytest.raises(LoginRequiredError):
            main.KicktippBot().run()

    tipper.assert_not_called()
    notification.assert_called_once()
    assert health.login_required is True
    assert health.failed_runs == 0


def test_scheduler_does_not_retry_while_waiting_for_manual_login(monkeypatch):
    health = HealthStatus()
    monkeypatch.setattr(main, "health_status", health)
    monkeypatch.setattr(main.sys, "argv", ["run.py"])
    monkeypatch.setattr(main.signal, "signal", Mock())
    monkeypatch.setattr(main.Config, "reload_from_env", Mock())
    monkeypatch.setattr(main.Config, "validate_required_config", lambda: True)
    monitor = Mock()
    monkeypatch.setattr(main, "health_monitor", monitor)
    shutdown = Mock()
    monkeypatch.setattr(main.WebDriverManager, "shutdown", shutdown)

    def run():
        health.mark_login_required("login needed")
        raise LoginRequiredError("login needed")

    run_mock = Mock(side_effect=run)
    monkeypatch.setattr(main, "run_bot", run_mock)
    monkeypatch.setattr(main, "sleep", Mock(side_effect=[None, None, KeyboardInterrupt]))

    main.main()

    run_mock.assert_called_once()
    assert health.login_required is True
    monitor.start_health_server.assert_called_once()
    monitor.stop_health_server.assert_called_once()
    shutdown.assert_called_once()


def test_desktop_scheduler_uses_bridge_without_starting_selenium(monkeypatch):
    health = HealthStatus()
    monkeypatch.setattr(main, "health_status", health)
    monkeypatch.setattr(main.sys, "argv", ["run.py"])
    monkeypatch.setattr(main.signal, "signal", Mock())
    monkeypatch.setattr(main.Config, "EXECUTION_MODE", "desktop")
    monkeypatch.setattr(main.Config, "RUN_EVERY_X_MINUTES", 0)
    monkeypatch.setattr(main.Config, "reload_from_env", Mock())
    monkeypatch.setattr(main.Config, "validate_required_config", lambda: True)
    monkeypatch.setattr(main, "health_monitor", Mock())
    monkeypatch.setattr(main.WebDriverManager, "shutdown", Mock())
    bridge = Mock()
    monkeypatch.setattr(main, "desktop_bridge", bridge)
    run = Mock()
    monkeypatch.setattr(main, "run_bot", run)

    main.main()

    bridge.enqueue.assert_called_once()
    bridge.wait.assert_called_once_with(bridge.enqueue.return_value)
    run.assert_not_called()

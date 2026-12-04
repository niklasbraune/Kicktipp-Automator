import sys
import threading
from unittest.mock import Mock, PropertyMock

import pytest
from selenium.common.exceptions import InvalidSessionIdException, WebDriverException

from kicktipp_bot.config import Config
from kicktipp_bot.webdriver.webdriver_manager import WebDriverManager, BrowserBusyError


def test_is_headless_mode(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["run.py", "--headless"])
    assert WebDriverManager._is_headless_mode() is True

    monkeypatch.setattr(sys, "argv", ["run.py"])
    assert WebDriverManager._is_headless_mode() is False


def test_create_driver_uses_headless_options(monkeypatch):
    created = {"options": None}

    class DummyChrome:
        def __init__(self, options=None):
            created["options"] = options

    monkeypatch.setattr("selenium.webdriver.Chrome", DummyChrome)

    driver = WebDriverManager.create_driver(headless_override=True)
    assert created["options"] is not None
    assert any("--headless" in arg for arg in created["options"].arguments)
    assert driver is not None


@pytest.fixture
def remote_browser(monkeypatch):
    monkeypatch.setattr(Config, "BROWSER_URL", "http://browser:4444")
    monkeypatch.setattr(WebDriverManager, "_driver", None)
    monkeypatch.setattr(WebDriverManager, "_keepalive_thread", None)
    monkeypatch.setattr(WebDriverManager, "_keepalive_stop", threading.Event())
    factory = Mock(return_value=Mock())
    monkeypatch.setattr("selenium.webdriver.Remote", factory)
    yield factory
    WebDriverManager.shutdown()


def test_remote_browser_is_visible_and_reused_between_operations(remote_browser):
    with WebDriverManager.browser_session() as first:
        pass
    with WebDriverManager.browser_session(headless_override=True) as second:
        assert second is first

    first.quit.assert_not_called()
    remote_browser.assert_called_once()
    args = remote_browser.call_args.kwargs["options"].arguments
    assert "--user-data-dir=/home/seluser/browser-profile" in args
    assert not any(arg.startswith("--headless") for arg in args)
    WebDriverManager.shutdown()
    first.quit.assert_called_once()


def test_ended_remote_session_is_recreated(remote_browser):
    first = WebDriverManager.create_driver()
    type(first).current_url = PropertyMock(side_effect=InvalidSessionIdException())
    replacement = Mock()
    remote_browser.return_value = replacement

    assert WebDriverManager.create_driver() is replacement
    first.quit.assert_called_once()
    assert remote_browser.call_count == 2


def test_failed_browser_initialization_does_not_cache_a_session(remote_browser):
    driver = remote_browser.return_value
    driver.set_page_load_timeout.side_effect = WebDriverException("initialization failed")
    with pytest.raises(WebDriverException):
        WebDriverManager.create_driver()
    assert WebDriverManager._driver is None
    driver.quit.assert_called_once()


def test_browser_controls_do_not_interrupt_an_active_run(remote_browser):
    entered = threading.Event()
    release = threading.Event()

    def use_browser():
        with WebDriverManager.browser_session():
            entered.set()
            release.wait(5)

    worker = threading.Thread(target=use_browser)
    worker.start()
    try:
        assert entered.wait(5)
        with pytest.raises(BrowserBusyError):
            with WebDriverManager.browser_session(blocking=False):
                pytest.fail("Concurrent browser access was allowed")
    finally:
        release.set()
        worker.join(5)

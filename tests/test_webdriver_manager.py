import sys

from kicktipp_bot.webdriver.webdriver_manager import WebDriverManager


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

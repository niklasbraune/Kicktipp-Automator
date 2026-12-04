from unittest.mock import Mock

import pytest
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By

from kicktipp_bot.core import authentication
from kicktipp_bot.core.authentication import AuthenticationError, Authenticator


@pytest.fixture
def login_setup(monkeypatch):
    monkeypatch.setattr(authentication.Config, "EMAIL", "user@example.com")
    monkeypatch.setattr(authentication.Config, "PASSWORD", "test-password")
    monkeypatch.setattr(authentication.SeleniumUtils, "wait_for_page_load", lambda driver: True)
    driver = Mock()
    authenticator = Authenticator(driver)
    monkeypatch.setattr(authenticator, "_enter_credentials", Mock())
    monkeypatch.setattr(authenticator, "_submit_login", Mock())
    monkeypatch.setattr(authenticator, "_verify_login", Mock())
    return driver, authenticator


def test_login_without_security_check(login_setup):
    driver, authenticator = login_setup
    driver.find_elements.return_value = []

    authenticator.login()

    authenticator._submit_login.assert_called_once()
    authenticator._verify_login.assert_called_once()


def test_login_waits_for_security_check_before_submitting(login_setup, monkeypatch):
    driver, authenticator = login_setup
    widget = Mock()
    widget.get_attribute.side_effect = [None, "true"]
    driver.find_elements.return_value = [widget]

    class ImmediateWait:
        def __init__(self, waited_driver, timeout, **kwargs):
            assert waited_driver is driver
            assert timeout == 30

        def until(self, condition):
            assert not condition(driver)
            authenticator._submit_login.assert_not_called()
            assert condition(driver)

    monkeypatch.setattr(authentication, "WebDriverWait", ImmediateWait, raising=False)

    authenticator.login()

    driver.find_elements.assert_any_call(By.CSS_SELECTOR, ".cf-turnstile")
    authenticator._submit_login.assert_called_once()
    authenticator._verify_login.assert_called_once()


def test_incomplete_security_check_does_not_submit(login_setup, monkeypatch):
    driver, authenticator = login_setup
    driver.find_elements.return_value = [Mock()]

    class TimedOutWait:
        def __init__(self, *args, **kwargs):
            pass

        def until(self, condition):
            raise TimeoutException()

    monkeypatch.setattr(authentication, "WebDriverWait", TimedOutWait, raising=False)

    with pytest.raises(AuthenticationError, match="Sicherheitspr"):
        authenticator.login()

    authenticator._submit_login.assert_not_called()
    authenticator._verify_login.assert_not_called()


def test_security_check_driver_error_is_not_ignored(login_setup):
    driver, authenticator = login_setup
    driver.find_elements.side_effect = WebDriverException("browser disconnected")

    with pytest.raises(AuthenticationError, match="WebDriver error during login"):
        authenticator.login()

    authenticator._submit_login.assert_not_called()

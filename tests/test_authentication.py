from unittest.mock import Mock

import pytest
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By

from kicktipp_bot.core import authentication
from kicktipp_bot.core.authentication import AuthenticationError, Authenticator, LoginRequiredError


@pytest.fixture
def login_setup(monkeypatch):
    monkeypatch.setattr(authentication.Config, "BROWSER_URL", None)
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


@pytest.mark.parametrize("authenticated", [True, False])
def test_interactive_login_reuses_session_or_requests_user(monkeypatch, authenticated):
    monkeypatch.setattr(authentication.Config, "BROWSER_URL", "http://browser:4444")
    monkeypatch.setattr(authentication.Config, "EMAIL", None)
    monkeypatch.setattr(authentication.Config, "PASSWORD", None)
    monkeypatch.setattr(authentication.SeleniumUtils, "wait_for_page_load", lambda driver: True)
    driver = Mock()
    driver.find_elements.return_value = [Mock()] if authenticated else []
    authenticator = Authenticator(driver)
    authenticator._enter_credentials = Mock()
    authenticator._submit_login = Mock()

    if authenticated:
        authenticator.login()
        driver.get.assert_called_once_with(authentication.Config.PROFILE_URL)
    else:
        with pytest.raises(LoginRequiredError):
            authenticator.login()
        assert driver.get.call_args_list[-1].args == (authentication.Config.LOGIN_URL,)

    authenticator._enter_credentials.assert_not_called()
    authenticator._submit_login.assert_not_called()


def test_login_confirmation_rejects_anonymous_home_page(monkeypatch):
    monkeypatch.setattr(authentication.SeleniumUtils, "wait_for_page_load", lambda driver: True)
    driver = Mock()
    driver.current_url = authentication.Config.BASE_URL
    driver.find_elements.return_value = []

    with pytest.raises(LoginRequiredError):
        Authenticator(driver).confirm_login()


def test_legacy_login_does_not_accept_home_page_without_authentication(monkeypatch):
    monkeypatch.setattr(authentication.SeleniumUtils, "safe_find_element", lambda *args, **kwargs: None)
    driver = Mock()
    driver.current_url = authentication.Config.BASE_URL
    with pytest.raises(AuthenticationError, match="Login failed"):
        Authenticator(driver)._verify_login()

"""Authentication module for Kicktipp login functionality."""

import logging
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support.ui import WebDriverWait
from selenium.common.exceptions import (
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)

from ..config import Config
from ..utils.selenium_utils import SeleniumUtils

logger = logging.getLogger(__name__)


class AuthenticationError(Exception):
    """Custom exception for authentication failures."""
    pass


class LoginRequiredError(AuthenticationError):
    """The user must authenticate in the persistent interactive browser."""


class Authenticator:
    """Handles user authentication for Kicktipp."""

    LOGOUT_XPATH = (
        "//a[contains(@href,'logout') or contains(@href,'abmelden') "
        "or contains(normalize-space(.),'Logout') or contains(normalize-space(.),'Abmelden')]"
    )

    def __init__(self, driver: WebDriver):
        self.driver = driver

    def login(self) -> None:
        """Perform login to Kicktipp."""
        if Config.BROWSER_URL:
            self._restore_session()
            return

        if not Config.EMAIL or not Config.PASSWORD:
            raise AuthenticationError("Email and password must be configured")

        logger.info("Starting login process...")

        try:
            # Navigate to login page
            logger.debug("Navigating to login page")
            self.driver.get(Config.LOGIN_URL)

            # Wait for page to load
            if not SeleniumUtils.wait_for_page_load(self.driver):
                raise AuthenticationError("Login page failed to load")

            # Enter credentials
            self._enter_credentials()

            self._wait_for_security_check()

            # Submit login form
            self._submit_login()

            # Verify login success
            self._verify_login()

            logger.info("Login completed successfully")

        except AuthenticationError:
            raise
        except WebDriverException as e:
            raise AuthenticationError(f"WebDriver error during login: {e}")
        except Exception as e:
            raise AuthenticationError(f"Unexpected error during login: {e}")

    def _is_authenticated(self) -> bool:
        return bool(self.driver.find_elements(
            By.XPATH, self.LOGOUT_XPATH,
        ))

    def confirm_login(self) -> None:
        """Verify the server-side session, not merely the disappearance of a form."""
        try:
            self.driver.get(Config.PROFILE_URL)
            if not SeleniumUtils.wait_for_page_load(self.driver):
                raise AuthenticationError("Profilseite konnte nicht geladen werden")
            if not self._is_authenticated():
                raise LoginRequiredError(
                    "Bitte im Browser bei Kicktipp anmelden und die Sicherheitsprüfung "
                    "bestätigen. Danach in der Config UI auf 'Anmeldung bestätigen' klicken."
                )
            logger.info("Existing Kicktipp session verified")
        except WebDriverException as e:
            raise AuthenticationError(f"Could not verify saved login: {e}") from e

    def _restore_session(self) -> None:
        try:
            self.confirm_login()
        except LoginRequiredError:
            self.driver.get(Config.LOGIN_URL)
            if not SeleniumUtils.wait_for_page_load(self.driver):
                raise AuthenticationError("Login page failed to load")
            raise

    def _enter_credentials(self) -> None:
        """Enter email and password in the login form."""
        logger.debug("Entering login credentials")

        # Find email field
        email_field = SeleniumUtils.safe_find_element(
            self.driver, By.ID, "kennung")
        if not email_field:
            raise AuthenticationError("Could not find email input field")

        # Find password field
        password_field = SeleniumUtils.safe_find_element(
            self.driver, By.ID, "passwort")
        if not password_field:
            raise AuthenticationError("Could not find password input field")

        # Enter credentials
        if not SeleniumUtils.safe_send_keys(email_field, Config.EMAIL, "email field"):
            raise AuthenticationError("Failed to enter email")

        if not SeleniumUtils.safe_send_keys(password_field, Config.PASSWORD, "password field"):
            raise AuthenticationError("Failed to enter password")

        logger.debug("Credentials entered successfully")

    def _wait_for_security_check(self) -> None:
        """Wait for Kicktipp's automatic security check without bypassing it."""
        if not self.driver.find_elements(By.CSS_SELECTOR, ".cf-turnstile"):
            return

        logger.info("Waiting for Kicktipp security check...")
        try:
            WebDriverWait(
                self.driver,
                30,
                ignored_exceptions=(StaleElementReferenceException,),
            ).until(
                lambda driver: any(
                    widget.get_attribute("success") == "true"
                    for widget in driver.find_elements(By.CSS_SELECTOR, ".cf-turnstile")
                )
            )
        except TimeoutException as e:
            raise AuthenticationError(
                "Kicktipp-Sicherheitsprüfung (Cloudflare Turnstile) wurde nicht "
                "innerhalb von 30 Sekunden abgeschlossen. Möglicherweise ist "
                "eine manuelle Bestätigung erforderlich; diese kann der "
                "Headless-Bot nicht durchführen."
            ) from e

        logger.info("Kicktipp security check completed")

    def _submit_login(self) -> None:
        """Submit the login form."""
        logger.debug("Submitting login form")

        submit_button = SeleniumUtils.safe_find_element(
            self.driver, By.NAME, "submitbutton")
        if not submit_button:
            raise AuthenticationError("Could not find login submit button")

        if not SeleniumUtils.safe_click(submit_button, "login submit button"):
            raise AuthenticationError("Failed to click login submit button")

    def _verify_login(self) -> None:
        """Verify that login was successful."""
        logger.debug("Verifying login success")

        try:
            current_url = self.driver.current_url

            # Check for a logout link (indicates logged-in state)
            logout_link = SeleniumUtils.safe_find_element(
                self.driver,
                By.XPATH,
                self.LOGOUT_XPATH,
                timeout=3
            )
            if logout_link:
                logger.info("Login verification successful (logout link found)")
                return

            # If still on login page, try to extract error message
            login_error = SeleniumUtils.safe_find_element(
                self.driver,
                By.XPATH,
                "//*[contains(@class,'error') or contains(@class,'alert') or contains(@id,'error')][string-length(normalize-space()) > 0]",
                timeout=2
            )
            if login_error:
                error_text = SeleniumUtils.safe_get_text(login_error, "login error") or "Unbekannter Fehler"
                raise AuthenticationError(
                    f"Login fehlgeschlagen: {error_text}")

            raise AuthenticationError(
                f"Login failed - redirected to: {current_url}")
        except WebDriverException as e:
            raise AuthenticationError(f"Could not verify login status: {e}")

    def accept_terms_and_conditions(self) -> None:
        """Accept terms and conditions if the dialog appears."""
        logger.debug("Checking for terms and conditions dialog")

        # Try to find and click the accept button
        accept_button = SeleniumUtils.safe_find_element(
            self.driver,
            By.XPATH,
            '//*[@id="qc-cmp2-ui"]/div[2]/div/button[2]',
            timeout=3  # Short timeout since this may not exist
        )

        if accept_button:
            if SeleniumUtils.safe_click(accept_button, "terms and conditions accept button"):
                logger.info("Accepted terms and conditions")
            else:
                logger.warning(
                    "Found terms dialog but failed to click accept button")
        else:
            logger.debug("No terms and conditions dialog found")

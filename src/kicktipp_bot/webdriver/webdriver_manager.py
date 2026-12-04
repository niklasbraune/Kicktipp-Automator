"""WebDriver management module for browser automation."""

import logging
import sys
import threading
from contextlib import contextmanager
from typing import Iterator, Optional

from selenium import webdriver
from selenium.common.exceptions import InvalidSessionIdException, NoSuchWindowException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.remote.webdriver import WebDriver
from urllib3.exceptions import HTTPError

from ..config import Config

logger = logging.getLogger(__name__)


class BrowserBusyError(Exception):
    """The shared browser is currently being used by another operation."""


class WebDriverManager:
    """Manages WebDriver creation and configuration."""

    _driver: Optional[WebDriver] = None
    _lock = threading.RLock()
    _keepalive_stop = threading.Event()
    _keepalive_thread: Optional[threading.Thread] = None

    @classmethod
    def create_driver(cls, headless_override: bool = False) -> WebDriver:
        """Create and configure a WebDriver instance based on arguments and configuration."""
        if Config.BROWSER_URL:
            with cls._lock:
                if cls._driver is not None:
                    try:
                        cls._driver.current_url
                        return cls._driver
                    except (InvalidSessionIdException, NoSuchWindowException):
                        logger.warning("Browser session ended; restoring the saved browser profile")
                        cls._close_driver()

                options = Options()
                options.add_argument("--user-data-dir=/home/seluser/browser-profile")
                options.add_argument("--restore-last-session")
                options.add_argument("--window-size=1920,1080")
                driver = webdriver.Remote(command_executor=Config.BROWSER_URL, options=options)
                try:
                    driver.set_page_load_timeout(60)
                except (WebDriverException, HTTPError):
                    try:
                        driver.quit()
                    except (WebDriverException, HTTPError) as e:
                        logger.warning("Could not close uninitialized browser: %s", e)
                    raise
                cls._driver = driver
                cls._keepalive_stop.clear()
                if cls._keepalive_thread is None or not cls._keepalive_thread.is_alive():
                    cls._keepalive_thread = threading.Thread(
                        target=cls._keepalive,
                        daemon=True,
                        name="BrowserKeepalive",
                    )
                    cls._keepalive_thread.start()
                logger.info("Persistent interactive browser connected")
                return cls._driver

        # Check for headless mode
        if headless_override or WebDriverManager._is_headless_mode():
            logger.info('Running in headless mode')
            return webdriver.Chrome(options=WebDriverManager._get_headless_options())

        # Default mode
        return webdriver.Chrome()

    @classmethod
    @contextmanager
    def browser_session(
        cls, blocking: bool = True, headless_override: bool = False
    ) -> Iterator[WebDriver]:
        """Serialize UI and bot access, retaining only the persistent browser."""
        if not cls._lock.acquire(blocking=blocking):
            raise BrowserBusyError("Der Browser wird gerade vom Bot verwendet. Bitte erneut versuchen.")
        driver = None
        try:
            driver = cls.create_driver(headless_override=headless_override)
            yield driver
        finally:
            try:
                if driver is not None and driver is not cls._driver:
                    try:
                        driver.quit()
                        logger.info("WebDriver closed successfully")
                    except (WebDriverException, HTTPError) as e:
                        logger.warning("Could not close WebDriver: %s", e)
            finally:
                cls._lock.release()

    @classmethod
    def _keepalive(cls) -> None:
        while not cls._keepalive_stop.wait(30):
            if not cls._lock.acquire(blocking=False):
                continue
            try:
                if cls._driver is not None:
                    cls._driver.current_url
            except (WebDriverException, HTTPError) as e:
                logger.error("Browser keepalive failed: %s", e)
                cls._close_driver()
            finally:
                cls._lock.release()

    @classmethod
    def _close_driver(cls) -> None:
        driver, cls._driver = cls._driver, None
        if driver is not None:
            try:
                driver.quit()
            except (WebDriverException, HTTPError) as e:
                logger.warning("Could not close persistent browser: %s", e)

    @classmethod
    def shutdown(cls) -> None:
        """Close the browser gracefully so Chromium flushes its profile to disk."""
        cls._keepalive_stop.set()
        if cls._keepalive_thread is not None:
            cls._keepalive_thread.join(timeout=5)
        with cls._lock:
            cls._close_driver()

    @staticmethod
    def _is_headless_mode() -> bool:
        """Check if the script should run in headless mode."""
        return len(sys.argv) > 1 and '--headless' in sys.argv

    @staticmethod
    def _get_headless_options() -> Options:
        """Configure Chrome options for headless browser operation."""
        chrome_options = Options()
        chrome_options.add_argument("--headless=new")
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--disable-extensions")
        chrome_options.add_argument("--disable-application-cache")
        chrome_options.add_argument("--disable-gpu")
        chrome_options.add_argument("--disable-setuid-sandbox")
        chrome_options.add_argument("--window-size=1920,1080")
        chrome_options.add_argument("--disable-features=IsolateOrigins,site-per-process")

        return chrome_options

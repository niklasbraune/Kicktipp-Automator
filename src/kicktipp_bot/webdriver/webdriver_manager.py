"""WebDriver management module for browser automation."""

import logging
import sys

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.remote.webdriver import WebDriver

logger = logging.getLogger(__name__)


class WebDriverManager:
    """Manages WebDriver creation and configuration."""

    @staticmethod
    def create_driver(headless_override: bool = False) -> WebDriver:
        """Create and configure a WebDriver instance based on arguments and configuration."""
        # Check for headless mode
        if headless_override or WebDriverManager._is_headless_mode():
            logger.info('Running in headless mode')
            return webdriver.Chrome(options=WebDriverManager._get_headless_options())

        # Default mode
        return webdriver.Chrome()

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

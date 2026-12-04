"""Configuration module for Kicktipp Bot."""

import os
import re
from datetime import timedelta
from typing import Optional


class Config:
    """Configuration class containing all environment variables and constants."""

    CONFIG_FILE_PATH: str = os.getenv("CONFIG_FILE_PATH", "config.json")

    # Base URLs
    BASE_URL = "https://www.kicktipp.de/"
    LOGIN_URL = "https://www.kicktipp.de/info/profil/login/"
    PROFILE_URL = "https://www.kicktipp.de/info/profil/"

    # Infrastructure settings are fixed for the lifetime of the process.
    BROWSER_URL: Optional[str] = os.getenv("KICKTIPP_BROWSER_URL")
    EXECUTION_MODE: str = os.getenv("KICKTIPP_EXECUTION_MODE", "selenium")
    DESKTOP_TOKEN: Optional[str] = os.getenv("KICKTIPP_DESKTOP_TOKEN")

    # Required environment variables
    EMAIL: Optional[str] = os.getenv("KICKTIPP_EMAIL")
    PASSWORD: Optional[str] = os.getenv("KICKTIPP_PASSWORD")
    NAME_OF_COMPETITION: Optional[str] = os.getenv(
        "KICKTIPP_NAME_OF_COMPETITION")

    # Optional environment variables with defaults
    RUN_EVERY_X_MINUTES: Optional[int] = int(
        os.getenv("KICKTIPP_RUN_EVERY_X_MINUTES", "60"))
    OVERWRITE_TIPS: Optional[bool] = os.getenv("OVERWRITE_TIPS", "false").lower() == "true"
    DRY_RUN: Optional[bool] = os.getenv("DRY_RUN", "false").lower() == "true"
    SUBMIT_BLOCKER: Optional[bool] = os.getenv("SUBMIT_BLOCKER", "false").lower() == "true"

    # Tip calculation schema
    TIP_SCHEMA: Optional[str] = os.getenv("TIP_SCHEMA", "balanced").lower()
    VALID_TIP_SCHEMAS = {"balanced", "conservative", "drawish", "aggressive", "optimized", "worldcup2026"}


    # Time configuration
    HOURS_UNTIL_GAME: Optional[int] = int(
        os.getenv("KICKTIPP_HOURS_UNTIL_GAME", "2"))
    TIME_UNTIL_GAME: timedelta = timedelta(hours=HOURS_UNTIL_GAME)

    # Notification URLs removed

    # Pushover notifications
    PUSHOVER_USER_KEY: Optional[str] = os.getenv("PUSHOVER_USER_KEY")
    PUSHOVER_API_TOKEN: Optional[str] = os.getenv("PUSHOVER_API_TOKEN")
    PUSHOVER_DEVICE: Optional[str] = os.getenv("PUSHOVER_DEVICE")
    PUSHOVER_PRIORITY: Optional[str] = os.getenv("PUSHOVER_PRIORITY")
    PUSHOVER_SOUND: Optional[str] = os.getenv("PUSHOVER_SOUND")

    @classmethod
    def validate_required_config(cls) -> bool:
        """Validate that all required configuration is present."""
        required_vars = [cls.NAME_OF_COMPETITION]
        if cls.EXECUTION_MODE == "desktop":
            if not cls.DESKTOP_TOKEN or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", cls.DESKTOP_TOKEN):
                return False
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}", cls.NAME_OF_COMPETITION or ""):
                return False
        elif cls.EXECUTION_MODE != "selenium":
            raise ValueError("KICKTIPP_EXECUTION_MODE muss 'selenium' oder 'desktop' sein")
        elif not cls.BROWSER_URL:
            required_vars.extend([cls.EMAIL, cls.PASSWORD])
        return all(var is not None and str(var).strip() != "" for var in required_vars)

    @classmethod
    def get_tipp_url(cls) -> str:
        """Get the URL for the tipping page."""
        return f"https://www.kicktipp.de/{cls.NAME_OF_COMPETITION}/tippabgabe"

    @classmethod
    def get_tip_schema(cls) -> str:
        """Return a validated tip schema with fallback to 'balanced'."""
        schema = (cls.TIP_SCHEMA or "balanced").lower()
        if schema not in cls.VALID_TIP_SCHEMAS:
            return "balanced"
        return schema

    @classmethod
    def _load_config_file(cls) -> dict:
        if not os.path.exists(cls.CONFIG_FILE_PATH):
            return {}
        try:
            import json
            with open(cls.CONFIG_FILE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
            return {}
        except Exception:
            return {}

    @classmethod
    def reload_from_env(cls) -> None:
        """Reload configuration from config.json (and environment fallback)."""
        data = cls._load_config_file()

        def _get(key: str, default: Optional[str] = None) -> Optional[str]:
            if key in data and data[key] is not None:
                return str(data[key])
            return os.getenv(key, default)

        def _get_int(key: str, default: int) -> int:
            value = _get(key, str(default))
            if value is None:
                return default
            value = str(value).strip()
            if value == "":
                return default
            return int(value)

        cls.EMAIL = _get("KICKTIPP_EMAIL")
        cls.PASSWORD = _get("KICKTIPP_PASSWORD")
        cls.NAME_OF_COMPETITION = _get("KICKTIPP_NAME_OF_COMPETITION")
        cls.RUN_EVERY_X_MINUTES = _get_int("KICKTIPP_RUN_EVERY_X_MINUTES", 60)
        cls.OVERWRITE_TIPS = _get("OVERWRITE_TIPS", "false").lower() == "true"
        cls.DRY_RUN = _get("DRY_RUN", "false").lower() == "true"
        cls.SUBMIT_BLOCKER = _get("SUBMIT_BLOCKER", "false").lower() == "true"
        cls.HOURS_UNTIL_GAME = _get_int("KICKTIPP_HOURS_UNTIL_GAME", 2)
        cls.TIME_UNTIL_GAME = timedelta(hours=cls.HOURS_UNTIL_GAME)
        cls.TIP_SCHEMA = _get("TIP_SCHEMA", "balanced").lower()

        cls.PUSHOVER_USER_KEY = _get("PUSHOVER_USER_KEY")
        cls.PUSHOVER_API_TOKEN = _get("PUSHOVER_API_TOKEN")
        cls.PUSHOVER_DEVICE = _get("PUSHOVER_DEVICE")
        cls.PUSHOVER_PRIORITY = _get("PUSHOVER_PRIORITY")
        cls.PUSHOVER_SOUND = _get("PUSHOVER_SOUND")

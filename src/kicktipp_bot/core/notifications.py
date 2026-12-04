"""Notification module for sending webhooks and alerts."""

import requests
from datetime import datetime
from typing import List, Tuple, Optional
import logging

from ..config import Config


logger = logging.getLogger(__name__)


class NotificationManager:
    """Manages different types of notifications for game tips."""

    def __init__(self):
        self.pushover_enabled = all([
            Config.PUSHOVER_USER_KEY,
            Config.PUSHOVER_API_TOKEN
        ])

    def send_login_required_notification(
        self, message: str, title: str = "Kicktipp Bot: Anmeldung erforderlich"
    ) -> None:
        """Notify once when unattended tipping needs a manual login."""
        if Config.DRY_RUN or not (Config.PUSHOVER_USER_KEY and Config.PUSHOVER_API_TOKEN):
            return
        payload = {
            "token": Config.PUSHOVER_API_TOKEN,
            "user": Config.PUSHOVER_USER_KEY,
            "title": title,
            "message": message,
        }
        if Config.PUSHOVER_DEVICE:
            payload["device"] = Config.PUSHOVER_DEVICE
        try:
            response = requests.post(
                "https://api.pushover.net/1/messages.json", data=payload, timeout=10
            )
            response.raise_for_status()
            logger.info("Manual login notification sent")
        except requests.RequestException as e:
            logger.error("Could not send manual login notification: %s", e)

    def send_all_notifications(
        self,
        game_time: datetime,
        home_team: str,
        away_team: str,
        quotes: List[str],
        tip: Tuple[int, int]
    ) -> None:
        """Send all configured notifications for a single tip."""
        self.send_batch_notifications([
            (game_time, home_team, away_team, quotes, tip)
        ])

    def send_batch_notifications(
        self,
        entries: List[Tuple[datetime, str, str, List[str], Tuple[int, int]]]
    ) -> None:
        """Send a single notification containing multiple tips."""
        if not entries:
            return

        try:
            if Config.DRY_RUN:
                logger.info("Dry-Run aktiv - Benachrichtigungen werden übersprungen")
                return

            pushover_enabled = all([
                Config.PUSHOVER_USER_KEY,
                Config.PUSHOVER_API_TOKEN
            ])

            if pushover_enabled:
                self._send_pushover_batch_notification(entries)

        except Exception as e:
            logger.error(f"Error sending notifications: {e}")

    def _send_pushover_notification(
        self,
        game_time: datetime,
        home_team: str,
        away_team: str,
        quotes: List[str],
        tip: Tuple[int, int]
    ) -> None:
        """Send notification via Pushover."""
        try:
            message = (
                f"{home_team} - {away_team}\n"
                f"Tip: {tip[0]}:{tip[1]}\n"
                f"Time: {game_time.strftime('%d.%m.%y %H:%M')}\n"
                f"Quotes: {quotes}"
            )

            payload = {
                "token": Config.PUSHOVER_API_TOKEN,
                "user": Config.PUSHOVER_USER_KEY,
                "message": message,
                "title": "Kicktipp Bot",
            }

            if Config.PUSHOVER_DEVICE:
                payload["device"] = Config.PUSHOVER_DEVICE
            if Config.PUSHOVER_PRIORITY:
                payload["priority"] = Config.PUSHOVER_PRIORITY
            if Config.PUSHOVER_SOUND:
                payload["sound"] = Config.PUSHOVER_SOUND

            response = requests.post(
                "https://api.pushover.net/1/messages.json",
                data=payload,
                timeout=10
            )
            response.raise_for_status()
            logger.info("Pushover notification sent successfully")

        except requests.RequestException as e:
            logger.error(f"Failed to send Pushover notification: {e}")
        except Exception as e:
            logger.error(f"Unexpected error sending Pushover notification: {e}")

    def _send_pushover_batch_notification(
        self,
        entries: List[Tuple[datetime, str, str, List[str], Tuple[int, int]]]
    ) -> None:
        """Send a single Pushover notification with multiple tips."""
        try:
            lines = []
            for game_time, home_team, away_team, quotes, tip in entries:
                lines.append(
                    f"{home_team} - {away_team} | {tip[0]}:{tip[1]} | "
                    f"{game_time.strftime('%d.%m.%y %H:%M')} | {quotes}"
                )

            message = "\n".join(lines)

            payload = {
                "token": Config.PUSHOVER_API_TOKEN,
                "user": Config.PUSHOVER_USER_KEY,
                "message": message,
                "title": f"Kicktipp Bot ({len(entries)} Tipps)",
            }

            if Config.PUSHOVER_DEVICE:
                payload["device"] = Config.PUSHOVER_DEVICE
            if Config.PUSHOVER_PRIORITY:
                payload["priority"] = Config.PUSHOVER_PRIORITY
            if Config.PUSHOVER_SOUND:
                payload["sound"] = Config.PUSHOVER_SOUND

            response = requests.post(
                "https://api.pushover.net/1/messages.json",
                data=payload,
                timeout=10
            )
            response.raise_for_status()
            logger.info("Pushover batch notification sent successfully")

        except requests.RequestException as e:
            logger.error(f"Failed to send Pushover batch notification: {e}")
        except Exception as e:
            logger.error(f"Unexpected error sending Pushover batch notification: {e}")

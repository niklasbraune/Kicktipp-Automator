"""Authenticated, leased jobs for the user's desktop browser extension."""

import hashlib
import json
import logging
import math
import re
import secrets
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from flask import Blueprint, jsonify, request
from werkzeug.exceptions import HTTPException

from .config import Config
from .core.notifications import NotificationManager
from .health import health_status
from .models.game import Game

logger = logging.getLogger(__name__)
desktop_api = Blueprint("desktop", __name__, url_prefix="/api/desktop")


def _now() -> datetime:
    return datetime.now(timezone.utc)


class DesktopError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


class DesktopAttentionRequired(DesktopError):
    pass


class DesktopCancelled(DesktopError):
    pass


@dataclass(frozen=True)
class Policy:
    competition: str
    schema: str
    overwrite: bool
    dry_run: bool
    submit_blocker: bool
    threshold_seconds: float

    @classmethod
    def current(cls) -> "Policy":
        competition = Config.NAME_OF_COMPETITION or ""
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}", competition):
            raise DesktopError("Ungültiger Kicktipp-Gruppenname", 400)
        return cls(
            competition, Config.get_tip_schema(), bool(Config.OVERWRITE_TIPS),
            bool(Config.DRY_RUN), bool(Config.SUBMIT_BLOCKER),
            Config.TIME_UNTIL_GAME.total_seconds(),
        )


@dataclass
class PlannedTip:
    home_field: str
    away_field: str
    home_value: str
    away_value: str
    game: Game
    tip: tuple[int, int]

    def public(self) -> dict:
        return {
            "id": self.home_field,
            "home_field": self.home_field,
            "away_field": self.away_field,
            "home_value": self.home_value,
            "away_value": self.away_value,
            "home_team": self.game.home_team,
            "away_team": self.game.away_team,
            "game_time": self.game.game_time.isoformat(),
            "tip": list(self.tip),
        }


@dataclass
class DesktopJob:
    id: str
    url: str
    policy: Policy
    expires_at: datetime
    state: str = "queued"
    client: Optional[str] = None
    lease: Optional[str] = None
    tips: list[PlannedTip] = field(default_factory=list)
    scan_digest: Optional[str] = None
    result: Optional[str] = None
    error: Optional[str] = None

    def public(self) -> dict:
        return {
            "id": self.id, "url": self.url, "lease": self.lease,
            "state": self.state, "expires_at": self.expires_at.isoformat(),
        }

    def plan(self) -> dict:
        return {
            **self.public(), "tips": [tip.public() for tip in self.tips],
            "dry_run": self.policy.dry_run, "submit_blocker": self.policy.submit_blocker,
        }


def _text(data: dict, key: str, limit: int = 300) -> str:
    value = data.get(key)
    if not isinstance(value, str) or len(value) > limit:
        raise DesktopError(f"Ungültiges Feld: {key}", 400)
    return value


def _game_time(value: str) -> datetime:
    match = re.fullmatch(r"(\d{1,2}\.\d{1,2}\.\d{2}(?:\d{2})?) (\d{1,2}:\d{2})", value)
    if not match:
        raise DesktopError("Spielzeit konnte nicht eindeutig gelesen werden", 400)
    year_format = "%Y" if len(match[1].split(".")[-1]) == 4 else "%y"
    try:
        return datetime.strptime(value, f"%d.%m.{year_format} %H:%M").replace(
            tzinfo=ZoneInfo("Europe/Berlin")
        )
    except ValueError as e:
        raise DesktopError("Ungültige Spielzeit", 400) from e


class DesktopBridge:
    def __init__(self):
        self.condition = threading.Condition()
        self.jobs: dict[str, DesktopJob] = {}
        self.current_id: Optional[str] = None

    def enqueue(self) -> DesktopJob:
        with self.condition:
            policy = Policy.current()
            job = DesktopJob(
                secrets.token_urlsafe(18), Config.get_tipp_url(), policy,
                _now() + timedelta(minutes=10),
            )
            # Retain recent receipts so a lost HTTP response cannot cause another save.
            while len(self.jobs) >= 16:
                del self.jobs[next(iter(self.jobs))]
            self.jobs[job.id] = job
            self.current_id = job.id
            health_status.status = "desktop_waiting"
            health_status.desktop_job = "queued"
            return job

    def _guard(self, job: DesktopJob) -> None:
        if job.state in {"cancelled", "failed", "attention", "completed"}:
            raise DesktopError(job.error or "Auftrag ist nicht mehr aktiv")
        Config.reload_from_env()
        if health_status.paused or job.policy != Policy.current():
            raise DesktopError("Auftrag wegen Pause oder Konfigurationsänderung ungültig")
        if _now() >= job.expires_at:
            raise DesktopError("Auftrag ist abgelaufen")

    def _owned(self, data: dict) -> DesktopJob:
        job = self.jobs.get(_text(data, "id"))
        lease = _text(data, "lease")
        if job is None or job.lease is None or not secrets.compare_digest(job.lease, lease):
            raise DesktopError("Unbekannter Auftrag oder ungültige Auftragsberechtigung")
        return job

    def poll(self, client: str) -> Optional[dict]:
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,80}", client):
            raise DesktopError("Ungültige Desktop-Kennung", 400)
        with self.condition:
            health_status.desktop_last_seen = datetime.now()
            if health_status.paused or health_status.desktop_attention:
                return None
            job = self.jobs.get(self.current_id or "")
            if job is None or job.state in {"completed", "failed", "attention", "cancelled"}:
                return None
            self._guard(job)
            if job.client is not None and job.client != client:
                return None
            if job.client is None:
                job.client = client
                job.lease = secrets.token_urlsafe(24)
                job.state = "reading"
                health_status.desktop_job = job.state
            return job.public()

    def calculate(self, data: dict) -> dict:
        games = data.get("games")
        if not isinstance(games, list) or len(games) > 500:
            raise DesktopError("Erwartet werden höchstens 500 Spiele", 400)
        digest = hashlib.sha256(json.dumps(games, sort_keys=True).encode()).hexdigest()
        with self.condition:
            job = self._owned(data)
            self._guard(job)
            if job.scan_digest is not None:
                if digest != job.scan_digest:
                    raise DesktopError("Die gelesenen Spiele wurden nach der Berechnung verändert")
                return job.plan()
            tips = []
            fields = set()
            now = _now()
            for raw in games:
                if not isinstance(raw, dict):
                    raise DesktopError("Ungültige Spielinformationen", 400)
                home_field, away_field = _text(raw, "home_field"), _text(raw, "away_field")
                if (
                    "heimTipp" not in home_field or "gastTipp" not in away_field
                    or home_field in fields or away_field in fields
                ):
                    raise DesktopError("Ungültige oder doppelte Tippfelder", 400)
                fields.update((home_field, away_field))
                time = _game_time(_text(raw, "time_text", 40))
                home_value, away_value = _text(raw, "home_value", 5), _text(raw, "away_value", 5)
                if time <= now or (time - now).total_seconds() > job.policy.threshold_seconds:
                    continue
                if home_value and away_value and not job.policy.overwrite:
                    continue
                quotes = raw.get("quotes")
                if not isinstance(quotes, list) or len(quotes) != 3:
                    raise DesktopError("Quoten fehlen für ein tippbares Spiel", 400)
                normalized = []
                for quote in quotes:
                    if not isinstance(quote, (str, int, float)) or isinstance(quote, bool):
                        raise DesktopError("Ungültige Quote", 400)
                    try:
                        value = float(str(quote).replace(",", "."))
                    except ValueError as e:
                        raise DesktopError("Ungültige Quote", 400) from e
                    if not math.isfinite(value) or value < 1:
                        raise DesktopError("Quoten müssen endlich und mindestens 1 sein", 400)
                    normalized.append(str(value))
                home_team, away_team = _text(raw, "home_team").strip(), _text(raw, "away_team").strip()
                if not home_team or not away_team:
                    raise DesktopError("Teamnamen fehlen", 400)
                game = Game(home_team, away_team, normalized, time)
                tip = game.calculate_tip(schema=job.policy.schema)
                if not all(isinstance(goal, int) and 0 <= goal <= 99 for goal in tip):
                    raise DesktopError("Berechneter Tipp liegt außerhalb der Eingabegrenzen", 400)
                tips.append(PlannedTip(home_field, away_field, home_value, away_value, game, tip))
            job.tips = tips
            job.scan_digest = digest
            job.state = "planned"
            job.expires_at = min(
                [job.expires_at, now + timedelta(minutes=2)] + [tip.game.game_time for tip in tips]
            )
            health_status.desktop_job = job.state
            return job.plan()

    def authorize(self, data: dict) -> dict:
        with self.condition:
            job = self._owned(data)
            self._guard(job)
            if job.state not in {"planned", "authorized"}:
                raise DesktopError("Noch kein berechneter Tippplan vorhanden")
            job.state = "authorized"
            health_status.desktop_job = job.state
            return {
                **job.plan(),
                "remaining_ms": max(0, int((job.expires_at - _now()).total_seconds() * 1000)),
            }

    def complete(self, data: dict) -> None:
        with self.condition:
            job = self._owned(data)
            mode = _text(data, "result")
            expected = (
                "no_tips" if not job.tips else "dry_run" if job.policy.dry_run
                else "blocked" if job.policy.submit_blocker else "saved"
            )
            verified = data.get("verified")
            if mode != expected or verified != [tip.home_field for tip in job.tips]:
                raise DesktopError("Speicherbestätigung passt nicht zum Tippplan")
            if job.state == "completed":
                return
            if job.state != "authorized":
                raise DesktopError("Auftrag wurde nicht zum Eintragen freigegeben")
            job.state, job.result = "completed", mode
            health_status.desktop_job = mode
            health_status.desktop_attention = False
            health_status.record_tips([
                (
                    tip.game.game_time, tip.game.home_team, tip.game.away_team,
                    tip.game.quotes, tip.tip, job.policy.schema,
                ) for tip in job.tips
            ])
            health_status.last_tips_draft = mode in {"dry_run", "blocked"}
            health_status.record_successful_run()
            self.condition.notify_all()
        if mode == "saved":
            NotificationManager().send_batch_notifications([
                (
                    tip.game.game_time, tip.game.home_team, tip.game.away_team,
                    [str(quote) for quote in tip.game.quotes], tip.tip,
                ) for tip in job.tips
            ])

    def fail(self, data: dict) -> None:
        with self.condition:
            job = self._owned(data)
            if job.state in {"completed", "attention"}:
                return
            job.state = "attention"
            job.error = _text(data, "error", 1000)
            current = self.jobs.get(self.current_id or "")
            if current and current is not job and current.state in {"queued", "reading", "planned", "authorized"}:
                current.state, current.error = "attention", job.error
            first_request = not health_status.desktop_attention
            health_status.desktop_attention = True
            health_status.status = "desktop_attention"
            health_status.desktop_job = job.state
            health_status.last_error = job.error
            health_status.set_next_run(None)
            self.condition.notify_all()
            logger.warning("Desktop browser needs attention: %s", job.error)
        if first_request:
            NotificationManager().send_login_required_notification(
                job.error, title="Kicktipp Bot: Desktop-Browser benötigt Aufmerksamkeit"
            )

    def retry(self) -> None:
        with self.condition:
            job = self.jobs.get(self.current_id or "")
            if job and job.state not in {"completed", "attention", "failed", "cancelled"}:
                job.state, job.error = "cancelled", "Auftrag vom Benutzer verworfen"
            health_status.desktop_attention = False
            health_status.last_error = None
            health_status.mark_resumed()
            health_status.request_run()
            self.condition.notify_all()

    def wait(self, job: DesktopJob) -> None:
        with self.condition:
            while True:
                health_status.heartbeat()
                if job.state == "completed":
                    return
                if job.state == "attention":
                    raise DesktopAttentionRequired(job.error or "Desktop-Browser benötigt Aufmerksamkeit")
                if job.state == "cancelled":
                    raise DesktopCancelled(job.error or "Desktop-Auftrag abgebrochen")
                Config.reload_from_env()
                if health_status.paused or job.policy != Policy.current():
                    job.state = "cancelled"
                    raise DesktopCancelled("Desktop-Auftrag wegen Pause/Konfigurationsänderung abgebrochen")
                if _now() >= job.expires_at:
                    job.state, job.error = "failed", "Desktop-Auftrag abgelaufen; Browser offline oder nicht bereit"
                    health_status.record_failed_run(job.error)
                    raise DesktopError(job.error)
                self.condition.wait(timeout=1)


desktop_bridge = DesktopBridge()


@desktop_api.before_request
def authenticate_desktop():
    if Config.EXECUTION_MODE != "desktop":
        return jsonify({"error": "Desktop-Modus ist nicht aktiviert"}), 409
    token = Config.DESKTOP_TOKEN or ""
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
        return jsonify({"error": "Desktop-Token muss 32–128 URL-sichere Zeichen haben"}), 503
    supplied = request.headers.get("Authorization", "")
    if len(supplied) > 256 or not secrets.compare_digest(
        supplied.encode(), f"Bearer {token}".encode()
    ):
        return jsonify({"error": "Ungültige Desktop-Berechtigung"}), 401


@desktop_api.errorhandler(DesktopError)
def desktop_error(error):
    logger.warning("Desktop request rejected: %s", error)
    return jsonify({"error": str(error)}), error.status


@desktop_api.after_request
def prevent_job_caching(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@desktop_api.errorhandler(HTTPException)
def desktop_http_error(error):
    return jsonify({"error": error.description}), error.code


def _body() -> dict:
    data = request.get_json()
    if not isinstance(data, dict):
        raise DesktopError("JSON-Objekt erwartet", 400)
    return data


@desktop_api.get("/job")
def poll_job():
    job = desktop_bridge.poll(request.headers.get("X-Desktop-Client", ""))
    return jsonify({"job": job, "paused": health_status.paused})


@desktop_api.post("/plan")
def calculate_plan():
    return jsonify(desktop_bridge.calculate(_body()))


@desktop_api.post("/authorize")
def authorize_plan():
    return jsonify(desktop_bridge.authorize(_body()))


@desktop_api.post("/complete")
def complete_job():
    desktop_bridge.complete(_body())
    return jsonify({"message": "Auftrag bestätigt"})


@desktop_api.post("/fail")
def fail_job():
    desktop_bridge.fail(_body())
    return jsonify({"message": "Bot wartet auf Benutzerinteraktion"})


@desktop_api.post("/retry")
def retry_job():
    desktop_bridge.retry()
    return jsonify({"message": "Desktop-Prüfung angefordert"})

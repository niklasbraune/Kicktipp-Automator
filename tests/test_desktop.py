import io
import json
import zipfile
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from kicktipp_bot import desktop, web_config_ui
from kicktipp_bot.config import Config
from kicktipp_bot.health import HealthStatus

REAL_CONFIG_RELOAD = Config.reload_from_env


@pytest.fixture
def bridge(monkeypatch):
    monkeypatch.setattr(Config, "EXECUTION_MODE", "desktop")
    monkeypatch.setattr(Config, "reload_from_env", lambda: None)
    monkeypatch.setattr(Config, "EMAIL", None)
    monkeypatch.setattr(Config, "PASSWORD", None)
    monkeypatch.setattr(Config, "HOURS_UNTIL_GAME", 2)
    monkeypatch.setattr(Config, "RUN_EVERY_X_MINUTES", 60)
    monkeypatch.setattr(Config, "DESKTOP_TOKEN", "test-desktop-token-with-more-than-32-characters")
    monkeypatch.setattr(Config, "NAME_OF_COMPETITION", "league")
    monkeypatch.setattr(Config, "TIP_SCHEMA", "balanced")
    monkeypatch.setattr(Config, "OVERWRITE_TIPS", False)
    monkeypatch.setattr(Config, "DRY_RUN", False)
    monkeypatch.setattr(Config, "SUBMIT_BLOCKER", False)
    monkeypatch.setattr(Config, "TIME_UNTIL_GAME", timedelta(hours=2))
    now = datetime(2026, 12, 4, 16, tzinfo=timezone.utc)
    monkeypatch.setattr(desktop, "_now", lambda: now)
    monkeypatch.setattr("random.randint", lambda *args: 0)
    health = HealthStatus()
    state = desktop.DesktopBridge()
    monkeypatch.setattr(desktop, "health_status", health)
    monkeypatch.setattr(web_config_ui, "health_status", health)
    monkeypatch.setattr(desktop, "desktop_bridge", state)
    return state, health, now


def game(now, index=1, minutes=30, existing=False):
    return {
        "home_field": f"heimTipp[{index}]", "away_field": f"gastTipp[{index}]",
        "home_value": "0" if existing else "", "away_value": "0" if existing else "",
        "home_team": "Home", "away_team": "Away",
        "time_text": (now + timedelta(minutes=minutes)).astimezone(
            desktop.ZoneInfo("Europe/Berlin")
        ).strftime("%d.%m.%y %H:%M"),
        "quotes": ["1,5", "3.2", "5"],
    }


def leased(state):
    job = state.enqueue()
    public = state.poll("desktop-client-identifier")
    return job, {"id": job.id, "lease": public["lease"]}


def test_desktop_api_requires_token_and_client(bridge):
    client = web_config_ui.app.test_client()
    assert client.get("/api/desktop/job").status_code == 401
    headers = {"Authorization": "Bearer " + Config.DESKTOP_TOKEN}
    assert client.get("/api/desktop/job", headers=headers).status_code == 400
    headers["X-Desktop-Client"] = "desktop-client-identifier"
    response = client.get("/api/desktop/job", headers=headers)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert client.post("/api/desktop/plan", headers=headers, data="bad",
                       content_type="application/json").status_code == 400


def test_job_is_leased_to_one_client_and_not_overwritten_by_polling(bridge):
    state, health, now = bridge
    job, identity = leased(state)
    assert state.poll("another-client-identifier") is None
    assert state.poll("desktop-client-identifier")["lease"] == identity["lease"]
    assert health.desktop_last_seen is not None
    health.mark_paused()
    assert state.poll("desktop-client-identifier") is None
    with pytest.raises(desktop.DesktopError):
        state.calculate({**identity, "games": [game(now)]})


def test_plan_respects_time_window_and_existing_zero_tips(bridge):
    state, health, now = bridge
    job, identity = leased(state)
    plan = state.calculate({**identity, "games": [
        game(now, 1, minutes=0), game(now, 2, minutes=121),
        game(now, 3, existing=True), game(now, 4, minutes=120),
    ]})
    assert [tip["id"] for tip in plan["tips"]] == ["heimTipp[4]"]
    assert plan["tips"][0]["tip"] == [3, 0]
    with pytest.raises(desktop.DesktopError):
        state.authorize({**identity, "lease": "wrong"})


@pytest.mark.parametrize("quotes", [["NaN", "3", "4"], ["inf", "3", "4"], [True, "3", "4"], [0.5, 3, 4]])
def test_plan_rejects_unsafe_quotes_without_authorizing(bridge, quotes):
    state, health, now = bridge
    job, identity = leased(state)
    raw = game(now)
    raw["quotes"] = quotes
    with pytest.raises(desktop.DesktopError):
        state.calculate({**identity, "games": [raw]})
    assert job.state == "reading"


def test_plan_is_idempotent_and_invalidated_by_policy_changes(bridge, monkeypatch):
    state, health, now = bridge
    job, identity = leased(state)
    payload = {**identity, "games": [game(now)]}
    first = state.calculate(payload)
    monkeypatch.setattr("random.randint", lambda *args: 1)
    assert state.calculate(payload) == first
    monkeypatch.setattr(Config, "OVERWRITE_TIPS", True)
    with pytest.raises(desktop.DesktopError):
        state.authorize(identity)

def test_settings_saved_in_ui_invalidate_an_already_calculated_plan(bridge, monkeypatch, tmp_path):
    state, health, now = bridge
    path = tmp_path / "config.json"
    path.write_text(json.dumps({
        "KICKTIPP_NAME_OF_COMPETITION": "league", "TIP_SCHEMA": "balanced",
        "KICKTIPP_EMAIL": "", "KICKTIPP_PASSWORD": "",
        "KICKTIPP_HOURS_UNTIL_GAME": "2", "DRY_RUN": "false",
        "OVERWRITE_TIPS": "false", "SUBMIT_BLOCKER": "false",
    }), encoding="utf-8")
    monkeypatch.setattr(Config, "CONFIG_FILE_PATH", str(path))
    monkeypatch.setattr(Config, "reload_from_env", REAL_CONFIG_RELOAD)
    monkeypatch.setattr(web_config_ui, "CONFIG_FILE_PATH", str(path))
    job, identity = leased(state)
    state.calculate({**identity, "games": [game(now)]})
    response = web_config_ui.app.test_client().post("/save", data={"DRY_RUN": "true"})
    assert response.status_code == 302
    with pytest.raises(desktop.DesktopError, match="Konfigurationsänderung"):
        state.authorize(identity)


def test_expired_job_cannot_authorize_or_skip_wait_failure(bridge, monkeypatch):
    state, health, now = bridge
    job, identity = leased(state)
    state.calculate({**identity, "games": [game(now)]})
    monkeypatch.setattr(desktop, "_now", lambda: job.expires_at)
    with pytest.raises(desktop.DesktopError):
        state.authorize(identity)
    with pytest.raises(desktop.DesktopError):
        state.wait(job)
    assert health.failed_runs == 1


def test_only_verified_receipt_records_success_and_notifies_once(bridge, monkeypatch):
    state, health, now = bridge
    job, identity = leased(state)
    state.calculate({**identity, "games": [game(now)]})
    notify = Mock()
    monkeypatch.setattr(desktop.NotificationManager, "send_batch_notifications", notify)
    receipt = {**identity, "result": "saved", "verified": ["heimTipp[1]"]}
    with pytest.raises(desktop.DesktopError):
        state.complete(receipt)
    state.authorize(identity)
    with pytest.raises(desktop.DesktopError):
        state.complete({**receipt, "verified": []})
    assert health.successful_runs == 0
    state.complete(receipt)
    state.complete(receipt)
    state.wait(job)
    assert health.successful_runs == 1
    notify.assert_called_once()
    assert health.last_tips[0]["tip"] == "3:0"
    assert health.last_tips_draft is False


@pytest.mark.parametrize("dry,blocked,result", [(True, False, "dry_run"), (False, True, "blocked")])
def test_non_submitting_modes_do_not_send_tip_notifications(bridge, monkeypatch, dry, blocked, result):
    state, health, now = bridge
    monkeypatch.setattr(Config, "DRY_RUN", dry)
    monkeypatch.setattr(Config, "SUBMIT_BLOCKER", blocked)
    job, identity = leased(state)
    state.calculate({**identity, "games": [game(now)]})
    state.authorize(identity)
    notify = Mock()
    monkeypatch.setattr(desktop.NotificationManager, "send_batch_notifications", notify)
    state.complete({**identity, "result": result, "verified": ["heimTipp[1]"]})
    notify.assert_not_called()
    assert health.desktop_job == result
    state.enqueue()
    assert health.get_status()["last_tips_draft"] is True


def test_attention_pauses_and_notifies_once_until_explicit_retry(bridge, monkeypatch):
    state, health, now = bridge
    job, identity = leased(state)
    notify = Mock()
    monkeypatch.setattr(desktop.NotificationManager, "send_login_required_notification", notify)
    for _ in range(2):
        state.fail({**identity, "error": "Manual login required"})
    notify.assert_called_once()
    assert health.desktop_attention is True
    with pytest.raises(desktop.DesktopAttentionRequired):
        state.wait(job)
    assert health.failed_runs == 0
    state.retry()
    assert health.desktop_attention is False
    assert health.run_requested is True


def test_late_cancelled_client_failure_also_pauses_a_newer_pending_job(bridge, monkeypatch):
    state, health, now = bridge
    old, identity = leased(state)
    old.state = "cancelled"
    current = state.enqueue()
    notify = Mock()
    monkeypatch.setattr(desktop.NotificationManager, "send_login_required_notification", notify)
    state.fail({**identity, "error": "Old tab has unsaved inputs"})
    assert health.desktop_attention is True
    assert current.state == "attention"
    with pytest.raises(desktop.DesktopAttentionRequired):
        state.wait(current)
    notify.assert_called_once()


def test_download_contains_extension_but_no_runtime_config(bridge):
    response = web_config_ui.app.test_client().get("/desktop-extension.zip")
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
        assert "browser-extension/manifest.json" in archive.namelist()
        assert "browser-extension/background.js" in archive.namelist()
        assert all(name.startswith("browser-extension/") for name in archive.namelist())
        assert all(Config.DESKTOP_TOKEN.encode() not in archive.read(name) for name in archive.namelist())

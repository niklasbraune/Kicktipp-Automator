import json
import os
import subprocess
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest
from flask import Flask, make_response, redirect, request
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from werkzeug.serving import make_server

from kicktipp_bot import desktop
from kicktipp_bot.config import Config
from kicktipp_bot.health import HealthStatus

pytestmark = pytest.mark.e2e


@pytest.fixture
def desktop_browser(monkeypatch, tmp_path):
    browser_url = os.getenv("KICKTIPP_TEST_BROWSER_URL")
    container = os.getenv("KICKTIPP_TEST_BROWSER_CONTAINER")
    if not browser_url or not container:
        pytest.skip("A test Chromium container is required to load the real extension")
    app = Flask("desktop-extension-fixture")
    app.register_blueprint(desktop.desktop_api)
    bridge, health, notifier = desktop.DesktopBridge(), HealthStatus(), Mock()
    monkeypatch.setattr(desktop, "desktop_bridge", bridge)
    monkeypatch.setattr(desktop, "health_status", health)
    monkeypatch.setattr(desktop, "NotificationManager", lambda: notifier)
    monkeypatch.setattr(Config, "EXECUTION_MODE", "desktop")
    monkeypatch.setattr(Config, "reload_from_env", lambda: None)
    monkeypatch.setattr(Config, "DESKTOP_TOKEN", uuid.uuid4().hex + uuid.uuid4().hex)
    monkeypatch.setattr(Config, "NAME_OF_COMPETITION", "league")
    monkeypatch.setattr(Config, "TIP_SCHEMA", "balanced")
    monkeypatch.setattr(Config, "TIME_UNTIL_GAME", timedelta(hours=2))
    monkeypatch.setattr(Config, "OVERWRITE_TIPS", False)
    monkeypatch.setattr(Config, "DRY_RUN", False)
    monkeypatch.setattr(Config, "SUBMIT_BLOCKER", False)
    state = {"posts": 0, "values": {}, "cookies": [], "reject": False}
    cookie = uuid.uuid4().hex
    game_times = [
        datetime.now(ZoneInfo("Europe/Berlin")) + timedelta(minutes=minutes)
        for minutes in [30, 30, -5, 180, 40, 45]
    ]
    state["values"].update({"1.heimTipp": "0", "1.gastTipp": "0"})

    def login():
        if request.method == "POST":
            response = make_response(redirect("/desktop-fixture-profile"))
            response.set_cookie("fixture_session", cookie, httponly=True)
            return response
        return '<form method="post"><button id="sign-in">Sign in</button></form>'

    def profile():
        return '<a href="/logout">Abmelden</a><p>Normal profile tab</p>'

    def tipping():
        if request.cookies.get("fixture_session") != cookie:
            return redirect("/desktop-fixture-login")
        if request.method == "POST":
            state["posts"] += 1
            if not state["reject"]:
                state["values"].update(request.form)
            return redirect("/league/tippabgabe")
        rows = []
        delayed = ""
        for index, game_time in enumerate(game_times):
            tag = "span" if index == 4 else "a"
            quotes = "".join(
                f'<{tag} class="quote"><span class="quote-label">{label}</span>'
                f'<span class="quote-text">{value}</span></{tag}>'
                for label, value in [("1", "1,50"), ("X", "3.20"), ("2", "5.00")]
            )
            if index == 5:
                quotes = '<a class="quote-link">Quote: 1.50 / 3.20 / 5.00</a>'
            if index == 0:
                delayed = (
                    '<script>setTimeout(() => document.getElementById("quotes-0").innerHTML = '
                    + json.dumps(quotes) + ", 1000);</script>"
                )
                quotes = ""
            inputs = "".join(
                f'<input name="{index}.{side}Tipp" value="{state["values"].get(f"{index}.{side}Tipp", "")}">'
                for side in ["heim", "gast"]
            )
            rows.append(
                f'<tr class="rowheader"><td colspan="5">{game_time:%d.%m.%Y}</td></tr>'
                f'<tr class="datarow"><td>{game_time:%H:%M}</td><td>Home {index}</td>'
                f'<td>Away {index}</td><td>{inputs}</td><td id="quotes-{index}">{quotes}</td></tr>'
            )
        return (
            '<a href="/logout">Abmelden</a><form id="search"><input name="search"></form>'
            '<form method="post"><table id="tippabgabeSpiele"><tbody>' + "".join(rows)
            + '</tbody></table><button name="submitbutton">Save</button></form>' + delayed
        )

    routes = {
        "/desktop-fixture-login": (login, ["GET", "POST"]),
        "/desktop-fixture-profile": (profile, ["GET"]),
        "/league/tippabgabe": (tipping, ["GET", "POST"]),
    }
    for route, (handler, methods) in routes.items():
        app.add_url_rule(route, view_func=handler, methods=methods)

    @app.before_request
    def observe_api_cookies():
        if request.path.startswith("/api/desktop/"):
            state["cookies"].append(request.cookies.get("fixture_session"))
    server = make_server("0.0.0.0", 0, app, threaded=True)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    base = f"http://host.docker.internal:{server.server_port}"
    monkeypatch.setattr(Config, "get_tipp_url", classmethod(lambda cls: base + "/league/tippabgabe"))
    source = Path(__file__).resolve().parents[1] / "browser-extension"
    extension = tmp_path / "extension"
    extension.mkdir()
    for name in ["manifest.json", "common.js", "content.js", "background.js", "popup.html", "popup.js"]:
        text = (source / name).read_text(encoding="utf-8")
        if name == "common.js":
            text = text.replace("https://www.kicktipp.de", base)
        if name == "manifest.json":
            manifest = json.loads(text)
            manifest["host_permissions"] = ["http://host.docker.internal/*"]
            manifest["content_scripts"][0]["matches"] = ["http://host.docker.internal/*"]
            text = json.dumps(manifest)
        (extension / name).write_text(text, encoding="utf-8")
    identifier = uuid.uuid4().hex
    target = "/tmp/kicktipp-desktop-test-" + identifier
    subprocess.run(["docker", "cp", str(extension), container + ":" + target], check=True, timeout=30)
    options = webdriver.ChromeOptions()
    options.add_argument("--load-extension=" + target)
    options.add_argument("--disable-extensions-except=" + target)
    options.add_argument("--user-data-dir=/tmp/kicktipp-desktop-profile-" + identifier)
    options.add_argument("--unsafely-treat-insecure-origin-as-secure=" + base)
    options.add_argument("--no-sandbox")
    options.add_argument("--window-size=1280,900")
    driver = None
    try:
        driver = webdriver.Remote(command_executor=browser_url, options=options)
        driver.set_script_timeout(60)
        driver.get(base + "/desktop-fixture-login")
        driver.find_element(By.ID, "sign-in").click()
        WebDriverWait(driver, 10).until(lambda _: driver.current_url.endswith("/desktop-fixture-profile"))
        normal_tab = driver.current_window_handle
        assert driver.get_cookie("fixture_session")["value"] == cookie
        assert driver.execute_script("return isSecureContext && typeof crypto.randomUUID === 'function';")

        def extension_url(_):
            targets = driver.execute_cdp_cmd("Target.getTargets", {})["targetInfos"]
            return next((t["url"] for t in targets if t["url"].startswith("chrome-extension://")), None)

        worker_url = WebDriverWait(driver, 20).until(extension_url)
        driver.switch_to.new_window("tab")
        driver.get(worker_url.rsplit("/", 1)[0] + "/popup.html")
        driver.execute_async_script("chrome.storage.local.get(null, arguments[0]);")
        driver.find_element(By.ID, "server").send_keys(base)
        driver.find_element(By.ID, "token").send_keys(Config.DESKTOP_TOKEN)
        yield driver, bridge, health, state, notifier, normal_tab
    finally:
        if driver:
            driver.quit()
        server.shutdown()
        server.server_close()
        worker.join(5)


@pytest.mark.parametrize("mode", ["saved", "dry_run", "blocked", "rejected"])
def test_real_extension_reuses_login_and_verifies_submission(desktop_browser, monkeypatch, mode):
    driver, bridge, health, state, notifier, normal_tab = desktop_browser
    monkeypatch.setattr(Config, "DRY_RUN", mode == "dry_run")
    monkeypatch.setattr(Config, "SUBMIT_BLOCKER", mode == "blocked")
    state["reject"] = mode == "rejected"
    job = bridge.enqueue()
    driver.find_element(By.ID, "save").click()

    deadline = time.monotonic() + 55
    while job.state not in {"completed", "attention"} and time.monotonic() < deadline:
        time.sleep(0.2)
    assert job.state == ("attention" if mode == "rejected" else "completed"), driver.find_element(By.ID, "status").text
    WebDriverWait(driver, 10).until(lambda _: driver.find_element(By.ID, "save").is_enabled())
    assert [tip.home_field for tip in job.tips] == ["0.heimTipp", "4.heimTipp", "5.heimTipp"]
    assert state["posts"] == (1 if mode in {"saved", "rejected"} else 0)
    assert state["values"]["1.heimTipp"] == state["values"]["1.gastTipp"] == "0"
    assert not state["values"].get("2.heimTipp") and not state["values"].get("3.heimTipp")
    assert state["cookies"] and all(value is None for value in state["cookies"])
    assert notifier.send_batch_notifications.call_count == (1 if mode == "saved" else 0)
    if mode == "rejected":
        assert health.desktop_attention
        assert health.successful_runs == 0
    else:
        assert job.result == mode
        assert health.successful_runs == 1
    if mode in {"dry_run", "blocked"}:
        second = bridge.enqueue()
        driver.execute_async_script(
            "const done = arguments[0]; chrome.runtime.sendMessage({type:'POLL'}, done);"
        )
        assert second.state == "attention"
        assert "ungespeicherte" in second.error
        assert state["posts"] == 0
    driver.switch_to.window(normal_tab)
    assert driver.current_url.endswith("/desktop-fixture-profile")
    assert driver.get_cookie("fixture_session") is not None

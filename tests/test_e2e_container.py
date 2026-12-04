import time
import os
import threading
import subprocess
import uuid
import json
from unittest.mock import Mock

import pytest
import requests
import websocket
from flask import Flask, redirect, request, make_response
from selenium.webdriver.common.by import By
from werkzeug.serving import make_server

from kicktipp_bot import main, web_config_ui
from kicktipp_bot.config import Config
from kicktipp_bot.core.authentication import Authenticator, LoginRequiredError
from kicktipp_bot.health import HealthStatus
from kicktipp_bot.webdriver.webdriver_manager import WebDriverManager


@pytest.mark.e2e
def test_container_endpoints_are_live():
    app_url = os.getenv("KICKTIPP_TEST_APP_URL", "http://localhost:8000")
    health_url = os.getenv("KICKTIPP_TEST_HEALTH_URL", "http://localhost:8080")
    deadline = time.time() + 30

    last_error = None
    while time.time() < deadline:
        try:
            health = requests.get(f"{health_url}/health", timeout=2)
            status = requests.get(f"{health_url}/status", timeout=2)
            ui = requests.get(app_url, timeout=2)

            if health.status_code in (200, 503) and status.status_code == 200 and ui.status_code == 200:
                return
        except Exception as exc:
            last_error = exc

        time.sleep(2)

    if last_error:
        raise AssertionError(f"Container endpoints not ready: {last_error}")
    raise AssertionError("Container endpoints not ready")


@pytest.fixture
def interactive_browser(monkeypatch):
    browser_url = os.getenv("KICKTIPP_TEST_BROWSER_URL")
    if not browser_url:
        pytest.skip("KICKTIPP_TEST_BROWSER_URL is required for browser integration tests")
    fixture_app = Flask("login-fixture")
    cookie_value = uuid.uuid4().hex

    @fixture_app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            response = make_response(redirect("/profile"))
            response.set_cookie("fixture_session", cookie_value, max_age=86400, httponly=True)
            return response
        return '<form method="post"><button id="sign-in">Sign in</button></form>'

    @fixture_app.get("/profile")
    def profile():
        if request.cookies.get("fixture_session") != cookie_value:
            return redirect("/login")
        return '<a href="/logout"><span>Abmelden</span></a>'

    server = make_server("0.0.0.0", 0, fixture_app, threaded=True)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    base_url = f"http://host.docker.internal:{server.server_port}"
    monkeypatch.setattr(Config, "BROWSER_URL", browser_url)
    monkeypatch.setattr(Config, "PROFILE_URL", f"{base_url}/profile")
    monkeypatch.setattr(Config, "LOGIN_URL", f"{base_url}/login")
    monkeypatch.setattr(Config, "NAME_OF_COMPETITION", "fixture")
    monkeypatch.setattr(Config, "DRY_RUN", True)
    monkeypatch.setattr(Config, "reload_from_env", lambda: None)
    health = HealthStatus()
    monkeypatch.setattr(main, "health_status", health)
    monkeypatch.setattr(web_config_ui, "health_status", health)
    try:
        yield health, cookie_value
    finally:
        WebDriverManager.shutdown()
        server.shutdown()
        server.server_close()
        worker.join(5)


@pytest.mark.e2e
def test_interactive_browser_session_survives_cycles_and_restart(interactive_browser, monkeypatch):
    health, cookie_value = interactive_browser
    client = web_config_ui.app.test_client()
    response = client.post("/test-login")
    assert response.status_code == 409
    assert health.login_required is True

    with WebDriverManager.browser_session() as driver:
        session_id = driver.session_id
        driver.find_element(By.ID, "sign-in").click()

    assert client.post("/api/browser/confirm").status_code == 200
    assert health.login_required is False
    tipper = Mock()
    monkeypatch.setattr(main, "GameTipper", tipper)
    for _ in range(3):
        main.KicktippBot().run()
    assert tipper.return_value.tip_all_games.call_count == 3
    assert WebDriverManager.create_driver().session_id == session_id

    # The integration Grid uses a 45-second timeout; keepalive must preserve idle login.
    time.sleep(70)
    assert WebDriverManager.create_driver().session_id == session_id

    container = os.getenv("KICKTIPP_TEST_BROWSER_CONTAINER")
    if container:
        inspected = subprocess.run(
            ["docker", "inspect", container, "--format", "{{json .Config.Healthcheck.Test}}"],
            check=True, capture_output=True, text=True, timeout=10,
        )
        healthcheck = json.loads(inspected.stdout)
        command = healthcheck[1:] if healthcheck[0] == "CMD" else ["sh", "-c", healthcheck[1]]
        subprocess.run(["docker", "exec", container, *command], check=True, capture_output=True, timeout=10)

    WebDriverManager.shutdown()
    if container:
        subprocess.run(["docker", "restart", container], check=True, capture_output=True, timeout=60)
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            try:
                response = requests.get(f"{Config.BROWSER_URL}/status", timeout=3)
                if response.ok and response.json()["value"]["ready"]:
                    break
            except requests.RequestException:
                pass
            time.sleep(2)
        else:
            pytest.fail("Browser Grid did not recover after container restart")

    with WebDriverManager.browser_session() as restored:
        assert restored.session_id != session_id
        Authenticator(restored).login()
        assert restored.get_cookie("fixture_session")["value"] == cookie_value
        restored.delete_cookie("fixture_session")

    with pytest.raises(LoginRequiredError):
        main.KicktippBot().run()
    assert health.login_required is True
    assert health.failed_runs == 0
    assert client.post("/api/browser/confirm").status_code == 409


@pytest.mark.e2e
def test_novnc_requires_password():
    base_url = os.getenv("KICKTIPP_TEST_NOVNC_URL")
    if not base_url:
        pytest.skip("KICKTIPP_TEST_NOVNC_URL is required")
    assert requests.get(base_url, timeout=10).status_code == 200
    ws_url = base_url.replace("http://", "ws://").replace("https://", "wss://")
    connection = websocket.create_connection(
        f"{ws_url.rstrip('/')}/websockify", timeout=10, subprotocols=["binary"]
    )
    try:
        greeting = connection.recv()
        assert greeting.startswith(b"RFB ")
        connection.send_binary(b"RFB 003.008\n")
        security_types = connection.recv()
        while len(security_types) < security_types[0] + 1:
            security_types += connection.recv()
        supported = security_types[1:]
        assert 2 in supported  # VNC password authentication
        assert 1 not in supported  # No unauthenticated desktop access
    finally:
        connection.close()

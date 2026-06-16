import time

import pytest
import requests


@pytest.mark.e2e
def test_container_endpoints_are_live():
    base_url = "http://localhost"
    deadline = time.time() + 30

    last_error = None
    while time.time() < deadline:
        try:
            health = requests.get(f"{base_url}:8080/health", timeout=2)
            status = requests.get(f"{base_url}:8080/status", timeout=2)
            ui = requests.get(f"{base_url}:8000/", timeout=2)

            if health.status_code in (200, 503) and status.status_code == 200 and ui.status_code == 200:
                return
        except Exception as exc:
            last_error = exc

        time.sleep(2)

    if last_error:
        raise AssertionError(f"Container endpoints not ready: {last_error}")
    raise AssertionError("Container endpoints not ready")

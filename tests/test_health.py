from kicktipp_bot.health import HealthStatus


def test_mark_waiting_sets_status_and_error():
    health = HealthStatus()
    health.mark_waiting("Need config")
    status = health.get_status()

    assert status["status"] == "waiting"
    assert status["last_error"] == "Need config"
    assert status["healthy"] is True


def test_manual_login_wait_is_healthy_and_not_counted_as_failure():
    health = HealthStatus()
    assert health.mark_login_required("Please log in") is True
    assert health.mark_login_required("Still waiting") is False
    status = health.get_status()
    assert status["login_required"] is True
    assert status["healthy"] is True
    assert status["next_run_at"] is None
    assert status["stats"]["failed_runs"] == 0
    health.mark_paused()
    health.mark_resumed()
    assert health.status == "login_required"
    health.clear_login_required()
    assert health.login_required is False
    assert health.last_error is None

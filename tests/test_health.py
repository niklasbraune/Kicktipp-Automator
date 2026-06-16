from kicktipp_bot.health import HealthStatus


def test_mark_waiting_sets_status_and_error():
    health = HealthStatus()
    health.mark_waiting("Need config")
    status = health.get_status()

    assert status["status"] == "waiting"
    assert status["last_error"] == "Need config"
    assert status["healthy"] is True

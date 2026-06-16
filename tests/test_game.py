import pytest

from kicktipp_bot.models.game import Game


def test_validate_quotes_requires_three_values():
    with pytest.raises(ValueError):
        Game("A", "B", ["1.0", "2.0"], game_time=None)  # type: ignore[arg-type]


def test_calculate_tip_drawish(monkeypatch):
    monkeypatch.setattr("random.randint", lambda *_: 0)
    game = Game("A", "B", ["2", "2", "2"], game_time=None)  # type: ignore[arg-type]

    assert game.calculate_tip(schema="drawish") == (0, 0)


def test_calculate_tip_home_favored(monkeypatch):
    monkeypatch.setattr("random.randint", lambda *_: 0)
    game = Game("A", "B", ["1", "3", "5"], game_time=None)  # type: ignore[arg-type]

    assert game.calculate_tip(schema="balanced") == (3, 0)

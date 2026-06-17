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


def test_calculate_tip_worldcup2026_balanced():
    # Equal odds → Poisson model should return a draw-like low-scoring result
    game = Game("A", "B", ["2.5", "3.2", "2.5"], game_time=None)  # type: ignore[arg-type]
    home, away = game.calculate_tip(schema="worldcup2026")
    assert home >= 0 and away >= 0
    assert home <= 5 and away <= 5


def test_calculate_tip_worldcup2026_heavy_favorite():
    # Heavy home favourite → home team wins
    game = Game("A", "B", ["1.3", "5.0", "10.0"], game_time=None)  # type: ignore[arg-type]
    home, away = game.calculate_tip(schema="worldcup2026")
    assert home > away


def test_calculate_tip_worldcup2026_away_favorite():
    # Heavy away favourite → away team wins
    game = Game("A", "B", ["9.0", "5.0", "1.35"], game_time=None)  # type: ignore[arg-type]
    home, away = game.calculate_tip(schema="worldcup2026")
    assert away > home

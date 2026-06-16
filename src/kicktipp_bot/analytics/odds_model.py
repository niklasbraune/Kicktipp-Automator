"""Odds-based optimization using historical results for 2. Bundesliga."""

from __future__ import annotations

import csv
import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

import requests

logger = logging.getLogger(__name__)


@dataclass
class LeagueModel:
    avg_total_goals: float
    avg_home_goals: float
    avg_away_goals: float
    home_adv: float


class OptimizedOddsModel:
    """Provides an optimized tip based on historical odds and results."""

    CACHE_TTL_HOURS = 24

    @staticmethod
    def _season_code(now: Optional[datetime] = None) -> str:
        if not now:
            now = datetime.utcnow()
        year = now.year
        if now.month >= 7:
            start = year % 100
            end = (year + 1) % 100
        else:
            start = (year - 1) % 100
            end = year % 100
        return f"{start:02d}{end:02d}"

    @staticmethod
    def _data_url(season_code: str) -> str:
        return f"https://www.football-data.co.uk/mmz4281/{season_code}/D2.csv"

    @staticmethod
    def _cache_path(season_code: str) -> str:
        cache_dir = os.path.join(os.getcwd(), ".cache")
        os.makedirs(cache_dir, exist_ok=True)
        return os.path.join(cache_dir, f"odds_model_D2_{season_code}.json")

    @classmethod
    def _load_cached(cls, season_code: str) -> Optional[LeagueModel]:
        path = cls._cache_path(season_code)
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            fetched_at = datetime.fromisoformat(payload.get("fetched_at"))
            if datetime.utcnow() - fetched_at > timedelta(hours=cls.CACHE_TTL_HOURS):
                return None
            data = payload.get("model")
            if not data:
                return None
            return LeagueModel(**data)
        except Exception as e:
            logger.warning(f"Could not load cached model: {e}")
            return None

    @classmethod
    def _save_cache(cls, season_code: str, model: LeagueModel) -> None:
        path = cls._cache_path(season_code)
        payload = {
            "fetched_at": datetime.utcnow().isoformat(),
            "model": {
                "avg_total_goals": model.avg_total_goals,
                "avg_home_goals": model.avg_home_goals,
                "avg_away_goals": model.avg_away_goals,
                "home_adv": model.home_adv,
            },
        }
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f)
        except Exception as e:
            logger.warning(f"Could not save model cache: {e}")

    @classmethod
    def _build_model(cls, season_code: str) -> Optional[LeagueModel]:
        url = cls._data_url(season_code)
        logger.info(f"Loading historical data: {url}")
        try:
            response = requests.get(url, timeout=15)
            response.raise_for_status()
        except Exception as e:
            logger.warning(f"Failed to fetch historical data: {e}")
            return None

        home_goals = []
        away_goals = []

        try:
            decoded = response.content.decode("utf-8", errors="ignore").splitlines()
            reader = csv.DictReader(decoded)
            for row in reader:
                fthg = row.get("FTHG")
                ftag = row.get("FTAG")
                if fthg is None or ftag is None:
                    continue
                try:
                    h = int(float(fthg))
                    a = int(float(ftag))
                except Exception:
                    continue
                home_goals.append(h)
                away_goals.append(a)
        except Exception as e:
            logger.warning(f"Failed to parse historical data: {e}")
            return None

        if not home_goals or not away_goals:
            return None

        avg_home = sum(home_goals) / len(home_goals)
        avg_away = sum(away_goals) / len(away_goals)
        avg_total = avg_home + avg_away
        model = LeagueModel(
            avg_total_goals=avg_total,
            avg_home_goals=avg_home,
            avg_away_goals=avg_away,
            home_adv=avg_home - avg_away,
        )
        cls._save_cache(season_code, model)
        return model

    @classmethod
    def load_model(cls) -> Optional[LeagueModel]:
        season_code = cls._season_code()
        cached = cls._load_cached(season_code)
        if cached:
            return cached
        return cls._build_model(season_code)

    @classmethod
    def calculate_tip(cls, quotes: List[str]) -> Tuple[int, int]:
        model = cls.load_model()
        if not model or len(quotes) < 3:
            return 1, 1

        try:
            home = float(quotes[0])
            draw = float(quotes[1])
            away = float(quotes[2])
        except Exception:
            return 1, 1

        # Implied probabilities
        inv = [1.0 / home, 1.0 / draw, 1.0 / away]
        s = sum(inv)
        p_home, p_draw, p_away = [v / s for v in inv]

        expected_total = model.avg_total_goals
        expected_diff = (p_home - p_away) * (expected_total + abs(model.home_adv))

        base_home = expected_total / 2 + expected_diff / 2 + model.home_adv / 2
        base_away = expected_total / 2 - expected_diff / 2 - model.home_adv / 2

        # Draw bias
        if p_draw >= 0.32 and abs(expected_diff) < 0.4:
            goal = max(1, round(expected_total / 2))
            return goal, goal

        home_goals = max(0, round(base_home))
        away_goals = max(0, round(base_away))

        if home_goals == 0 and away_goals == 0:
            return (1, 0) if p_home >= p_away else (0, 1)

        return home_goals, away_goals

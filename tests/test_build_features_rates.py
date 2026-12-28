import pandas as pd
import pytest
from pathlib import Path

from features.builder import build_features
from tests.expected_role_fixtures import role_kwargs, write_role_table


def _write_processed(tmp_path: Path) -> Path:
    proc = tmp_path / "processed"
    proc.mkdir()

    pd.DataFrame([
        {"id": 1, "club_id": 1, "position_id": 4, "now_cost": 90,
         "chance_of_playing_next_round": 100.0},
        {"id": 2, "club_id": 1, "position_id": 4, "now_cost": 50,
         "chance_of_playing_next_round": 100.0},
    ]).to_parquet(proc / "players.parquet", index=False)

    pd.DataFrame([{"id": 1, "name": "Arsenal", "short_name": "ARS", "strength": 4}]).to_parquet(
        proc / "clubs.parquet", index=False
    )

    pd.DataFrame([
        {"id": 10, "gameweek_id": 3, "home_club_id": 1, "away_club_id": 2,
         "team_h_difficulty": 3, "team_a_difficulty": 3},
    ]).to_parquet(proc / "fixtures.parquet", index=False)

    # Player 1: GW1 1 goal in 90 min, GW2 1 assist in 90 min. Player 2: no history.
    pd.DataFrame([
        {"player_id": 1, "gameweek_id": 1, "minutes": 90, "total_points": 8,
         "goals_scored": 1, "assists": 0, "clean_sheets": 0, "goals_conceded": 0,
         "own_goals": 0, "penalties_saved": 0, "penalties_missed": 0,
         "yellow_cards": 0, "red_cards": 0, "saves": 0, "bonus": 0},
        {"player_id": 1, "gameweek_id": 2, "minutes": 90, "total_points": 3,
         "goals_scored": 0, "assists": 1, "clean_sheets": 0, "goals_conceded": 0,
         "own_goals": 0, "penalties_saved": 0, "penalties_missed": 0,
         "yellow_cards": 0, "red_cards": 0, "saves": 0, "bonus": 0},
    ]).to_parquet(proc / "player_performances.parquet", index=False)

    return proc


def test_build_features_emits_per90_rates_and_seed_flag(tmp_path):
    proc = _write_processed(tmp_path)
    table = write_role_table(tmp_path / "roles.csv", [1, 2])
    df = build_features(proc, target_gw=3, **role_kwargs(table))

    p1 = df[df["player_id"] == 1].iloc[0]
    # Recency 0.95 on GW1 + shrink strength 4 toward unweighted 0.5/90 seed.
    assert p1["per90_goals"] == pytest.approx(0.4958, rel=1e-4)
    assert p1["per90_assists"] == pytest.approx(0.5042, rel=1e-4)
    assert bool(p1["has_prior_seed"]) is False
    assert bool(p1["has_seed"]) is True

    p2 = df[df["player_id"] == 2].iloc[0]
    assert bool(p2["has_prior_seed"]) is False
    assert bool(p2["has_fallback_prior"]) is True
    assert bool(p2["has_seed"]) is True
    assert p2["per90_goals"] == 0.5
    assert p2["per90_shots"] == 0.0
    assert p2["per90_key_passes"] == 0.0


def test_build_features_emits_challenge_per90_rates(tmp_path: Path) -> None:
    proc = _write_processed(tmp_path)
    perf = pd.read_parquet(proc / "player_performances.parquet")
    perf["total_shots"] = [3, 1]
    perf["shots_on_target"] = [2, 0]
    perf["key_passes"] = [1, 3]
    perf.to_parquet(proc / "player_performances.parquet", index=False)

    table = write_role_table(tmp_path / "roles.csv", [1, 2])
    df = build_features(proc, target_gw=3, **role_kwargs(table))

    p1 = df[df["player_id"] == 1].iloc[0]
    assert p1["per90_shots"] > 0.0
    assert p1["per90_shots_on_target"] > 0.0
    assert p1["per90_key_passes"] > 0.0
    assert p1["per90_dribbles"] == 0.0


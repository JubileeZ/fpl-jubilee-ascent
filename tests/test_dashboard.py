import json
import os
from pathlib import Path
from typing import Any
import pandas as pd
import pytest

from commands.export_dashboard import (
    build_dashboard_dataset,
    export_dashboard_data,
    resolve_horizon_start,
)


def test_build_dashboard_dataset(tmp_path: Path):
    processed_dir = tmp_path / "data" / "processed"
    processed_dir.mkdir(parents=True)

    # 1. Create mock players parquet
    players_df = pd.DataFrame([
        {
            "id": 1,
            "code": 101,
            "first_name": "Erling",
            "second_name": "Haaland",
            "web_name": "Haaland",
            "club_id": 1,
            "position_id": 4,  # FWD
            "now_cost": 150,
            "status": "a",
            "chance_of_playing_next_round": 100,
            "news": "",
            "total_points": 200,
            "minutes": 1800,
            "starts": 20,
            "ict_index": "250.0",
            "influence": "100.0",
            "creativity": "50.0",
            "threat": "100.0",
            "expected_goals": "15.0",
            "expected_assists": "5.0",
            "selected_by_percent": 12.5,
        },
        {
            "id": 2,
            "code": 102,
            "first_name": "Mohamed",
            "second_name": "Salah",
            "web_name": "Salah",
            "club_id": 2,
            "position_id": 3,  # MID
            "now_cost": 125,
            "status": "a",
            "chance_of_playing_next_round": 100,
            "news": "",
            "total_points": 180,
            "minutes": 1620,
            "starts": 18,
            "ict_index": "220.0",
            "influence": "90.0",
            "creativity": "80.0",
            "threat": "50.0",
            "expected_goals": "12.0",
            "expected_assists": "8.0",
        },
    ])
    players_df.to_parquet(processed_dir / "players.parquet")

    # 2. Create mock clubs parquet
    clubs_df = pd.DataFrame([
        {"id": 1, "name": "Manchester City", "short_name": "MCI"},
        {"id": 2, "name": "Liverpool", "short_name": "LIV"},
    ])
    clubs_df.to_parquet(processed_dir / "clubs.parquet")

    # 3. Create mock gameweeks parquet
    gameweeks_df = pd.DataFrame([
        {"id": 1, "name": "Gameweek 1", "is_next": True, "finished": False},
        {"id": 2, "name": "Gameweek 2", "is_next": False, "finished": False},
    ])
    gameweeks_df.to_parquet(processed_dir / "gameweeks.parquet")

    # Mock predictions DataFrame
    predictions_df = pd.DataFrame([
        {
            "player_id": 1,
            "gameweek_id": 1,
            "projected_points": 7.5,
            "projected_minutes": 85.0,
            "xp_goals": 1.0,  # FWD goal = 4 pts
            "xp_assists": 0.5, # 1.5 pts
            "xp_clean_sheet": 0.0,
            "xp_defcon": 0.0,
            "xp_bonus": 1.0,
        },
        {
            "player_id": 2,
            "gameweek_id": 1,
            "projected_points": 8.0,
            "projected_minutes": 90.0,
            "xp_goals": 0.8,  # MID goal = 5 pts -> 4.0 pts
            "xp_assists": 0.6, # 1.8 pts
            "xp_clean_sheet": 0.4, # MID CS = 1 pt -> 0.4 pts
            "xp_defcon": 0.0,
            "xp_bonus": 1.2,
        },
    ])

    dataset = build_dashboard_dataset(
        processed_dir=processed_dir,
        predictions_df=predictions_df,
        target_gw=1,
        horizon=1,
    )

    assert "players" in dataset
    assert "meta" in dataset
    assert len(dataset["players"]) == 2

    haaland = next(p for p in dataset["players"] if p["id"] == 1)
    assert haaland["name"] == "Haaland"
    assert haaland["team"] == "MCI"
    assert haaland["price"] == 15.0
    assert haaland["pts_per_start"] == 10.0  # 200 / 20
    assert haaland["pts_per_90"] == 10.0     # (200 / 1800) * 90
    assert "projections" in haaland
    assert "gw1" in haaland["projections"]
    assert "models" in haaland
    gw1 = haaland["projections"]["gw1"]
    assert gw1["xg_pts"] == 4.0  # 1.0 * 4
    assert gw1["xa_pts"] == 1.5  # 0.5 * 3
    assert gw1["total_xp"] == 7.5
    assert haaland["ownership_pct"] == 12.5
    assert "expected_role" not in haaland
    assert dataset["meta"]["planning_gw_ids"] == [1]
    assert "calibrated_matchup_hybrid" in dataset["meta"]["catalog_models"]
    assert "participation_penalty_hybrid" not in dataset["meta"]["catalog_models"]
    assert "dual_vector_state_hybrid" not in dataset["meta"]["catalog_models"]
    slice_h = haaland["explorer"]["planning_horizon"]
    assert slice_h["n_gameweeks"] == 1
    assert slice_h["total"] == 7.5
    assert slice_h["xp_goals"] == 1.0
    assert any(c["chip"] == "wc" and c["chip_set"] == 1 for c in dataset["meta"]["available_chips"])


def test_explorer_full_season_includes_gws_outside_planning_horizon(tmp_path: Path) -> None:
    processed_dir = tmp_path / "data" / "processed"
    processed_dir.mkdir(parents=True)
    pd.DataFrame([{
        "id": 1, "code": 101, "first_name": "Erling", "second_name": "Haaland",
        "web_name": "Haaland", "club_id": 1, "position_id": 4, "now_cost": 150,
        "status": "a", "chance_of_playing_next_round": 100, "news": "",
        "total_points": 0, "minutes": 0, "starts": 0, "ict_index": "0",
        "influence": "0", "creativity": "0", "threat": "0",
        "expected_goals": "0", "expected_assists": "0", "selected_by_percent": 40.0,
    }]).to_parquet(processed_dir / "players.parquet")
    pd.DataFrame([{"id": 1, "name": "Manchester City", "short_name": "MCI"}]).to_parquet(
        processed_dir / "clubs.parquet"
    )
    pd.DataFrame([
        {"id": 1, "name": "Gameweek 1", "is_next": True, "finished": False},
        {"id": 2, "name": "Gameweek 2", "is_next": False, "finished": False},
    ]).to_parquet(processed_dir / "gameweeks.parquet")
    predictions = pd.DataFrame([
        {
            "player_id": 1, "gameweek_id": 1, "projected_points": 7.5, "projected_minutes": 85.0,
            "xp_goals": 1.0, "xp_assists": 0.5, "xp_clean_sheet": 0.0, "xp_defcon": 0.0,
            "xp_bonus": 1.0, "xp_minutes": 2.0, "xp_conceded": 0.0, "xp_saves": 0.0,
        },
        {
            "player_id": 1, "gameweek_id": 2, "projected_points": 3.0, "projected_minutes": 70.0,
            "xp_goals": 0.0, "xp_assists": 0.0, "xp_clean_sheet": 0.0, "xp_defcon": 0.0,
            "xp_bonus": 0.0, "xp_minutes": 2.0, "xp_conceded": 0.0, "xp_saves": 0.0,
        },
    ])
    dataset = build_dashboard_dataset(
        processed_dir=processed_dir,
        predictions_df=predictions,
        target_gw=1,
        horizon=1,
    )
    haaland = dataset["players"][0]
    assert dataset["meta"]["planning_gw_ids"] == [1]
    assert haaland["total_xp_horizon"] == 7.5
    assert haaland["explorer"]["planning_horizon"]["total"] == 7.5
    assert haaland["projections"]["gw2"]["total_xp"] == 3.0
    clamped = build_dashboard_dataset(
        processed_dir=processed_dir,
        predictions_df=predictions,
        target_gw=1,
        horizon=25,
    )
    assert clamped["meta"]["horizon"] == 19
    assert clamped["meta"]["max_horizon"] == 19
    assert clamped["meta"]["planning_gw_ids"] == list(range(1, 20))
    assert clamped["meta"]["horizon_start"] == 1
    assert clamped["meta"]["horizon_end"] == 19
    assert clamped["meta"]["unfinished_gameweeks"][:10] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    ten = build_dashboard_dataset(
        processed_dir=processed_dir,
        predictions_df=predictions,
        target_gw=1,
        horizon=10,
    )
    assert ten["meta"]["horizon"] == 10
    assert ten["meta"]["planning_gw_ids"] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]


def test_realized_slice_appears_after_finished_gameweek(tmp_path: Path) -> None:
    processed_dir = tmp_path / "data" / "processed"
    processed_dir.mkdir(parents=True)
    pd.DataFrame([{
        "id": 1, "code": 101, "first_name": "Erling", "second_name": "Haaland",
        "web_name": "Haaland", "club_id": 1, "position_id": 4, "now_cost": 150,
        "status": "a", "chance_of_playing_next_round": 100, "news": "",
        "total_points": 8, "minutes": 90, "starts": 1, "ict_index": "0",
        "influence": "0", "creativity": "0", "threat": "0",
        "expected_goals": "0", "expected_assists": "0", "selected_by_percent": 40.0,
    }]).to_parquet(processed_dir / "players.parquet")
    pd.DataFrame([{"id": 1, "name": "Manchester City", "short_name": "MCI"}]).to_parquet(
        processed_dir / "clubs.parquet"
    )
    pd.DataFrame([
        {"id": 1, "name": "Gameweek 1", "is_next": False, "finished": True},
        {"id": 2, "name": "Gameweek 2", "is_next": True, "finished": False},
    ]).to_parquet(processed_dir / "gameweeks.parquet")
    pd.DataFrame([{
        "player_id": 1, "fixture_id": 10, "gameweek_id": 1, "minutes": 90, "total_points": 8,
        "goals_scored": 1, "assists": 0, "clean_sheets": 0, "goals_conceded": 2,
        "saves": 0, "bonus": 2, "defensive_contribution": 0,
    }]).to_parquet(processed_dir / "player_performances.parquet")
    predictions = pd.DataFrame([{
        "player_id": 1, "gameweek_id": 2, "projected_points": 6.0, "projected_minutes": 90.0,
        "xp_goals": 1.0, "xp_assists": 0.0, "xp_clean_sheet": 0.0, "xp_defcon": 0.0, "xp_bonus": 0.0,
    }])
    dataset = build_dashboard_dataset(
        processed_dir=processed_dir,
        predictions_df=predictions,
        target_gw=2,
        horizon=1,
    )
    slice_h = dataset["players"][0]["explorer"]["planning_horizon"]
    assert slice_h["total"] == 6.0
    assert slice_h["n_gameweeks"] == 1
    assert 1 not in dataset["meta"]["planning_gw_ids"]
    assert dataset["meta"]["planning_gw_ids"] == [2]
    assert dataset["meta"]["horizon_start"] == 2
    assert 1 not in dataset["meta"]["unfinished_gameweeks"]


def test_build_dashboard_dataset_multi_model(tmp_path: Path):
    processed_dir = tmp_path / "data" / "processed"
    processed_dir.mkdir(parents=True)

    players_df = pd.DataFrame([{
        "id": 1, "code": 101, "first_name": "Erling", "second_name": "Haaland",
        "web_name": "Haaland", "club_id": 1, "position_id": 4, "now_cost": 150,
        "status": "a", "chance_of_playing_next_round": 100, "news": "",
        "total_points": 100, "minutes": 900, "starts": 10, "ict_index": "100.0",
        "influence": "50.0", "creativity": "25.0", "threat": "50.0",
        "expected_goals": "8.0", "expected_assists": "2.0",
    }])
    players_df.to_parquet(processed_dir / "players.parquet")
    clubs_df = pd.DataFrame([{"id": 1, "name": "Manchester City", "short_name": "MCI"}])
    clubs_df.to_parquet(processed_dir / "clubs.parquet")
    gameweeks_df = pd.DataFrame([{"id": 1, "name": "Gameweek 1", "is_next": True, "finished": False}])
    gameweeks_df.to_parquet(processed_dir / "gameweeks.parquet")

    pred_m1 = pd.DataFrame([{
        "player_id": 1, "gameweek_id": 1, "projected_points": 7.5, "projected_minutes": 90.0,
        "xp_goals": 1.0, "xp_assists": 0.5, "xp_clean_sheet": 0.0, "xp_defcon": 0.0, "xp_bonus": 1.0,
    }])
    pred_m2 = pd.DataFrame([{
        "player_id": 1, "gameweek_id": 1, "projected_points": 5.0, "projected_minutes": 80.0,
        "xp_goals": 0.5, "xp_assists": 0.2, "xp_clean_sheet": 0.0, "xp_defcon": 0.0, "xp_bonus": 0.5,
    }])

    dataset = build_dashboard_dataset(
        processed_dir=processed_dir,
        predictions_df={"model_a": pred_m1, "model_b": pred_m2},
        target_gw=1,
        horizon=1,
        default_model_name="model_a",
    )

    assert dataset["meta"]["models"] == ["model_a", "model_b"]
    assert dataset["meta"]["default_model"] == "model_a"

    haaland = dataset["players"][0]
    assert "models" in haaland
    assert "model_a" in haaland["models"]
    assert "model_b" in haaland["models"]
    assert haaland["models"]["model_a"]["total_xp_horizon"] == 7.5
    assert haaland["models"]["model_b"]["total_xp_horizon"] == 5.0


def test_horizon_start_is_earliest_unfinished_not_is_next(tmp_path: Path) -> None:
    processed_dir = tmp_path / "data" / "processed"
    processed_dir.mkdir(parents=True)
    pd.DataFrame([{
        "id": 1, "code": 101, "first_name": "Erling", "second_name": "Haaland",
        "web_name": "Haaland", "club_id": 1, "position_id": 4, "now_cost": 150,
        "status": "a", "chance_of_playing_next_round": 100, "news": "",
        "total_points": 0, "minutes": 0, "starts": 0, "ict_index": "0",
        "influence": "0", "creativity": "0", "threat": "0",
        "expected_goals": "0", "expected_assists": "0", "selected_by_percent": 40.0,
    }]).to_parquet(processed_dir / "players.parquet")
    pd.DataFrame([{"id": 1, "name": "Manchester City", "short_name": "MCI"}]).to_parquet(
        processed_dir / "clubs.parquet"
    )
    pd.DataFrame([
        {"id": 1, "name": "Gameweek 1", "is_next": False, "finished": True},
        {"id": 2, "name": "Gameweek 2", "is_next": False, "finished": False},
        {"id": 3, "name": "Gameweek 3", "is_next": True, "finished": False},
    ]).to_parquet(processed_dir / "gameweeks.parquet")
    predictions = pd.DataFrame([
        {
            "player_id": 1, "gameweek_id": 2, "projected_points": 6.0, "projected_minutes": 90.0,
            "xp_goals": 1.0, "xp_assists": 0.0, "xp_clean_sheet": 0.0, "xp_defcon": 0.0, "xp_bonus": 0.0,
        },
        {
            "player_id": 1, "gameweek_id": 3, "projected_points": 5.0, "projected_minutes": 90.0,
            "xp_goals": 0.8, "xp_assists": 0.0, "xp_clean_sheet": 0.0, "xp_defcon": 0.0, "xp_bonus": 0.0,
        },
    ])
    assert resolve_horizon_start(processed_dir) == 2
    dataset = build_dashboard_dataset(
        processed_dir, predictions, target_gw=resolve_horizon_start(processed_dir), horizon=6
    )
    assert dataset["meta"]["horizon_start"] == 2
    assert dataset["meta"]["planning_gw_ids"] == [2, 3, 4, 5, 6, 7]
    assert dataset["meta"]["horizon_end"] == 7
    snapped = build_dashboard_dataset(processed_dir, predictions, target_gw=1, horizon=6)
    assert snapped["meta"]["horizon_start"] == 2
    kept = build_dashboard_dataset(processed_dir, predictions, target_gw=3, horizon=6)
    assert kept["meta"]["horizon_start"] == 3


def test_export_dashboard_data_writes_json(tmp_path: Path):
    output_path = tmp_path / "dashboard_data.json"
    dummy_data = {"meta": {"target_gw": 1}, "players": []}
    export_dashboard_data(dummy_data, output_path)

    assert output_path.exists()
    with open(output_path, "r", encoding="utf-8") as f:
        loaded = json.load(f)
    assert loaded["meta"]["target_gw"] == 1


def test_build_dashboard_dataset_omits_transfer_plan(tmp_path: Path) -> None:
    processed_dir = tmp_path / "data" / "processed"
    processed_dir.mkdir(parents=True)
    pd.DataFrame([{
        "id": 10, "code": 101, "first_name": "Erling", "second_name": "Haaland",
        "web_name": "Haaland", "club_id": 1, "position_id": 4, "now_cost": 150,
        "status": "a", "chance_of_playing_next_round": 100, "news": "",
        "total_points": 0, "minutes": 0, "starts": 0, "ict_index": "0",
        "influence": "0", "creativity": "0", "threat": "0",
        "expected_goals": "0", "expected_assists": "0", "selected_by_percent": 0,
    }]).to_parquet(processed_dir / "players.parquet")
    pd.DataFrame([{"id": 1, "name": "Manchester City", "short_name": "MCI"}]).to_parquet(
        processed_dir / "clubs.parquet"
    )
    pd.DataFrame([{"id": 1, "name": "Gameweek 1", "is_next": True, "finished": False}]).to_parquet(
        processed_dir / "gameweeks.parquet"
    )
    plan = {
        "meta": {"champion": "participation_state_hybrid", "horizon": 6, "next_gw": 1},
        "weeks": [{"gw": 1, "chip": "BB", "squad_ids": [10], "lineup_ids": [10], "bench_ids": [], "buy": [], "sell": []}],
        "summary": "",
    }
    sol_path = tmp_path / "solution.json"
    sol_path.write_text(json.dumps(plan), encoding="utf-8")
    predictions = pd.DataFrame([{
        "player_id": 10, "gameweek_id": 1, "projected_points": 8.0, "projected_minutes": 90.0,
        "xp_goals": 1.0, "xp_assists": 0.0, "xp_clean_sheet": 0.0, "xp_defcon": 0.0, "xp_bonus": 0.0,
    }])
    dataset = build_dashboard_dataset(
        processed_dir, predictions, target_gw=1, horizon=6, solution_path=sol_path
    )
    assert "transfer_plan" not in dataset
    assert "solution_model_name" not in dataset["meta"]
    assert "prefilled_squad_ids" not in dataset["meta"]
    assert "dream_team_ids" not in dataset["meta"]
    assert "dream_team" not in dataset


def test_build_dashboard_dataset_embeds_owned_squad_from_user_picks(tmp_path: Path) -> None:
    processed_dir = tmp_path / "data" / "processed"
    processed_dir.mkdir(parents=True)
    pd.DataFrame([
        {
            "id": 10, "code": 101, "first_name": "Erling", "second_name": "Haaland",
            "web_name": "Haaland", "club_id": 1, "position_id": 4, "now_cost": 150,
            "status": "a", "chance_of_playing_next_round": 100, "news": "",
            "total_points": 0, "minutes": 0, "starts": 0, "ict_index": "0",
            "influence": "0", "creativity": "0", "threat": "0",
            "expected_goals": "0", "expected_assists": "0", "selected_by_percent": 0,
        },
        {
            "id": 20, "code": 202, "first_name": "Bryan", "second_name": "Mbeumo",
            "web_name": "Mbeumo", "club_id": 1, "position_id": 3, "now_cost": 80,
            "status": "a", "chance_of_playing_next_round": 100, "news": "",
            "total_points": 0, "minutes": 0, "starts": 0, "ict_index": "0",
            "influence": "0", "creativity": "0", "threat": "0",
            "expected_goals": "0", "expected_assists": "0", "selected_by_percent": 0,
        },
    ]).to_parquet(processed_dir / "players.parquet")
    pd.DataFrame([{"id": 1, "name": "Manchester City", "short_name": "MCI"}]).to_parquet(
        processed_dir / "clubs.parquet"
    )
    pd.DataFrame([{"id": 1, "name": "Gameweek 1", "is_next": True, "finished": False}]).to_parquet(
        processed_dir / "gameweeks.parquet"
    )
    pd.DataFrame([
        {"entry_id": 1, "gameweek_id": 1, "player_id": 20, "lineup_index": 7,
         "multiplier": 2, "is_captain": True, "is_vice_captain": False},
        {"entry_id": 1, "gameweek_id": 1, "player_id": 10, "lineup_index": 1,
         "multiplier": 1, "is_captain": False, "is_vice_captain": True},
    ]).to_parquet(processed_dir / "user_picks.parquet")
    sol_path = tmp_path / "solution.json"
    sol_path.write_text(json.dumps({
        "meta": {"champion": "participation_state_hybrid"},
        "weeks": [{"gw": 1, "chip": None, "squad_ids": [99], "lineup_ids": [99], "bench_ids": [], "buy": [], "sell": []}],
    }), encoding="utf-8")
    predictions = pd.DataFrame([
        {"player_id": 10, "gameweek_id": 1, "projected_points": 8.0, "projected_minutes": 90.0,
         "xp_goals": 1.0, "xp_assists": 0.0, "xp_clean_sheet": 0.0, "xp_defcon": 0.0, "xp_bonus": 0.0},
        {"player_id": 20, "gameweek_id": 1, "projected_points": 6.0, "projected_minutes": 90.0,
         "xp_goals": 0.5, "xp_assists": 0.4, "xp_clean_sheet": 0.0, "xp_defcon": 0.0, "xp_bonus": 0.0},
    ])
    dataset = build_dashboard_dataset(
        processed_dir, predictions, target_gw=1, horizon=5, solution_path=sol_path, with_squad=True
    )
    assert dataset["meta"]["owned_squad_ids"] == [10, 20]
    assert dataset["meta"]["owned_captain_id"] == 20
    assert dataset["meta"]["owned_vice_captain_id"] == 10
    assert "prefilled_squad_ids" not in dataset["meta"]

    impersonal = build_dashboard_dataset(
        processed_dir, predictions, target_gw=1, horizon=5, solution_path=sol_path
    )
    assert impersonal["meta"]["owned_squad_ids"] == []


def test_dashboard_contract_includes_itb_selling_price_and_event_components(tmp_path: Path) -> None:
    processed_dir = tmp_path / "data" / "processed"
    processed_dir.mkdir(parents=True)
    pd.DataFrame([
        {
            "id": 10, "code": 101, "first_name": "Erling", "second_name": "Haaland",
            "web_name": "Haaland", "club_id": 1, "position_id": 4, "now_cost": 150,
            "status": "a", "chance_of_playing_next_round": 100, "news": "",
            "total_points": 0, "minutes": 0, "starts": 0, "ict_index": "0",
            "influence": "0", "creativity": "0", "threat": "0",
            "expected_goals": "0", "expected_assists": "0", "selected_by_percent": 0,
        },
        {
            "id": 20, "code": 202, "first_name": "Bryan", "second_name": "Mbeumo",
            "web_name": "Mbeumo", "club_id": 2, "position_id": 3, "now_cost": 80,
            "status": "a", "chance_of_playing_next_round": 100, "news": "",
            "total_points": 0, "minutes": 0, "starts": 0, "ict_index": "0",
            "influence": "0", "creativity": "0", "threat": "0",
            "expected_goals": "0", "expected_assists": "0", "selected_by_percent": 0,
        },
    ]).to_parquet(processed_dir / "players.parquet")
    pd.DataFrame([
        {"id": 1, "name": "Manchester City", "short_name": "MCI"},
        {"id": 2, "name": "Brentford", "short_name": "BRE"},
    ]).to_parquet(processed_dir / "clubs.parquet")
    pd.DataFrame([{"id": 1, "name": "Gameweek 1", "is_next": True, "finished": False}]).to_parquet(
        processed_dir / "gameweeks.parquet"
    )
    pd.DataFrame([
        {"entry_id": 1, "gameweek_id": 1, "player_id": 10, "lineup_index": 11,
         "multiplier": 1, "is_captain": False, "is_vice_captain": True,
         "purchase_price": 145, "selling_price": 146},
        {"entry_id": 1, "gameweek_id": 1, "player_id": 20, "lineup_index": 7,
         "multiplier": 2, "is_captain": True, "is_vice_captain": False,
         "purchase_price": 80, "selling_price": 80},
    ]).to_parquet(processed_dir / "user_picks.parquet")
    pd.DataFrame([
        {"entry_id": 1, "bank": 5, "value": 1000, "free_transfers": 2, "active_chip": None},
    ]).to_parquet(processed_dir / "user_state.parquet")
    predictions = pd.DataFrame([
        {"player_id": 10, "gameweek_id": 1, "projected_points": 8.0, "projected_minutes": 90.0,
         "xp_minutes": 2.0, "xp_goals": 1.2, "xp_assists": 0.3, "xp_clean_sheet": 0.0,
         "xp_conceded": 0.0, "xp_defcon": 0.4, "xp_saves": 0.0, "xp_bonus": 0.5},
        {"player_id": 20, "gameweek_id": 1, "projected_points": 6.0, "projected_minutes": 90.0,
         "xp_minutes": 2.0, "xp_goals": 0.5, "xp_assists": 0.4, "xp_clean_sheet": 0.1,
         "xp_conceded": 0.0, "xp_defcon": 0.2, "xp_saves": 0.0, "xp_bonus": 0.3},
    ])
    dataset = build_dashboard_dataset(processed_dir, predictions, target_gw=1, horizon=1, with_squad=True)
    assert dataset["meta"]["itb"] == 0.5
    assert dataset["meta"]["free_transfers"] == 2
    haaland = next(p for p in dataset["players"] if p["id"] == 10)
    mbeumo = next(p for p in dataset["players"] if p["id"] == 20)
    assert haaland["owned"] is True
    assert haaland["lineup_index"] == 11
    assert haaland["selling_price"] == 14.6
    assert haaland["official_captain"] is False
    assert mbeumo["official_captain"] is True
    gw1 = haaland["projections"]["gw1"]
    assert gw1["xp_goals"] == 1.2
    assert gw1["xp_assists"] == 0.3
    assert gw1["xp_clean_sheet"] == 0.0
    assert gw1["xp_defcon"] == 0.4
    assert gw1["xp_bonus"] == 0.5
    assert gw1["xp_minutes"] == 2.0
    assert "xp_goals" in gw1


def test_ingest_live_data_does_not_pass_role_flags(monkeypatch) -> None:
    captured: list[list[str]] = []

    async def fake_main(argv=None) -> None:
        captured.append(list(argv or []))

    monkeypatch.setattr("commands.refresh_data.main", fake_main)
    from commands.dashboard import ingest_live_data
    ingest_live_data("2026-27")
    assert captured[0][:2] == ["--season", "2026-27"]
    assert "--keep-roles" not in captured[0]
    assert "--rebuild-roles" not in captured[0]


def test_run_refresh_job_ok_and_project_refuse(monkeypatch) -> None:
    from commands.dashboard import (
        dream_team_status,
        refresh_status,
        reset_dream_team_state,
        reset_refresh_state,
        run_refresh_job,
        _set_dream_state,
    )

    reset_refresh_state()
    reset_dream_team_state()
    _set_dream_state(status="ok", player_ids=[1, 2], detail="old")
    monkeypatch.setattr("commands.dashboard.ingest_live_data", lambda: None)
    monkeypatch.setattr("commands.dashboard.run_dashboard_export", lambda **_kwargs: None)
    run_refresh_job()
    assert refresh_status()["status"] == "ok"
    assert dream_team_status()["status"] == "idle"
    assert dream_team_status()["player_ids"] is None

    reset_refresh_state()

    def boom(**_kwargs):
        raise ValueError("projection failed")

    monkeypatch.setattr("commands.dashboard.run_dashboard_export", boom)
    run_refresh_job()
    assert refresh_status()["status"] == "error"
    assert "projection failed" in str(refresh_status()["error"])


@pytest.mark.usefixtures("unsealed_model_selection")
def test_projection_model_names_defaults_to_champion_not_slate() -> None:
    from commands.dashboard import posted_primary_model
    from models.selection import default_model_name, projection_model_names

    assert projection_model_names(None, None) == [default_model_name()]
    assert projection_model_names("linear_baseline", None) == ["linear_baseline"]
    assert projection_model_names(None, ["a", "b"]) == ["a", "b"]
    assert posted_primary_model({"model": "metrics_component_hybrid"}) == "metrics_component_hybrid"
    assert posted_primary_model({"model": "default"}) == default_model_name()
    assert posted_primary_model({"model": ""}) == default_model_name()
    assert posted_primary_model({}) == default_model_name()
    # Stale cache / retired names are not aliases — fall back to Champion.
    assert posted_primary_model({"model": "dual_vector_state_hybrid"}) == default_model_name()
    assert posted_primary_model({"model": "not_a_real_model"}) == default_model_name()


@pytest.mark.usefixtures("unsealed_model_selection")
def test_handle_dashboard_api_refresh_posts_primary_model(monkeypatch: pytest.MonkeyPatch) -> None:
    from commands import dashboard as dash

    captured: dict[str, object] = {}

    def fake_start(**kwargs: object) -> tuple[int, dict[str, object]]:
        captured.update(kwargs)
        return 202, {"status": "running", "error": None, "detail": "Starting…"}

    monkeypatch.setattr(dash, "start_refresh", fake_start)
    status, payload = dash.handle_dashboard_api(
        "POST", "/api/refresh", {"model": "metrics_component_hybrid"}
    )
    assert status == 202
    assert payload["status"] == "running"
    assert captured["model_name"] == "metrics_component_hybrid"

    captured.clear()
    status, payload = dash.handle_dashboard_api("POST", "/api/refresh", {"model": "default"})
    assert status == 202
    from models.selection import default_model_name
    assert captured["model_name"] == default_model_name()


def test_handle_dashboard_api_champion_reads_live_selection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from commands import dashboard as dash

    monkeypatch.setattr(dash, "get_default_model_name", lambda: "face_value_challenger")
    assert dash.handle_dashboard_api("GET", "/api/champion", None) == (200, {"champion": "face_value_challenger"})
    js = (Path(__file__).resolve().parents[1] / "dashboard" / "app.js").read_text(encoding="utf-8")
    assert "/api/champion" in js
    assert "!primaryPicked) return \"default\"" in js


def test_explorer_reports_xmins_not_role() -> None:
    root = Path(__file__).resolve().parents[1]
    html = (root / "dashboard" / "index.html").read_text(encoding="utf-8")
    js = (root / "dashboard" / "explorer.js").read_text(encoding="utf-8")
    assert 'data-sort="role"' not in html
    assert ">xMins<" in html
    assert 'data-sort="role"' not in js
    assert "expected_role" not in js


@pytest.mark.usefixtures("unsealed_model_selection")
def test_should_project_on_open_when_processed_newer_than_json(tmp_path: Path) -> None:
    from commands.dashboard import should_project_on_open
    from models import get_default_model_name

    processed = tmp_path / "processed"
    processed.mkdir()
    json_path = tmp_path / "dashboard_data.json"
    for name in ("players.parquet", "player_performances.parquet", "fixtures.parquet"):
        (processed / name).write_bytes(b"p")
    assert should_project_on_open(processed, json_path) is True
    json_path.write_text(json.dumps({"meta": {"models": [get_default_model_name()]}}), encoding="utf-8")
    later = json_path.stat().st_mtime + 10
    for name in ("players.parquet", "player_performances.parquet", "fixtures.parquet"):
        os.utime(processed / name, (later, later))
    assert should_project_on_open(processed, json_path) is True
    even_later = later + 10
    os.utime(json_path, (even_later, even_later))
    assert should_project_on_open(processed, json_path) is False
    json_path.write_text(json.dumps({"meta": {"models": ["retired_champion"]}}), encoding="utf-8")
    os.utime(json_path, (even_later, even_later))
    assert should_project_on_open(processed, json_path) is True
    empty = tmp_path / "empty"
    empty.mkdir()
    assert should_project_on_open(empty, json_path) is False


def test_dashboard_main_projects_then_serves_without_ingest(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    from commands import dashboard as dash

    calls: list[str] = []
    monkeypatch.setattr(dash, "should_project_on_open", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(dash, "run_dashboard_export", lambda **_kwargs: calls.append("export"))
    monkeypatch.setattr(dash, "ingest_live_data", lambda *_args, **_kwargs: calls.append("ingest"))
    monkeypatch.setattr(dash, "start_server", lambda *_args, **_kwargs: calls.append("serve"))
    monkeypatch.setattr(sys, "argv", ["dashboard", "--no-browser"])
    dash.main()
    assert calls == ["export", "serve"]


def test_dashboard_dataset_includes_fixtures_availability_and_champion_trust(tmp_path: Path) -> None:
    processed_dir = tmp_path / "data" / "processed"
    processed_dir.mkdir(parents=True)
    pd.DataFrame([{
        "id": 10, "code": 101, "first_name": "Erling", "second_name": "Haaland",
        "web_name": "Haaland", "club_id": 1, "position_id": 4, "now_cost": 150,
        "status": "i", "chance_of_playing_next_round": 25, "news": "Knock",
        "total_points": 0, "minutes": 0, "starts": 0, "ict_index": "0",
        "influence": "0", "creativity": "0", "threat": "0",
        "expected_goals": "0", "expected_assists": "0", "selected_by_percent": 0,
    }]).to_parquet(processed_dir / "players.parquet")
    pd.DataFrame([
        {"id": 1, "name": "Manchester City", "short_name": "MCI"},
        {"id": 2, "name": "Arsenal", "short_name": "ARS"},
    ]).to_parquet(processed_dir / "clubs.parquet")
    pd.DataFrame([{"id": 1, "name": "Gameweek 1", "is_next": True, "finished": False}]).to_parquet(
        processed_dir / "gameweeks.parquet"
    )
    pd.DataFrame([{
        "id": 100, "gameweek_id": 1, "home_club_id": 1, "away_club_id": 2,
        "team_h_difficulty": 3, "team_a_difficulty": 4, "kickoff_time": None,
    }]).to_parquet(processed_dir / "fixtures.parquet")
    predictions = pd.DataFrame([{
        "player_id": 10, "gameweek_id": 1, "projected_points": 8.0, "projected_minutes": 90.0,
        "xp_goals": 1.0, "xp_assists": 0.0, "xp_clean_sheet": 0.0, "xp_defcon": 0.0, "xp_bonus": 0.0,
        "p_dnp": 0.2,
    }])
    dataset = build_dashboard_dataset(processed_dir, predictions, target_gw=1, horizon=1)
    haaland = dataset["players"][0]
    gw1 = haaland["projections"]["gw1"]
    assert haaland["status"] == "i"
    assert haaland["news"] == "Knock"
    assert haaland["chance"] == 25
    assert gw1["opponent"] == "ARS"
    assert gw1["is_home"] is True
    assert gw1["difficulty"] == 2.75
    assert "ARS (H)" in gw1["fixture_label"]
    assert gw1["p_appear"] == 0.8
    assert dataset["meta"]["champion_trust"]["champion"]
    assert dataset["meta"]["transfer_plan_available_chips"]
    assert "transfer_plan" not in dataset


def test_handle_dashboard_api_strategy_solve(monkeypatch: pytest.MonkeyPatch) -> None:
    from commands import dashboard as dash

    captured = {}

    def fake_start_strategy(*, options: dict[str, Any], target_gw: int = 1) -> tuple[int, dict[str, Any]]:
        captured["options"] = options
        captured["target_gw"] = target_gw
        return 202, {"status": "running", "detail": "Starting Strategy Solve…"}

    monkeypatch.setattr(dash, "start_strategy_solve", fake_start_strategy)

    # GET
    status, payload = dash.handle_dashboard_api("GET", "/api/strategy-solve")
    assert status == 200
    assert "status" in payload

    # POST
    status, payload = dash.handle_dashboard_api(
        "POST", "/api/strategy-solve", {"target_gw": 2, "locked": "10,15", "decay_base": 0.82}
    )
    assert status == 202
    assert captured["target_gw"] == 2
    assert captured["options"]["locked"] == "10,15"


def test_strategy_solve_keeps_explicit_champion_when_provisional_is_active(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from commands import dashboard as dash
    from models.selection import ModelSelection, save_model_selection

    champion, provisional = "linear_baseline", "component_baseline"
    config_path = tmp_path / "model_selection.json"
    save_model_selection(ModelSelection(champion, (provisional,), provisional_active=provisional), config_path)
    monkeypatch.setattr("models.selection.DEFAULT_CONFIG_PATH", config_path)
    monkeypatch.setattr(dash, "resolve_operational_processed_dir", lambda _root: tmp_path)
    monkeypatch.setattr(dash, "load_settings", dict)
    monkeypatch.setattr(dash, "execute_transfer_plan", lambda options, **_: {"model": options["datasource"]})
    monkeypatch.setattr(dash, "_strategy_state", {})

    for options, expected in (({}, provisional), ({"datasource": champion}, champion), ({"datasource": "champion"}, champion)):
        dash.run_strategy_solve_job(options=options)
        assert dash.strategy_solve_status()["payload"] == {"model": expected}


def test_handle_dashboard_api_research_and_methodology() -> None:
    from commands import dashboard as dash

    # GET research topics
    status, payload = dash.handle_dashboard_api("GET", "/api/research/topics")
    assert status == 200
    assert "topics" in payload
    assert len(payload["topics"]) > 0
    assert any(t["slug"] == "ml-adaptive-champion" for t in payload["topics"])

    # GET research topic detail
    status, payload = dash.handle_dashboard_api(
        "GET", "/api/research/topic", query_string="slug=ml-adaptive-champion"
    )
    assert status == 200
    assert payload["slug"] == "ml-adaptive-champion"
    assert "content" in payload
    assert "companions" in payload

    # GET methodology
    status, payload = dash.handle_dashboard_api("GET", "/api/methodology")
    assert status == 200
    assert payload["champion"]
    assert len(payload["pipeline_layers"]) == 4


def test_handle_dashboard_api_user_plans(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from commands import dashboard as dash

    test_file = tmp_path / "user_plans.json"
    monkeypatch.setattr(dash, "USER_PLANS_PATH", test_file)

    # 1. GET when file does not exist -> initializes default plans
    status, payload = dash.handle_dashboard_api("GET", "/api/user-plans")
    assert status == 200
    assert "plans" in payload
    assert len(payload["plans"]) >= 1
    assert payload["plans"][0]["id"] == "plan-primary"
    assert test_file.exists()

    # 2. POST to update user plans
    updated = {
        "plans": [
            {
                "id": "plan-custom",
                "name": "Custom Test Plan",
                "startGameweek": 6,
                "horizonGameweeks": 4,
                "nodes": {},
            }
        ],
        "activePlanId": "plan-custom",
    }
    status, post_res = dash.handle_dashboard_api("POST", "/api/user-plans", updated)
    assert status == 200
    assert post_res.get("status") == "ok"

    # 3. GET should now return updated
    status, get_res = dash.handle_dashboard_api("GET", "/api/user-plans")
    assert status == 200
    assert get_res["activePlanId"] == "plan-custom"
    assert get_res["plans"][0]["name"] == "Custom Test Plan"


def test_handle_dashboard_api_solve(monkeypatch: pytest.MonkeyPatch) -> None:
    from commands import dashboard as dash

    captured: dict[str, Any] = {}

    def fake_start_branch(*, options: dict[str, Any], parent_node_id: str, target_gw: int = 1) -> tuple[int, dict[str, Any]]:
        captured["options"] = options
        captured["parent_node_id"] = parent_node_id
        captured["target_gw"] = target_gw
        return 202, {"status": "running", "detail": "Optimizing branch with Highs MILP…"}

    monkeypatch.setattr(dash, "start_branch_solve", fake_start_branch)

    # 1. GET /api/solve
    status, payload = dash.handle_dashboard_api("GET", "/api/solve")
    assert status == 200
    assert "status" in payload

    # 2. POST /api/solve
    body = {
        "parentNodeId": "node-root",
        "target_gw": 6,
        "preset": "safe",
        "horizon": 4,
    }
    status, post_res = dash.handle_dashboard_api("POST", "/api/solve", body)
    assert status == 202
    assert post_res["status"] == "running"
    assert captured["parent_node_id"] == "node-root"
    assert captured["target_gw"] == 6
    assert captured["options"]["preset"] == "safe"


def test_build_branch_nodes_from_plan_key_mapping():
    from commands import dashboard as dash

    plan = {
        "meta": {"hit_cost": 4.0},
        "weeks": [
            {
                "gw": 6,
                "xp": 58.5,
                "hits": 1,
                "itb": 1.2,
                "ft": 1,
                "chip": None,
                "buy": [{"id": 229, "name": "Tarkowski"}],
                "sell": [{"id": 31, "name": "Konsa"}],
                "lineup_ids": [109, 173, 277, 229, 453, 368, 40, 154, 12, 249, 411],
                "bench_ids": [496, 464, 8, 113],
                "captain_id": 411,
                "vice_id": 12,
            },
            {
                "gw": 7,
                "xp": 62.0,
                "hits": 0,
                "itb": 0.5,
                "ft": 1,
                "chip": "WC",
                "buy": [],
                "sell": [],
                "lineup_ids": [109, 173, 277, 229, 453, 368, 40, 154, 12, 249, 411],
                "bench_ids": [496, 464, 8, 113],
                "captain_id": 12,
                "vice_id": 411,
            },
        ],
    }

    branch = dash._build_branch_nodes_from_plan(plan, "node-root", target_gw=6)
    assert branch["parentNodeId"] == "node-root"
    nodes = branch["nodes"]
    assert len(nodes) == 2

    gw6_node = nodes[branch["rootChildId"]]
    assert gw6_node["gameweek"] == 6
    assert len(gw6_node["lineup"]["slots"]) == 15
    assert gw6_node["lineup"]["slots"]["1"] == 109
    assert gw6_node["lineup"]["slots"]["11"] == 411
    # Captain (411) should be mapped to slot 11
    assert gw6_node["lineup"]["captainSlot"] == 11
    # Vice (12) should be mapped to slot 9
    assert gw6_node["lineup"]["viceCaptainSlot"] == 9

    # Transfers
    assert len(gw6_node["transfers"]) == 1
    tr = gw6_node["transfers"][0]
    assert tr["playerInId"] == 229
    assert tr["playerInName"] == "Tarkowski"
    assert tr["playerOutId"] == 31
    assert tr["playerOutName"] == "Konsa"

    # Evaluation
    assert gw6_node["evaluation"]["bankRemaining"] == 1.2
    assert gw6_node["evaluation"]["hitsTaken"] == 1
    assert gw6_node["evaluation"]["netPoints"] == 58.5 - 4.0
    assert gw6_node["evaluation"]["freeTransfersNext"] == 1

    # GW7 node links
    gw7_node_id = gw6_node["childIds"][0]
    gw7_node = nodes[gw7_node_id]
    assert gw7_node["gameweek"] == 7
    assert gw7_node["chip"] == "WC"
    assert gw7_node["evaluation"]["bankRemaining"] == 0.5
    assert gw7_node["lineup"]["captainSlot"] == 9
    assert gw7_node["lineup"]["viceCaptainSlot"] == 11


def test_build_my_data_from_parent_state():
    from commands.solve import build_my_data_from_parent_state

    parent_state = {
        "lineup": {
            "slots": {
                "1": 109, "2": 173, "3": 277, "4": 229, "5": 453,
                "6": 368, "7": 40, "8": 154, "9": 12, "10": 249,
                "11": 411, "12": 496, "13": 464, "14": 8, "15": 113,
            }
        },
        "evaluation": {
            "bankRemaining": 1.5,
            "freeTransfersNext": 3,
        },
    }

    processed_dir = Path(__file__).resolve().parents[1] / "data" / "processed"
    my_data = build_my_data_from_parent_state(parent_state, processed_dir)

    assert my_data["transfers"]["bank"] == 15
    assert my_data["transfers"]["limit"] == 3
    assert len(my_data["picks"]) == 15
    element_ids = [p["element"] for p in my_data["picks"]]
    assert 411 in element_ids
    assert 229 in element_ids
    assert 249 in element_ids


def test_deterministic_evaluation_metrics_and_dynamic_baseline():
    from commands.dashboard import _build_branch_nodes_from_plan, _generate_default_user_plans

    # 1. Verify _build_branch_nodes_from_plan sets pointsVariance to 0.0 (no arbitrary 10 + i * 0.8)
    plan = {
        "meta": {"hit_cost": 4.0},
        "weeks": [
            {
                "gw": 6,
                "xp": 55.4,
                "hits": 0,
                "itb": 1.2,
                "ft": 1,
                "lineup_ids": [10, 20, 30],
                "bench_ids": [40],
            }
        ],
    }
    nodes_data = _build_branch_nodes_from_plan(plan, "parent-1", 6)
    node = list(nodes_data["nodes"].values())[0]
    assert node["evaluation"]["pointsVariance"] == 0.0
    assert node["evaluation"]["expectedPoints"] == 55.4

    # 2. Verify _generate_default_user_plans computes dynamic expectedPoints and pointsVariance == 0.0
    default_payload = _generate_default_user_plans()
    assert "plans" in default_payload
    plan0 = default_payload["plans"][0]
    for n in plan0["nodes"].values():
        assert n["evaluation"]["pointsVariance"] == 0.0
        # Check that nodes are not hardcoded to the old fictional 58.5 / 61.2 / 59.8
        if n["id"] == f"node-gw{n['gameweek']}-1" and n["evaluation"]["expectedPoints"] > 0:
            assert n["evaluation"]["expectedPoints"] != 58.5


def test_run_branch_solve_job_3_arms(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from commands import dashboard as dash

    solved_arms: list[dict] = []

    def fake_execute(options: dict, **kwargs: object) -> dict:
        solved_arms.append(dict(options))
        return {
            "meta": {"hit_cost": 4.0},
            "weeks": [
                {
                    "gw": 6,
                    "xp": 50.0,
                    "hits": 0,
                    "itb": 0.5,
                    "ft": 1,
                    "lineup_ids": [10],
                    "bench_ids": [],
                }
            ],
        }

    monkeypatch.setattr(dash, "execute_transfer_plan", fake_execute)
    monkeypatch.setattr(dash, "resolve_operational_processed_dir", lambda _root: tmp_path)
    pd.DataFrame([{"id": 10, "status": "a"}]).to_parquet(tmp_path / "players.parquet")
    pd.DataFrame([{"player_id": 10, "gameweek_id": 1, "minutes": 90, "starts": 1}]).to_parquet(tmp_path / "player_performances.parquet")
    pd.DataFrame([{"player_id": 10, "is_captain": True, "lineup_index": 11}]).to_parquet(tmp_path / "user_picks.parquet")
    pd.DataFrame([{"free_transfers": 1, "bank": 0.0}]).to_parquet(tmp_path / "user_state.parquet")

    dash.run_branch_solve_job(
        options={"solve_3_arms": True},
        parent_node_id="parent-node",
        target_gw=6,
    )

    state = dash.solve_status()
    assert state["status"] == "ok"
    assert len(solved_arms) == 3
    branch = state["payload"]["branch"]
    assert len(branch["rootChildIds"]) == 3
    assert len(branch["nodes"]) == 3
    titles = [n["title"] for n in branch["nodes"].values()]
    assert any("Strategic" in t for t in titles)
    assert any("Unconstrained" in t for t in titles)
    assert any("No Hit" in t for t in titles)


def test_default_user_plans_full_horizon_straight_chain() -> None:
    from commands.dashboard import _generate_default_user_plans

    payload = _generate_default_user_plans()
    assert len(payload["plans"]) == 1
    plan = payload["plans"][0]
    horizon = plan["horizonGameweeks"]
    assert horizon == 5

    nodes = plan["nodes"]
    root = nodes["node-root"]
    assert root["title"] == "Current Squad"
    assert len(root["childIds"]) == 1

    # Verify straight-line sequence across full horizon
    curr_id = root["childIds"][0]
    chain = []
    while curr_id:
        node = nodes[curr_id]
        chain.append(node)
        assert "solverRecommendation" in node
        assert node["isCustom"] is False
        if node["childIds"]:
            assert len(node["childIds"]) == 1
            curr_id = node["childIds"][0]
        else:
            break

    assert len(chain) == horizon
    assert [n["gameweek"] for n in chain] == list(range(plan["startGameweek"], plan["startGameweek"] + horizon))


def test_build_branch_nodes_stores_solver_recommendation() -> None:
    from commands.dashboard import _build_branch_nodes_from_plan

    plan = {
        "meta": {"hit_cost": 4.0},
        "weeks": [
            {
                "gw": 6,
                "xp": 62.5,
                "hits": 0,
                "itb": 1.2,
                "ft": 2,
                "lineup_ids": [10, 20],
                "bench_ids": [30],
                "buy": [{"id": 20, "name": "Saka"}],
                "sell": [{"id": 15, "name": "Palmer"}],
            }
        ],
    }

    branch = _build_branch_nodes_from_plan(plan, "node-root", target_gw=6, arm_label="Optimal")
    node = list(branch["nodes"].values())[0]
    assert node["isCustom"] is False
    assert node["solverRecommendation"] is not None
    assert node["solverRecommendation"]["lineup"]["slots"]["1"] == 10
    assert node["solverRecommendation"]["lineup"]["slots"]["2"] == 20
    assert len(node["solverRecommendation"]["transfers"]) == 1
    assert node["solverRecommendation"]["transfers"][0]["playerInName"] == "Saka"


@pytest.mark.parametrize(
    ("model_name", "expected_primary"),
    [(None, "component_baseline"), ("champion", "linear_baseline"), ("component_baseline", "component_baseline")],
)
def test_build_dashboard_dataset_surfaces_dual_tier_meta_and_side_by_side_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, model_name: str | None, expected_primary: str
) -> None:
    from backtesting.portable_evidence import VerificationScorecard, write_scorecard
    from commands import export_dashboard
    from models.planner_selection import RemoteFreshnessResult
    from models.selection import ModelSelection, save_model_selection

    processed = tmp_path / "data" / "processed"
    processed.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "id": 10, "code": 101, "first_name": "Erling", "second_name": "Haaland",
                "web_name": "Haaland", "club_id": 1, "position_id": 4, "now_cost": 150,
                "status": "a", "chance_of_playing_next_round": 100, "news": "",
                "total_points": 0, "minutes": 0, "starts": 0, "ict_index": "0",
                "influence": "0", "creativity": "0", "threat": "0",
                "expected_goals": "0", "expected_assists": "0", "selected_by_percent": 30.0,
            }
        ]
    ).to_parquet(processed / "players.parquet")
    pd.DataFrame(
        [
            {
                "id": 1,
                "name": "Manchester City",
                "short_name": "MCI",
                "strength": 4,
                "strength_overall_home": 1300,
                "strength_overall_away": 1300,
                "strength_attack_home": 1300,
                "strength_attack_away": 1300,
                "strength_defence_home": 1300,
                "strength_defence_away": 1300,
            }
        ]
    ).to_parquet(processed / "clubs.parquet")
    pd.DataFrame(
        [
            {"id": 1, "name": "Gameweek 1", "is_next": False, "finished": True, "data_checked": True},
            {"id": 2, "name": "Gameweek 2", "is_next": True, "finished": False, "data_checked": False},
        ]
    ).to_parquet(processed / "gameweeks.parquet")
    pd.DataFrame(
        [
            {"id": 100, "gameweek_id": 1, "home_club_id": 1, "away_club_id": 1, "team_h_difficulty": 3, "team_a_difficulty": 3, "kickoff_time": None, "finished": True},
            {"id": 101, "gameweek_id": 2, "home_club_id": 1, "away_club_id": 1, "team_h_difficulty": 3, "team_a_difficulty": 3, "kickoff_time": None, "finished": False},
        ]
    ).to_parquet(processed / "fixtures.parquet")
    pd.DataFrame(columns=["player_id", "fixture_id", "gameweek_id", "minutes", "total_points"]).to_parquet(processed / "player_performances.parquet")

    sel_path = tmp_path / "config" / "model_selection.json"
    save_model_selection(
        ModelSelection(
            champion="linear_baseline",
            candidates=("component_baseline",),
            provisional_active="component_baseline",
            podium_frozen_season="2026-27",
            podium_sealed=True,
        ),
        sel_path,
    )
    ev_dir = tmp_path / "data" / "reports" / "validation_evidence" / "2026-27"
    write_scorecard(
        ev_dir,
        VerificationScorecard(
            season="2026-27",
            checkpoint_gw=1,
            slate_id="slate-2026-27",
            slate_sealed=True,
            confirmed_champion="linear_baseline",
            podium_order=("component_baseline",),
            provisional_active="component_baseline",
            serving_model_closure_hash="a" * 64,
            model_runtime_bindings={},
            evaluator_code_hash="b" * 64,
            producer_git_sha="c" * 40,
            settled_through_gw=1,
            gap_status="complete",
            first_blocked_gw=None,
            reason_codes=(),
            cumulative_net_points={"linear_baseline": 70.0, "component_baseline": 85.0},
            weekly_leader="component_baseline",
            active_exclusions=(),
            generated_at="2026-11-20T12:00:00+00:00",
        ),
    )
    monkeypatch.setattr("models.selection.DEFAULT_CONFIG_PATH", sel_path)
    monkeypatch.setattr(export_dashboard, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("models.planner_selection.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(export_dashboard, "resolve_operational_processed_dir", lambda _root: processed)
    monkeypatch.setattr(
        export_dashboard,
        "check_remote_main_freshness",
        lambda *_a, **_kw: RemoteFreshnessResult(
            status="verified_current",
            local_champion="linear_baseline",
            local_candidates=("component_baseline",),
            local_podium_sealed=True,
            local_podium_frozen_season="2026-27",
        ),
    )
    monkeypatch.setattr("models.planner_selection.sync_validation_evidence_readonly", lambda *_a, **_kw: False)

    class _StubModel:
        def __init__(self, pts: float) -> None:
            self._pts = pts

        def fit(self, _hist: pd.DataFrame) -> None:
            return None

        def predict(self, df_feat: pd.DataFrame, _horizon: int) -> pd.DataFrame:
            return pd.DataFrame(
                [
                    {
                        "player_id": int(r["player_id"]),
                        "gameweek_id": int(r["gameweek_id"]),
                        "projected_points": self._pts,
                        "projected_minutes": 90.0,
                        "xp_goals": 1.0,
                        "xp_assists": 0.0,
                        "xp_clean_sheet": 0.0,
                        "xp_defcon": 0.0,
                        "xp_bonus": 0.0,
                    }
                    for _, r in df_feat.iterrows()
                ]
            )

    monkeypatch.setattr(
        export_dashboard,
        "get_model",
        lambda name: _StubModel(9.0 if name == "component_baseline" else 7.0),
    )

    out_json = export_dashboard.run_dashboard_export(model_name=model_name, horizon=1, target_gw=2, config_path=sel_path)
    exported = json.loads(out_json.read_text(encoding="utf-8"))
    assert exported["meta"]["models"] == ["linear_baseline", "component_baseline"]
    assert exported["meta"]["default_model"] == expected_primary
    assert exported["meta"]["primary_model_explicit"] is (model_name is not None)
    assert exported["meta"]["confirmed_champion"] == "linear_baseline"
    assert exported["meta"]["provisional_active"] == "component_baseline"
    assert exported["meta"]["active_transfer_plan_model"] == "component_baseline"
    assert exported["meta"]["dual_tier_active"] is True
    assert exported["meta"]["champion_trust"]["provisional_active"] == "component_baseline"
    assert (tmp_path / "data" / "component_baseline.csv").is_file()
    assert (tmp_path / "data" / "linear_baseline.csv").is_file()


def test_should_project_on_open_and_refresh_require_both_dual_tier_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os
    from commands import dashboard as dash
    from models.selection import ModelSelection, save_model_selection

    sel_path = tmp_path / "model_selection.json"
    save_model_selection(
        ModelSelection(
            champion="def_xg_shrink_challenger",
            candidates=("adaptive_causal_challenger",),
            provisional_active="adaptive_causal_challenger",
            podium_frozen_season="2026-27",
            podium_sealed=True,
        ),
        sel_path,
    )
    monkeypatch.setattr("models.selection.DEFAULT_CONFIG_PATH", sel_path)

    processed = tmp_path / "processed"
    processed.mkdir()
    (processed / "players.parquet").write_bytes(b"p")
    json_path = tmp_path / "dashboard_data.json"
    json_path.write_text(json.dumps({"meta": {"models": ["def_xg_shrink_challenger"]}}), encoding="utf-8")
    later = json_path.stat().st_mtime + 10
    os.utime(json_path, (later, later))
    assert dash.should_project_on_open(processed, json_path) is True

    json_path.write_text(
        json.dumps({"meta": {"models": ["adaptive_causal_challenger", "def_xg_shrink_challenger"]}}),
        encoding="utf-8",
    )
    os.utime(json_path, (later + 10, later + 10))
    assert dash.should_project_on_open(processed, json_path) is False

    captured: dict[str, object] = {}
    monkeypatch.setattr(dash, "start_refresh", lambda **kw: (captured.update(kw) or (202, {"status": "running"})))
    status, _ = dash.handle_dashboard_api("POST", "/api/refresh", {"model": "default"})
    assert status == 202
    assert captured["model_name"] is None

    tp_captured: dict[str, object] = {}
    monkeypatch.setattr(dash, "start_transfer_plan", lambda **kw: (tp_captured.update(kw) or (202, {"status": "running"})))
    tp_status, _ = dash.handle_dashboard_api("POST", "/api/transfer-plan", {"horizon": 6, "model": "champion"})
    assert tp_status == 202
    assert tp_captured["datasource"] == "def_xg_shrink_challenger"


def test_build_branch_nodes_from_plan_prefers_ft_after_for_free_transfers_next() -> None:
    from commands.dashboard import _build_branch_nodes_from_plan

    payload = _build_branch_nodes_from_plan(
        {
            "weeks": [
                {"gw": 6, "ft": 2, "ft_after": 3, "itb": 0.5, "xp": 50.0, "hits": 0, "lineup_ids": [1]},
                {"gw": 7, "ft": 3, "itb": 0.5, "xp": 52.0, "hits": 0, "lineup_ids": [1]},
            ]
        },
        parent_node_id="root",
        arm_label="Strategic",
        target_gw=6,
    )
    nodes = list(payload["nodes"].values())
    assert nodes[0]["evaluation"]["freeTransfersNext"] == 3
    assert nodes[1]["evaluation"]["freeTransfersNext"] == 3


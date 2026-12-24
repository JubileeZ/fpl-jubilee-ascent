import json
from pathlib import Path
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


@pytest.mark.usefixtures("unsealed_model_selection")
def test_projection_model_names_defaults_to_champion_not_slate() -> None:
    from models.selection import default_model_name, projection_model_names

    assert projection_model_names(None, None) == [default_model_name()]
    assert projection_model_names("linear_baseline", None) == ["linear_baseline"]
    assert projection_model_names(None, ["a", "b"]) == ["a", "b"]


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


def test_build_my_data_from_parent_state(tmp_path: Path) -> None:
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

    slot_ids = list(parent_state["lineup"]["slots"].values())
    positions = [1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 1, 2, 3, 4]
    pd.DataFrame({"id": slot_ids, "position_id": positions, "now_cost": [50] * len(slot_ids)}).to_parquet(
        tmp_path / "players.parquet", index=False
    )
    my_data = build_my_data_from_parent_state(parent_state, tmp_path)

    assert my_data["transfers"]["bank"] == 15
    assert my_data["transfers"]["limit"] == 3
    assert len(my_data["picks"]) == 15
    element_ids = [p["element"] for p in my_data["picks"]]
    assert 411 in element_ids
    assert 229 in element_ids
    assert 249 in element_ids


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

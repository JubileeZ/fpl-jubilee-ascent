"""Transfer Plan scenario execution."""

from pathlib import Path

import pandas as pd
import pytest

from commands.transfer_plan_scenarios import UserSquadRequired, execute_transfer_plan_scenarios
from solver.scenarios import ARM_CONSERVATIVE, ARM_NO_HIT, ARM_OPTIMAL


def _squad(processed_dir: Path) -> None:
    processed_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([{
        "id": 10, "code": 101, "first_name": "Erling", "second_name": "Haaland",
        "web_name": "Haaland", "club_id": 1, "position_id": 4, "now_cost": 150,
        "status": "a", "chance_of_playing_next_round": 100, "news": "",
        "total_points": 0, "minutes": 0, "starts": 0, "ict_index": "0",
        "influence": "0", "creativity": "0", "threat": "0",
        "expected_goals": "0", "expected_assists": "0", "selected_by_percent": 0,
    }]).to_parquet(processed_dir / "players.parquet")
    pd.DataFrame([
        {"entry_id": 1, "gameweek_id": 1, "player_id": 10, "lineup_index": 11,
         "multiplier": 1, "is_captain": True, "is_vice_captain": False,
         "purchase_price": 145, "selling_price": 146},
    ]).to_parquet(processed_dir / "user_picks.parquet")
    pd.DataFrame([
        {"entry_id": 1, "bank": 5, "value": 1000, "free_transfers": 0, "active_chip": None},
    ]).to_parquet(processed_dir / "user_state.parquet")


def test_execute_scenarios_requires_user_squad(tmp_path: Path) -> None:
    processed = tmp_path / "processed"
    processed.mkdir()
    with pytest.raises(UserSquadRequired):
        execute_transfer_plan_scenarios(
            processed_dir=processed,
            target_gw=5,
            horizon=1,
            dataset={"players": []},
            scenarios_path=tmp_path / "scenarios.json",
            solution_path=tmp_path / "solution.json",
        )


def test_execute_scenarios_ranks_feasible_arms(tmp_path: Path) -> None:
    processed = tmp_path / "processed"
    _squad(processed)
    dataset = {
        "players": [{
            "id": 10,
            "pos": "F",
            "pos_id": 4,
            "projections": {"gw5": {"total_xp": 8.0, "xmins": 90.0, "p_appear": 1.0}},
        }]
    }

    def fake_execute(options: dict, **kwargs: object) -> dict:
        hits = 0 if int(options.get("weekly_hit_limit", 1)) == 0 else 1
        return {
            "meta": {"solver_objective": 10.0 if hits else 9.0, "next_gw": 5, "horizon": 1},
            "weeks": [{
                "gw": 5,
                "lineup_ids": [10],
                "bench_ids": [],
                "captain_id": 10,
                "vice_id": 10,
                "hits": hits,
                "chip": None,
            }],
        }

    payload = execute_transfer_plan_scenarios(
        processed_dir=processed,
        target_gw=5,
        horizon=1,
        dataset=dataset,
        execute_plan=fake_execute,
        scenarios_path=tmp_path / "scenarios.json",
        solution_path=tmp_path / "solution.json",
    )
    ids = [row["id"] for row in payload["scenarios"]]
    assert ARM_OPTIMAL in ids and ARM_NO_HIT in ids and ARM_CONSERVATIVE in ids
    assert "roll" not in ids and "one_ft" not in ids
    assert len(ids) == 3
    assert payload["scenarios"][0]["rank"] == 1
    assert (tmp_path / "scenarios.json").exists()
    assert (tmp_path / "solution.json").exists()


def test_execute_scenarios_rejects_spent_booked_chip(tmp_path: Path) -> None:
    processed = tmp_path / "processed"
    _squad(processed)
    pd.DataFrame([
        {"chip": "wildcard", "status": "played", "chip_set": 1},
        {"chip": "bboost", "status": "available", "chip_set": 1},
        {"chip": "freehit", "status": "available", "chip_set": 1},
        {"chip": "3xc", "status": "available", "chip_set": 1},
    ]).to_parquet(processed / "user_chips.parquet")
    with pytest.raises(ValueError, match="not an Available Chip"):
        execute_transfer_plan_scenarios(
            processed_dir=processed,
            target_gw=5,
            horizon=1,
            dataset={"players": []},
            booked_chips={"use_wc": [5], "use_bb": [], "use_fh": [], "use_tc": []},
            execute_plan=lambda *_a, **_k: {"meta": {}, "weeks": []},
            scenarios_path=tmp_path / "scenarios.json",
            solution_path=tmp_path / "solution.json",
        )

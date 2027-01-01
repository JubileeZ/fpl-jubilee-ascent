"""Dream Team budget, solver options, execute, and dashboard API (ADR 0028)."""

from __future__ import annotations

from pathlib import Path

from unittest.mock import patch

import pandas as pd

from commands.dream_team import (
    GREENFIELD_BUDGET_M,
    dream_team_bank_tenths,
    dream_team_budget_m,
    dream_team_my_data,
    dream_team_options,
    execute_dream_team,
)


def _write_squad(processed_dir: Path) -> None:
    processed_dir.mkdir(parents=True, exist_ok=True)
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


def test_dream_team_budget_is_itb_plus_selling_prices(tmp_path: Path) -> None:
    processed_dir = tmp_path / "processed"
    _write_squad(processed_dir)
    assert dream_team_budget_m(processed_dir) == 23.1
    assert dream_team_bank_tenths(processed_dir) == 231


def test_dream_team_budget_is_100_without_user_squad(tmp_path: Path) -> None:
    processed_dir = tmp_path / "processed"
    processed_dir.mkdir()
    assert dream_team_budget_m(processed_dir) == GREENFIELD_BUDGET_M
    assert dream_team_bank_tenths(processed_dir) == 1000


def test_dream_team_options_are_frozen_unconstrained_rebuild() -> None:
    options = dream_team_options("calibrated_matchup_hybrid", target_gw=3, horizon=5)
    assert options["datasource"] == "calibrated_matchup_hybrid"
    assert options["horizon"] == 5
    assert options["xmin_lb"] == 0
    assert options["keep_top_ev_percent"] == 100
    assert options["preseason"] is False
    assert options["no_trs_except_wc"] is True
    assert options["use_wc"] == [3]
    assert options["use_bb"] == []
    assert options["use_fh"] == []
    assert options["use_tc"] == []
    assert options["keep"] == []
    assert options["banned"] == []
    assert options["locked"] == []
    assert options["force_keep_gws"] == []
    assert options["force_ban_gws"] == []
    assert options["enabled_chip_windows"] == []
    assert options["chip_limits"]["wc"] == 1
    assert options["secs"] == 90
    assert options["gap"] == 0
    assert options["parallel"] == "off"
    assert options["threads"] == 1
    assert options["random_seed"] == 0


def test_dream_team_my_data_is_empty_picks_with_current_bank(tmp_path: Path) -> None:
    processed_dir = tmp_path / "processed"
    _write_squad(processed_dir)
    my_data = dream_team_my_data(processed_dir)
    assert my_data["picks"] == []
    assert my_data["chips"] == []
    assert my_data["transfers"]["bank"] == 231
    assert my_data["transfers"]["limit"] is None
    assert my_data["transfers"]["made"] == 0


def _mock_solution(player_ids: list[int], leftover: float) -> dict:
    rows = [
        {
            "id": pid, "week": 1, "name": f"P{pid}", "pos": "MID", "type": 3, "team": "MCI",
            "squad": 1, "lineup": 1 if i < 11 else 0, "bench": -1 if i < 11 else i - 11,
            "captain": 1 if i == 0 else 0, "vicecaptain": 1 if i == 1 else 0,
            "transfer_in": 1, "transfer_out": 0, "chip": "WC", "ft": 1, "transfer_count": 15,
            "xp_cont": 5.0, "xP": 5.0,
        }
        for i, pid in enumerate(player_ids)
    ]
    return {
        "picks": pd.DataFrame(rows),
        "total_xp": 50.0,
        "score": 48.0,
        "statistics": {1: {"itb": leftover, "ft": 1, "pt": 0, "nt": 15, "xP": 50.0, "obj": 48.0, "chip": "WC"}},
        "summary": "dream",
    }


def test_execute_dream_team_returns_week1_ids_and_skips_dashboard_json(tmp_path: Path) -> None:
    processed_dir = tmp_path / "processed"
    _write_squad(processed_dir)
    ids = list(range(1, 16))
    json_path = tmp_path / "data" / "dashboard_data.json"
    json_path.parent.mkdir(parents=True, exist_ok=True)
    with patch("commands.dream_team.pad_solver_csv_horizon"), patch(
        "commands.dream_team.prep_data", return_value={}
    ), patch(
        "commands.dream_team.solve_multi_period_fpl",
        return_value=[_mock_solution(ids, 0.4)],
    ):
        result = execute_dream_team(
            processed_dir,
            model_name="calibrated_matchup_hybrid",
            target_gw=1,
            horizon=5,
        )
    assert result["player_ids"] == ids
    assert result["budget"] == 23.1
    assert result["leftover"] == 0.4
    assert result["model"] == "calibrated_matchup_hybrid"
    assert result["horizon_start"] == 1
    assert result["horizon"] == 5
    assert not json_path.exists()


def test_highs_honours_parallel_and_threads_options() -> None:
    src = Path("solver/solver.py").read_text(encoding="utf-8")
    assert 'options.get("parallel", "on")' in src
    assert 'setOptionValue("threads"' in src


def test_execute_dream_team_with_explicit_budget_tier(tmp_path: Path) -> None:
    processed_dir = tmp_path / "processed"
    ids = list(range(1, 16))
    captured: dict = {}

    def _capture_prep(my_data: dict, options: dict) -> dict:
        captured["bank"] = my_data["transfers"]["bank"]
        return {}

    with patch("commands.dream_team.pad_solver_csv_horizon"), patch(
        "commands.dream_team.prep_data", side_effect=_capture_prep
    ), patch(
        "commands.dream_team.solve_multi_period_fpl",
        return_value=[_mock_solution(ids, 0.4)],
    ):
        result = execute_dream_team(
            processed_dir,
            model_name="glm_def_l10_sup_k8",
            target_gw=1,
            horizon=5,
            budget_m=104.0,
        )
    assert captured["bank"] == 1040
    assert result["budget"] == 104.0
    assert result["budget_key"] == "104"
    assert result["leftover"] == 0.4
    assert result["spent"] == 103.6


def test_execute_dream_team_uncapped_uses_nonbinding_solver_budget(tmp_path: Path) -> None:
    processed_dir = tmp_path / "processed"
    ids = list(range(1, 16))
    captured: dict = {}

    def _capture_prep(my_data: dict, options: dict) -> dict:
        captured["bank"] = my_data["transfers"]["bank"]
        return {}

    with patch("commands.dream_team.pad_solver_csv_horizon"), patch(
        "commands.dream_team.prep_data", side_effect=_capture_prep
    ), patch(
        "commands.dream_team.solve_multi_period_fpl",
        return_value=[_mock_solution(ids, 188.2)],
    ):
        result = execute_dream_team(
            processed_dir,
            model_name="glm_def_l10_sup_k8",
            target_gw=1,
            horizon=5,
            uncapped=True,
        )
    assert captured["bank"] == 3000
    assert result["budget"] is None
    assert result["budget_key"] == "uncapped"
    assert result["leftover"] is None
    assert result["spent"] == 111.8


def test_compute_dream_team_shards_cover_all_windows_and_budgets(tmp_path: Path) -> None:
    import json
    from dashboard_site.compute_dream_team import main as compute_main

    bundle = tmp_path / "dream-inputs.json"
    bundle.write_text(
        json.dumps({
            "model": "glm_def_l10_sup_k8",
            "dream_team_horizons": [[19, 20], [19, 19], [20, 20]],
            "dream_team_budgets": ["100", "102", "104", "106", "uncapped"],
            "bootstrap": {"elements": []},
            "fixtures": [],
            "projections_csv": "",
        }),
        encoding="utf-8",
    )
    seen: list[tuple[tuple[int, int], str]] = []

    def _fake_solve(bundle_path: Path, window: tuple[int, int], budget_key: str = "100") -> dict:
        seen.append((window, budget_key))
        return {
            "horizon_start": window[0],
            "horizon": window[1] - window[0] + 1,
            "budget_key": budget_key,
            "player_ids": list(range(1, 16)),
        }

    with patch("dashboard_site.compute_dream_team.solve_window", side_effect=_fake_solve):
        for part in range(4):
            dest = tmp_path / f"part-{part}.json"
            with patch("sys.argv", ["compute_dream_team", str(bundle), str(dest), "--part", str(part), "--workers", "1"]):
                compute_main()
            payload = json.loads(dest.read_text(encoding="utf-8"))
            assert payload["part"] == part

    expected = {
        (tuple(w), b)
        for w in [[19, 20], [19, 19], [20, 20]]
        for b in ["100", "102", "104", "106", "uncapped"]
    }
    assert len(seen) == len(expected)
    assert set(seen) == expected

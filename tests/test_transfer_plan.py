import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pandas as pd
import pytest

from commands.export_dashboard import load_transfer_plan, load_transfer_plan_document
from commands.solve import execute_transfer_plan, transfer_plan_options_for_dashboard
from projections.exporter import pad_solver_csv_horizon, solver_csv_covers_horizon, write_solver_projection_csvs
from solver.transfer_plan import serialize_transfer_plan, solver_objective_stop_note
from solver.utils import DEFAULT_PLANNING_HORIZON, load_settings


def _picks() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "id": 10, "week": 1, "name": "Haaland", "pos": "FWD", "type": 4, "team": "MCI",
                "squad": 1, "lineup": 1, "bench": -1, "captain": 1, "vicecaptain": 0,
                "transfer_in": 0, "transfer_out": 0, "chip": "BB", "ft": 1, "transfer_count": 0,
                "xp_cont": 8.0, "xP": 8.0,
            },
            {
                "id": 20, "week": 1, "name": "Salah", "pos": "MID", "type": 3, "team": "LIV",
                "squad": 1, "lineup": 0, "bench": 0, "captain": 0, "vicecaptain": 1,
                "transfer_in": 0, "transfer_out": 0, "chip": "BB", "ft": 1, "transfer_count": 0,
                "xp_cont": 0.0, "xP": 6.0,
            },
            {
                "id": 10, "week": 2, "name": "Haaland", "pos": "FWD", "type": 4, "team": "MCI",
                "squad": 0, "lineup": 0, "bench": -1, "captain": 0, "vicecaptain": 0,
                "transfer_in": 0, "transfer_out": 1, "chip": "", "ft": 1, "transfer_count": 1,
                "xp_cont": 0.0, "xP": 8.0,
            },
            {
                "id": 30, "week": 2, "name": "Watkins", "pos": "FWD", "type": 4, "team": "AVL",
                "squad": 1, "lineup": 1, "bench": -1, "captain": 1, "vicecaptain": 0,
                "transfer_in": 1, "transfer_out": 0, "chip": "", "ft": 1, "transfer_count": 1,
                "xp_cont": 7.0, "xP": 7.0,
            },
            {
                "id": 20, "week": 2, "name": "Salah", "pos": "MID", "type": 3, "team": "LIV",
                "squad": 1, "lineup": 0, "bench": 0, "captain": 0, "vicecaptain": 1,
                "transfer_in": 0, "transfer_out": 0, "chip": "", "ft": 1, "transfer_count": 1,
                "xp_cont": 0.0, "xP": 6.0,
            },
        ]
    )


def test_solver_objective_stop_note_hides_a_proven_plan() -> None:
    assert solver_objective_stop_note(0.0, target_gap=0.01, model_status="Optimal", time_limit_secs=1200) is None
    assert solver_objective_stop_note(1e-8, target_gap=0.01, model_status="Optimal", time_limit_secs=1200) is None


def test_solver_objective_stop_note_names_a_one_percent_stop() -> None:
    note = solver_objective_stop_note(0.008, target_gap=0.01, model_status="Optimal", time_limit_secs=1200)
    assert note == "Within 1% of the best Solver Objective."


def test_solver_objective_stop_note_names_the_clock_gap() -> None:
    note = solver_objective_stop_note(
        0.042, target_gap=0.01, model_status="Time limit reached", time_limit_secs=1200
    )
    assert note == "Stopped at 20 min, 4.2% from the best Solver Objective."


def test_serialize_transfer_plan_is_json_safe_and_lists_weekly_moves() -> None:
    solution = {
        "picks": _picks(),
        "total_xp": 15.0,
        "score": 14.2,
        "statistics": {
            1: {"itb": 0.5, "ft": 1, "pt": 0, "nt": 0, "xP": 8.0, "obj": 8.0, "chip": "BB"},
            2: {"itb": 1.0, "ft": 1, "pt": 0, "nt": 1, "xP": 7.0, "obj": 6.0, "chip": None},
        },
        "summary": "GW plan",
    }
    plan = serialize_transfer_plan(
        solution,
        champion="participation_state_hybrid",
        horizon=6,
        next_gw=1,
        decay_base=0.85,
        booked_chips={"use_bb": [1], "use_wc": [], "use_fh": [], "use_tc": []},
    )
    dumped = json.dumps(plan)
    loaded = json.loads(dumped)
    assert loaded["meta"]["champion"] == "participation_state_hybrid"
    assert loaded["meta"]["horizon"] == 6
    assert loaded["meta"]["next_gw"] == 1
    assert loaded["meta"]["decay_base"] == 0.85
    assert loaded["meta"]["solver_objective"] == 14.2
    assert loaded["meta"]["total_xp"] == 15.0
    assert loaded["meta"]["booked_chips"]["use_bb"] == [1]
    assert "solver_objective_note" not in loaded["meta"]
    assert loaded["weeks"][0]["gw"] == 1
    assert loaded["weeks"][0]["chip"] == "BB"
    assert loaded["weeks"][0]["ft_used"] == 0.0
    assert loaded["weeks"][0]["ft_after"] == 2.0
    assert loaded["weeks"][0]["xp"] == 8.0
    assert loaded["weeks"][0]["objective"] == 8.0
    assert loaded["weeks"][0]["squad_ids"] == [10, 20]
    assert loaded["weeks"][0]["lineup_ids"] == [10]
    assert loaded["weeks"][0]["bench_ids"] == [20]
    assert loaded["weeks"][0]["captain_id"] == 10
    assert loaded["weeks"][0]["vice_id"] == 20
    assert loaded["weeks"][0]["buy"] == []
    assert loaded["weeks"][0]["sell"] == []
    assert loaded["weeks"][1]["buy"] == [{"id": 30, "name": "Watkins"}]
    assert loaded["weeks"][1]["sell"] == [{"id": 10, "name": "Haaland"}]
    assert loaded["weeks"][1]["chip"] is None
    assert loaded["weeks"][1]["ft_used"] == 1.0
    assert loaded["weeks"][1]["ft_after"] == 1.0
    assert "model" not in dumped


def test_serialize_transfer_plan_prefers_explicit_ft_used_and_preserves_wc_fh_banks() -> None:
    df = pd.DataFrame([
        {
            "id": 10, "week": 1, "name": "Haaland", "pos": "FWD", "type": 4, "team": "MCI",
            "squad": 1, "lineup": 1, "bench": -1, "captain": 1, "vicecaptain": 0,
            "transfer_in": 0, "transfer_out": 0, "chip": "FH", "ft": 2, "transfer_count": 0,
            "xp_cont": 8.0, "xP": 8.0,
        },
        {
            "id": 10, "week": 2, "name": "Haaland", "pos": "FWD", "type": 4, "team": "MCI",
            "squad": 1, "lineup": 1, "bench": -1, "captain": 1, "vicecaptain": 0,
            "transfer_in": 1, "transfer_out": 0, "chip": "WC", "ft": 2, "transfer_count": 7,
            "xp_cont": 8.0, "xP": 8.0,
        },
    ])
    plan = serialize_transfer_plan(
        {
            "picks": df,
            "total_xp": 16.0,
            "score": 16.0,
            "statistics": {
                1: {"itb": 0.5, "ft": 2, "pt": 0, "nt": 0, "xP": 8.0, "obj": 8.0, "chip": "FH"},
                2: {"itb": 0.5, "ft": 2, "ft_used": 0, "ft_after": 2, "pt": 0, "nt": 7, "xP": 8.0, "obj": 8.0, "chip": "WC"},
            },
            "summary": "Chip weeks",
        },
        champion="def_xg_shrink_challenger",
        horizon=2,
        next_gw=1,
        decay_base=0.85,
    )
    assert plan["weeks"][0]["ft"] == 2.0
    assert plan["weeks"][0]["ft_used"] == 0.0
    assert plan["weeks"][0]["ft_after"] == 2.0
    assert plan["weeks"][1]["ft"] == 2.0
    assert plan["weeks"][1]["ft_used"] == 0.0
    assert plan["weeks"][1]["ft_after"] == 2.0
    assert plan["weeks"][1]["transfer_count"] == 7.0


def test_serialize_transfer_plan_records_an_unproven_solver_objective() -> None:
    solution = {
        "picks": _picks(),
        "total_xp": 15.0,
        "score": 14.2,
        "statistics": {},
        "summary": "GW plan",
        "solver_rel_gap": 0.008,
        "solver_gap_target": 0.01,
        "solver_model_status": "Optimal",
        "solver_time_limit_secs": 1200,
    }
    plan = serialize_transfer_plan(
        solution,
        champion="calibrated_matchup_hybrid",
        horizon=10,
        next_gw=5,
        decay_base=0.85,
    )
    assert plan["meta"]["solver_objective_note"] == "Within 1% of the best Solver Objective."


def test_serialize_transfer_plan_records_preflight_and_reviewed_base_model(tmp_path: Path) -> None:
    from models.planner_selection import PlannerSelectionPreflight

    preflight = PlannerSelectionPreflight(
        effective_model="adaptive_causal_challenger",
        selection_reason="verified_scorecard_leader",
        freshness_status="verified_current",
        comparable_scores={"def_xg_shrink_challenger": 820.0, "adaptive_causal_challenger": 835.0},
        eligible_models=("def_xg_shrink_challenger", "adaptive_causal_challenger"),
        excluded_models=(),
        latest_settled_gw=15,
        verified_prefix_end_gw=15,
        scorecard_hash="a" * 64,
        fallback_reason=None,
        override_applied=False,
        pinned_for_rerun=True,
        slate_id="slate-2026-27",
        confirmed_champion="def_xg_shrink_challenger",
    )
    plan = serialize_transfer_plan(
        {"picks": _picks(), "total_xp": 15.0, "score": 14.2, "statistics": {}, "summary": "GW plan"},
        champion="adaptive_causal_challenger_external_xmins",
        horizon=6,
        next_gw=16,
        decay_base=0.85,
        preflight=preflight,
    )
    meta = plan["meta"]
    assert meta["champion"] == "adaptive_causal_challenger_external_xmins"
    assert meta["reviewed_base_model"] == "adaptive_causal_challenger"
    assert meta["base_model"] == "adaptive_causal_challenger"
    assert meta["model_override"] is False
    assert meta["selection_reason"] == "verified_scorecard_leader"
    assert meta["freshness_status"] == "verified_current"
    assert meta["comparable_scores"] == {
        "def_xg_shrink_challenger": 820.0,
        "adaptive_causal_challenger": 835.0,
    }
    assert meta["latest_settled_gw"] == 15
    assert meta["verified_prefix_end_gw"] == 15
    assert meta["scorecard_hash"] == "a" * 64
    assert meta["fallback_reason"] is None
    assert meta["pinned_for_rerun"] is True


def test_load_settings_defaults_planning_horizon_to_ten(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr("solver.utils.DATA_DIR", tmp_path)
    assert DEFAULT_PLANNING_HORIZON == 10
    assert load_settings()["horizon"] == 10


def test_execute_transfer_plan_writes_json_safe_plan(tmp_path: Path) -> None:
    solution = {
        "picks": _picks(),
        "total_xp": 15.0,
        "score": 14.2,
        "statistics": {
            1: {"itb": 0.5, "ft": 1, "pt": 0, "nt": 0, "xP": 8.0, "obj": 8.0, "chip": "BB"},
            2: {"itb": 1.0, "ft": 1, "pt": 0, "nt": 1, "xP": 7.0, "obj": 6.0, "chip": None},
        },
        "summary": "GW plan",
    }
    sol_path = tmp_path / "solution.json"
    options = {
        "datasource": "linear_baseline",
        "horizon": 6,
        "preseason": True,
        "decay_base": 0.85,
        "use_bb": [1],
        "use_wc": [],
        "use_fh": [],
        "use_tc": [],
    }
    with patch("commands.solve.pad_solver_csv_horizon"), patch(
        "commands.solve.prep_data", return_value={}
    ), patch(
        "commands.solve.solve_multi_period_fpl", return_value=[solution]
    ):
        plan = execute_transfer_plan(
            options, processed_dir=tmp_path, target_gw=1, solution_path=sol_path
        )
    loaded = json.loads(sol_path.read_text(encoding="utf-8"))
    assert loaded["weeks"][1]["buy"][0]["name"] == "Watkins"
    assert loaded["meta"]["champion"] == "linear_baseline"
    assert plan["weeks"][0]["chip"] == "BB"


def test_execute_transfer_plan_defaults_to_zero_gap_unless_set(tmp_path: Path) -> None:
    seen: dict[str, float] = {}

    def _solve(_data: object, options: dict[str, object]) -> list[dict[str, object]]:
        seen["gap"] = float(options["gap"])  # type: ignore[arg-type]
        rel_gap = float(options["gap"])
        return [{
            "picks": _picks(),
            "total_xp": 15.0,
            "score": 14.2,
            "statistics": {},
            "summary": "",
            "solver_rel_gap": rel_gap,
            "solver_gap_target": options["gap"],
            "solver_model_status": "Optimal",
            "solver_time_limit_secs": 1200,
        }]

    options: dict[str, object] = {
        "datasource": "linear_baseline",
        "horizon": 6,
        "preseason": True,
        "decay_base": 0.85,
        "use_bb": [],
        "use_wc": [],
        "use_fh": [],
        "use_tc": [],
    }
    with patch("commands.solve.pad_solver_csv_horizon"), patch(
        "commands.solve.prep_data", return_value={}
    ), patch("commands.solve.solve_multi_period_fpl", side_effect=_solve):
        plan = execute_transfer_plan(
            options, processed_dir=tmp_path, target_gw=1, solution_path=tmp_path / "solution.json"
        )
    assert seen["gap"] == 0.0
    assert "solver_objective_note" not in plan["meta"]

    options["gap"] = 0.01
    with patch("commands.solve.pad_solver_csv_horizon"), patch(
        "commands.solve.prep_data", return_value={}
    ), patch("commands.solve.solve_multi_period_fpl", side_effect=_solve):
        plan_one_pct = execute_transfer_plan(
            options, processed_dir=tmp_path, target_gw=1, solution_path=tmp_path / "override.json"
        )
    assert seen["gap"] == 0.01
    assert plan_one_pct["meta"]["solver_objective_note"] == "Within 1% of the best Solver Objective."


@pytest.mark.usefixtures("unsealed_model_selection")
def test_dashboard_transfer_plan_defaults_to_champion_with_unsealed_slate() -> None:
    with patch(
        "commands.solve.load_settings",
        return_value={"datasource": "linear_baseline", "horizon": 5, "decay_base": 0.85},
    ):
        options = transfer_plan_options_for_dashboard(
            {"use_wc": [4], "use_bb": [1], "use_fh": [], "use_tc": []},
            horizon=5,
        )
    from models import get_default_model_name

    assert options["datasource"] == get_default_model_name()
    assert options["horizon"] == 5
    assert options["use_wc"] == [4]
    assert options["use_bb"] == [1]
    assert options["enabled_chip_windows"] == []
    assert options["force_keep_gws"] == []


def test_dashboard_transfer_plan_options_include_keep_ban_and_enabled() -> None:
    with patch(
        "commands.solve.load_settings",
        return_value={"datasource": "linear_baseline", "horizon": 5, "decay_base": 0.85, "keep": []},
    ):
        options = transfer_plan_options_for_dashboard(
            {"use_wc": [], "use_bb": [], "use_fh": [], "use_tc": []},
            horizon=5,
            enabled_chips=[{"chip": "bb", "chip_set": 1}],
            force_keep=[{"player_id": 10, "gw": 1}],
            force_ban=[{"player_id": 20, "gw": 2}],
            target_gw=1,
        )
    assert options["force_keep_gws"] == [[10, 1]]
    assert options["force_ban_gws"] == [[20, 2]]
    assert options["enabled_chip_windows"][0]["chip"] == "bb"
    assert 10 in options["keep"]


def _player_meta() -> tuple[pd.DataFrame, pd.DataFrame]:
    players = pd.DataFrame([{
        "id": 10, "web_name": "Haaland", "club_id": 1, "position_id": 4, "now_cost": 140, "code": 123,
    }])
    clubs = pd.DataFrame([{"id": 1, "short_name": "MCI"}])
    return players, clubs


def test_solver_csv_covers_horizon_requires_every_milp_week(tmp_path: Path) -> None:
    csv_path = tmp_path / "participation_state_hybrid.csv"
    pd.DataFrame([{
        "ID": 10, "Name": "Haaland", "Pos": "F", "Price": 14.0, "Team": "MCI",
        "1_Pts": 8.0, "2_Pts": 7.0, "3_Pts": 6.0, "4_Pts": 5.0, "5_Pts": 4.0,
    }]).to_csv(csv_path, index=False)
    assert solver_csv_covers_horizon(csv_path, target_gw=1, horizon=5) is True
    assert solver_csv_covers_horizon(csv_path, target_gw=1, horizon=6) is False
    assert solver_csv_covers_horizon(tmp_path / "missing.csv", target_gw=1, horizon=6) is False


def test_pad_solver_csv_horizon_adds_missing_week_columns(tmp_path: Path) -> None:
    csv_path = tmp_path / "linear_baseline.csv"
    pd.DataFrame([{
        "ID": 10, "Name": "Haaland", "Pos": "F", "Price": 14.0, "Team": "MCI",
        "1_Pts": 8.0, "2_Pts": 7.0, "3_Pts": 6.0, "4_Pts": 5.0, "5_Pts": 4.0,
        "1_xMins": 90.0, "2_xMins": 90.0, "3_xMins": 90.0, "4_xMins": 90.0, "5_xMins": 90.0,
    }]).to_csv(csv_path, index=False)
    pad_solver_csv_horizon(csv_path, target_gw=1, horizon=6)
    loaded = pd.read_csv(csv_path)
    assert loaded.loc[0, "6_Pts"] == 0.0
    assert loaded.loc[0, "6_xMins"] == 0.0
    assert loaded.loc[0, "5_Pts"] == 4.0
    assert solver_csv_covers_horizon(csv_path, target_gw=1, horizon=6) is True


def test_write_solver_projection_csvs_includes_planning_horizon_weeks(tmp_path: Path) -> None:
    players, clubs = _player_meta()
    predictions = pd.DataFrame([
        {"player_id": 10, "gameweek_id": gw, "projected_points": 8.0, "projected_minutes": 90.0}
        for gw in range(1, 7)
    ])
    write_solver_projection_csvs(
        {"participation_state_hybrid": predictions},
        players,
        clubs,
        tmp_path,
    )
    csv_path = tmp_path / "participation_state_hybrid.csv"
    assert solver_csv_covers_horizon(csv_path, target_gw=1, horizon=6) is True
    cols = set(pd.read_csv(csv_path, nrows=0).columns)
    assert "6_Pts" in cols
    assert "6_xMins" in cols


def test_load_transfer_plan_document_rejects_truncated_and_legacy(tmp_path: Path) -> None:
    truncated = tmp_path / "truncated.json"
    truncated.write_text(
        '{\n  "summary": "Mock recommended transfers and lineups",\n  "statistics": {},\n  "picks":  \n',
        encoding="utf-8",
    )
    assert load_transfer_plan_document(truncated) is None
    squad_ids, model_name, plan = load_transfer_plan(truncated)
    assert squad_ids == []
    assert model_name is None
    assert plan is None

    legacy = tmp_path / "legacy.json"
    legacy.write_text(
        json.dumps({"picks": [{"element": 10}], "model_name": "linear_baseline"}),
        encoding="utf-8",
    )
    assert load_transfer_plan_document(legacy) is None
    squad_ids, model_name, plan = load_transfer_plan(legacy)
    assert squad_ids == [10]
    assert model_name == "linear_baseline"
    assert plan is None


def test_execute_transfer_plan_scenarios_routes_provisional_active_and_reads_model_p_appear(
    tmp_path: Path, monkeypatch: Any
) -> None:
    from commands.transfer_plan_scenarios import execute_transfer_plan_scenarios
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
    pd.DataFrame(
        [
            {"player_id": pid, "lineup_index": pid, "purchase_price": 50, "selling_price": 50, "is_captain": pid == 1, "is_vice_captain": pid == 2}
            for pid in range(1, 16)
        ]
    ).to_parquet(processed / "user_picks.parquet")
    pd.DataFrame([{"entry_id": 1, "bank": 10, "free_transfers": 1}]).to_parquet(processed / "user_state.parquet")
    pd.DataFrame([{"id": pid, "position_id": 1 if pid <= 2 else (2 if pid <= 7 else (3 if pid <= 12 else 4))} for pid in range(1, 16)]).to_parquet(processed / "players.parquet")

    dataset = {
        "meta": {"default_model": "adaptive_causal_challenger"},
        "players": [
            {
                "id": pid,
                "pos_id": 1 if pid <= 2 else (2 if pid <= 7 else (3 if pid <= 12 else 4)),
                "models": {
                    "adaptive_causal_challenger": {
                        "projections": {"gw6": {"total_xp": 8.0, "xmins": 90.0, "p_appear": 1.0}}
                    },
                    "def_xg_shrink_challenger": {
                        "projections": {"gw6": {"total_xp": 4.0, "xmins": 90.0, "p_appear": 0.5}}
                    },
                },
            }
            for pid in range(1, 16)
        ],
    }

    seen_datasources: list[str] = []

    def _fake_exec(options: dict[str, Any], *, processed_dir: Path, target_gw: int, solution_path: Path) -> dict[str, Any]:
        seen_datasources.append(str(options.get("datasource")))
        return {
            "meta": {"champion": str(options.get("datasource")), "next_gw": target_gw, "solver_objective": 10.0},
            "weeks": [
                {
                    "gw": target_gw,
                    "lineup_ids": list(range(1, 12)),
                    "bench_ids": list(range(12, 16)),
                    "captain_id": 1,
                    "vice_id": 2,
                    "hits": 0,
                    "chip": None,
                    "squad_ids": list(range(1, 16)),
                    "buy": [],
                    "sell": [],
                }
            ],
        }

    with patch("commands.solve.load_settings", return_value={"horizon": 1, "decay_base": 0.85}):
        payload_default = execute_transfer_plan_scenarios(
            processed_dir=processed,
            target_gw=6,
            horizon=1,
            dataset=dataset,
            execute_plan=_fake_exec,
            scenarios_path=tmp_path / "scenarios.json",
            solution_path=tmp_path / "solution.json",
            force=True,
        )
        assert payload_default["meta"]["active_model"] == "adaptive_causal_challenger"
        assert payload_default["meta"]["confirmed_champion"] == "def_xg_shrink_challenger"
        assert set(seen_datasources) == {"adaptive_causal_challenger"}
        assert payload_default["scenarios"][0]["horizon_egs"] == pytest.approx(96.0)

        seen_datasources.clear()
        payload_champ = execute_transfer_plan_scenarios(
            processed_dir=processed,
            target_gw=6,
            horizon=1,
            dataset=dataset,
            execute_plan=_fake_exec,
            scenarios_path=tmp_path / "scenarios_champ.json",
            solution_path=tmp_path / "solution_champ.json",
            force=True,
            datasource="def_xg_shrink_challenger",
        )
        assert payload_champ["meta"]["active_model"] == "def_xg_shrink_challenger"
        assert set(seen_datasources) == {"def_xg_shrink_challenger"}
        assert payload_champ["scenarios"][0]["horizon_egs"] < 96.0

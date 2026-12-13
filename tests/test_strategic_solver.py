import pandas as pd
import pytest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from commands.solve import build_my_data_from_parent_state, main
from dashboard.planner import Planner
from dashboard.planner_service import PlannerPaths, solver_options
from solver.live_ft_policy import apply_live_scenario_arm
from solver.scenarios import (
    ARM_STRATEGIC,
    DEFAULT_STRATEGIC_OPTIONS,
    apply_scenario_arm,
)
from solver.solver import prep_data, solve_multi_period_fpl
from solver.transfer_plan import format_strategic_audit_lines, serialize_transfer_plan
from test_streamlit_planner import dataset


def test_format_strategic_audit_lines_clean_and_slacked() -> None:
    # 1. Clean audit (no slacks, passes all constraints)
    clean_audit = {
        "enabled": True,
        "parameters": {
            "hit_friction": 1.8,
            "effective_hit_cost": 5.8,
            "starter_xmins_floor": 65.0,
            "starter_xmins_penalty": 10.0,
            "bench_cover_min": 12,
            "bench_cover_xmins": 65.0,
            "bench_cover_penalty": 1.5,
            "def_stack_cap": 2,
            "def_stack_penalty": 1.2,
            "gk_transfer_friction": 1.5,
        },
        "total_hits": 0,
        "total_slack_penalty": 0.0,
        "sub_floor_starters": [],
        "bench_cover_shortfalls": [],
        "def_stack_breaches": [],
        "gk_transfers_penalized": [],
    }
    lines = format_strategic_audit_lines(clean_audit)
    assert any("STRATEGIC VARIANCE AUDIT" in line for line in lines)
    assert any("Starter xMins Floor: Passed" in line for line in lines)
    assert any("Net Strategic Variance Slack Penalties: 0.00 pts" in line for line in lines)

    # 2. Slacked audit (slacks incurred)
    slacked_audit = {
        "enabled": True,
        "parameters": {
            "hit_friction": 1.8,
            "effective_hit_cost": 5.8,
            "starter_xmins_floor": 65.0,
            "starter_xmins_penalty": 10.0,
            "bench_cover_min": 12,
            "bench_cover_xmins": 65.0,
            "bench_cover_penalty": 1.5,
            "def_stack_cap": 2,
            "def_stack_penalty": 1.2,
            "gk_transfer_friction": 1.5,
        },
        "total_hits": 1,
        "total_slack_penalty": 12.7,
        "sub_floor_starters": [{"gw": 6, "name": "Player 7", "xmins": 45.0}],
        "bench_cover_shortfalls": [{"gw": 6, "nailed_count": 11, "target": 12}],
        "def_stack_breaches": [{"gw": 6, "club": "Club 1", "count": 3, "cap": 2}],
        "gk_transfers_penalized": [{"gw": 6, "name": "GK 1"}],
    }
    slacked_lines = format_strategic_audit_lines(slacked_audit)
    joined = "\n".join(slacked_lines)
    assert "Net Strategic Variance Slack Penalties: 12.70 pts" in joined
    assert "GW6 Player 7 (45m)" in joined
    assert "GW6 (11/12)" in joined
    assert "GW6 Club 1 (3>2)" in joined
    assert "GW6 GK 1" in joined

    # 3. Ramped audit preserves legacy substrings while surfacing ramped penalty, effective_cover, and ramp window
    ramped_clean = {
        **clean_audit,
        "parameters": {**clean_audit["parameters"], "xmins_ramp_width": 30.0},
    }
    ramped_clean_joined = "\n".join(format_strategic_audit_lines(ramped_clean))
    assert "Starter xMins Floor: Passed" in ramped_clean_joined
    assert "[35m, 65m]" in ramped_clean_joined

    ramped_slacked = {
        **slacked_audit,
        "parameters": {**slacked_audit["parameters"], "xmins_ramp_width": 30.0},
        "sub_floor_starters": [{"gw": 6, "name": "Player 7", "xmins": 50.0, "penalty": 5.0}],
        "bench_cover_shortfalls": [{"gw": 6, "nailed_count": 10, "effective_cover": 11.33, "target": 12}],
    }
    ramped_slacked_joined = "\n".join(format_strategic_audit_lines(ramped_slacked))
    assert "GW6 Player 7 (50m, -5.00 pts)" in ramped_slacked_joined
    assert "GW6 (10/12, eff 11.33/12)" in ramped_slacked_joined

    # 4. F3 outfield_unified formatting (GKP excluded, positional min+1, injured-GK waiver)
    f3_clean = {
        **clean_audit,
        "parameters": {
            **clean_audit["parameters"],
            "starter_xmins_penalty": 4.0,
            "xmins_ramp_width": 30.0,
            "bench_cover_mode": "outfield_unified",
            "bench_cover_min": 11,
            "include_gk_starter_risk": True,
            "gk_waived_next_gw": True,
            "fh_waive_def_stack": True,
        },
    }
    f3_clean_joined = "\n".join(format_strategic_audit_lines(f3_clean))
    assert "incl. starting GK" in f3_clean_joined
    assert "DEF≥4/MID≥3/FWD≥2" in f3_clean_joined
    assert "GKP excluded" in f3_clean_joined
    assert "waived on next GW" in f3_clean_joined


def test_real_milp_strategic_audit_generated(tmp_path: Path) -> None:
    data = dataset()
    planner = Planner(data)
    planner.change_horizon(6, 6)
    processed = tmp_path / "processed"
    processed.mkdir()
    players = [{"id": row["id"], "position_id": row["pos_id"], "now_cost": 50} for row in data["players"]]
    pd.DataFrame(players).to_parquet(processed / "players.parquet")
    paths = PlannerPaths(tmp_path / "dataset.json", processed, tmp_path / "storage")
    options = solver_options(planner, paths)

    projection_path = tmp_path / "projections.csv"
    pd.DataFrame([
        {
            "ID": row["id"],
            "Name": row["name"],
            "Pos": row["pos"],
            "Price": row["price"],
            "Team": f"Club{row['team_id']}",
            "6_Pts": row["projections"]["gw6"]["total_xp"],
            "6_xMins": 90.0,
        }
        for row in data["players"]
    ]).to_csv(projection_path, index=False)

    bootstrap: dict[str, Any] = {
        "elements": [
            {
                "id": row["id"],
                "web_name": row["name"],
                "team": row["team_id"],
                "element_type": row["pos_id"],
                "now_cost": 50,
            }
            for row in data["players"]
        ],
        "teams": [{"id": club, "name": f"Club{club}", "short_name": f"C{club}"} for club in range(5)],
        "events": [{"id": 6, "is_next": True, "finished": False}],
        "element_types": [
            {"id": pos, "singular_name_short": label, "squad_min_play": low, "squad_max_play": high, "squad_select": count}
            for pos, label, low, high, count in [(1, "GKP", 1, 1, 2), (2, "DEF", 3, 5, 5), (3, "MID", 2, 5, 5), (4, "FWD", 1, 3, 3)]
        ],
    }
    options.update(
        fpl_bootstrap=bootstrap,
        fpl_fixtures=[],
        projections_path=str(projection_path),
        override_next_gw=6,
        xmin_lb=0,
        keep_top_ev_percent=100,
        secs=5,
        verbose=False,
    )
    # Apply strategic arm
    options = apply_scenario_arm(options, ARM_STRATEGIC)

    my_data = build_my_data_from_parent_state(options["parent_state"], processed)
    prepared = prep_data(my_data, options)
    solution = solve_multi_period_fpl(prepared, options)[0]

    assert "strategic_audit" in solution
    audit = solution["strategic_audit"]
    assert audit["enabled"] is True
    assert audit["parameters"]["starter_xmins_floor"] == 65.0
    assert audit["parameters"]["def_stack_cap"] == 2
    assert isinstance(audit["total_slack_penalty"], float)

    # Test serialization retains strategic_audit
    plan = serialize_transfer_plan(solution, champion="test_model", horizon=1, next_gw=6, decay_base=0.85)
    assert "strategic_audit" in plan["meta"]
    assert plan["meta"]["strategic_audit"] == audit


def test_solve_cli_arm_flags(capsys: pytest.CaptureFixture[str]) -> None:
    plan = {
        "meta": {"solver_objective": 12.0, "strategic_audit": {"total_slack_penalty": 0.0, "slacks": {}}},
        "summary": "CLI Plan",
    }
    # 1. Default arm is strategic (scales by default horizon H=10)
    with patch("commands.solve.load_settings", return_value={"datasource": "linear_baseline", "horizon": 5}), \
         patch("commands.solve.execute_transfer_plan", return_value=plan) as mock_exec, \
         patch("sys.argv", ["commands.solve", "--target_gw", "6"]):
        main()
        opts = mock_exec.call_args.args[0]
        assert opts["strategic_mode"] is True
        assert opts["weekly_hit_limit"] == 2
        assert opts["strategic_options"]["starter_xmins_floor"] == 65.0
        assert opts["strategic_options"]["starter_xmins_penalty"] == 4.0
        assert opts["strategic_options"]["bench_cover_mode"] == "outfield_unified"
        assert opts["strategic_options"]["bench_cover_min"] == 11
        assert opts["strategic_options"]["def_stack_cap"] == 2
        assert opts["horizon_scale"] == pytest.approx(1.4437, rel=1e-3)
        assert "2" in opts["ft_value_list"]

    # 1b. At H=5, scale is 1.0 and options equal DEFAULT_STRATEGIC_OPTIONS
    with patch("commands.solve.load_settings", return_value={"datasource": "linear_baseline", "horizon": 5}), \
         patch("commands.solve.execute_transfer_plan", return_value=plan) as mock_exec, \
         patch("sys.argv", ["commands.solve", "--target_gw", "6", "--horizon", "5"]):
        main()
        opts = mock_exec.call_args.args[0]
        assert opts["strategic_mode"] is True
        assert opts["weekly_hit_limit"] == 2
        assert opts["strategic_options"] == {**DEFAULT_STRATEGIC_OPTIONS, "ft_overflow_penalty": 0.50}

    # 2. Explicit arm unconstrained
    with patch("commands.solve.load_settings", return_value={"datasource": "linear_baseline", "horizon": 5}), \
         patch("commands.solve.execute_transfer_plan", return_value=plan) as mock_exec, \
         patch("sys.argv", ["commands.solve", "--arm", "unconstrained", "--target_gw", "6"]):
        main()
        opts = mock_exec.call_args.args[0]
        assert opts["strategic_mode"] is False
        assert opts["weekly_hit_limit"] == 1
        assert opts.get("strategic_options") is None

    # 3. Custom strategic parameter flags (both canonical and --strategic-* aliases, F3 flags, plus --arm no-hit)
    with patch("commands.solve.load_settings", return_value={"datasource": "linear_baseline", "horizon": 5}), \
         patch("commands.solve.execute_transfer_plan", return_value=plan) as mock_exec, \
         patch(
             "sys.argv",
             [
                 "commands.solve",
                 "--hit-friction", "3.5",
                 "--def-stack-cap", "1",
                 "--bench-cover-penalty", "2.0",
                 "--def-stack-penalty", "1.8",
                 "--xmins-ramp-width", "0.0",
                 "--bench-cover-mode", "legacy_15",
                 "--no-include-gk-starter-risk",
                 "--no-gk-waive-if-injured",
                 "--no-bb-waive-bench-cover",
                 "--fh-bench-cover-mode", "off",
                 "--fh-bench-cover-penalty", "0.2",
                 "--no-fh-waive-def-stack",
                 "--allow-hits",
                 "--horizon", "5",
                 "--target_gw", "6",
             ],
         ):
        main()
        opts = mock_exec.call_args.args[0]
        assert opts["strategic_mode"] is True
        assert opts["weekly_hit_limit"] == 2
        assert opts["strategic_options"]["hit_friction"] == 3.5
        assert opts["strategic_options"]["def_stack_cap"] == 1
        assert opts["strategic_options"]["bench_cover_penalty"] == 2.0
        assert opts["strategic_options"]["def_stack_penalty"] == 1.8
        assert opts["strategic_options"]["xmins_ramp_width"] == 0.0
        assert opts["strategic_options"]["bench_cover_mode"] == "legacy_15"
        assert opts["strategic_options"]["include_gk_starter_risk"] is False
        assert opts["strategic_options"]["gk_waive_if_injured"] is False
        assert opts["strategic_options"]["bb_waive_bench_cover"] is False
        assert opts["strategic_options"]["fh_bench_cover_mode"] == "off"
        assert opts["strategic_options"]["fh_bench_cover_penalty"] == 0.2
        assert opts["strategic_options"]["fh_waive_def_stack"] is False

    with patch("commands.solve.load_settings", return_value={"datasource": "linear_baseline", "horizon": 5}), \
         patch("commands.solve.execute_transfer_plan", return_value=plan) as mock_exec, \
         patch(
             "sys.argv",
             [
                 "commands.solve",
                 "--strategic-xmins-ramp-width", "15.0",
                 "--horizon", "5",
                 "--target_gw", "6",
             ],
         ):
        main()
        opts = mock_exec.call_args.args[0]
        assert opts["strategic_options"]["xmins_ramp_width"] == 15.0

    with patch("commands.solve.load_settings", return_value={"datasource": "linear_baseline", "horizon": 5}), \
         patch("commands.solve.execute_transfer_plan", return_value=plan) as mock_exec, \
         patch("sys.argv", ["commands.solve", "--arm", "no-hit", "--target_gw", "6"]):
        main()
        opts = mock_exec.call_args.args[0]
        assert opts["strategic_mode"] is False
        assert opts["weekly_hit_limit"] == 0

    # 4. --scenarios --spare-ft-hold-weight 0.15 forwards spare_ft_hold_weight inside strategic_options
    scenarios_payload = {
        "scenarios": [
            {
                "name": "Strategic",
                "rank": 1,
                "horizon_egs": 100.0,
                "plan": {"meta": {"solver_objective": 10.0}, "weeks": [], "summary": "S"},
            }
        ]
    }
    with patch("commands.solve.load_settings", return_value={"datasource": "linear_baseline", "horizon": 10}), \
         patch("commands.transfer_plan_scenarios.execute_transfer_plan_scenarios", return_value=scenarios_payload) as mock_scen, \
         patch("sys.argv", ["commands.solve", "--scenarios", "--spare-ft-hold-weight", "0.15", "--target_gw", "6"]):
        main()
        scen_strat = mock_scen.call_args.kwargs["strategic_options"]
        assert scen_strat["spare_ft_hold_weight"] == 0.15


def test_milp_rules_1_to_5_and_waivers(tmp_path: Path) -> None:
    data = dataset()
    # Add an unowned GK (id=17) on Club 1 so GK transfer 1 -> 17 preserves position and club limits
    data["players"].append(
        {
            "id": 17,
            "name": "Player 17",
            "pos_id": 1,
            "pos": "G",
            "team_id": 1,
            "price": 5.0,
            "selling_price": 4.5,
            "projections": {"gw6": {"total_xp": 8.0, "xmins": 90.0, "p_appear": 1.0}},
        }
    )
    planner = Planner(data)
    planner.change_horizon(6, 6)
    processed = tmp_path / "processed"
    processed.mkdir()
    players = [{"id": row["id"], "position_id": row["pos_id"], "now_cost": 50} for row in data["players"]]
    pd.DataFrame(players).to_parquet(processed / "players.parquet")
    paths = PlannerPaths(tmp_path / "dataset.json", processed, tmp_path / "storage")
    base_options = solver_options(planner, paths)

    # Set up projections where:
    # - Owned players 8..15 have low xMins (45.0) so <12 nailed players exist (triggers Rule 2 & Rule 3)
    # - Owned GK1 (id=1, Club 1) and DEF6 (id=6, Club 1) have 20.0 pts so both start, breaching def_stack_cap=1 (Rule 4)
    # - Unowned GK17 (id=17, Club 1) has 8.0 pts vs GK1 (2.0 pts) for GK transfer tests (Rule 5)
    proj_rows = []
    for row in data["players"]:
        pid = int(row["id"])
        pts = float(row["projections"]["gw6"]["total_xp"])
        xmins = 45.0 if 8 <= pid <= 15 else 90.0
        if pid in (1, 6):
            pts = 20.0
            xmins = 90.0
        proj_rows.append(
            {
                "ID": pid,
                "Name": row["name"],
                "Pos": row["pos"],
                "Price": row["price"],
                "Team": f"Club{row['team_id']}",
                "6_Pts": pts,
                "6_xMins": xmins,
            }
        )
    projection_path = tmp_path / "projections_rules.csv"
    pd.DataFrame(proj_rows).to_csv(projection_path, index=False)

    bootstrap: dict[str, Any] = {
        "elements": [
            {
                "id": row["id"],
                "web_name": row["name"],
                "team": row["team_id"],
                "element_type": row["pos_id"],
                "now_cost": 50,
            }
            for row in data["players"]
        ],
        "teams": [{"id": club, "name": f"Club{club}", "short_name": f"C{club}"} for club in range(5)],
        "events": [{"id": 6, "is_next": True, "finished": False}],
        "element_types": [
            {"id": pos, "singular_name_short": label, "squad_min_play": low, "squad_max_play": high, "squad_select": count}
            for pos, label, low, high, count in [(1, "GKP", 1, 1, 2), (2, "DEF", 3, 5, 5), (3, "MID", 2, 5, 5), (4, "FWD", 1, 3, 3)]
        ],
    }
    base_options.update(
        fpl_bootstrap=bootstrap,
        fpl_fixtures=[],
        projections_path=str(projection_path),
        override_next_gw=6,
        xmin_lb=0,
        keep_top_ev_percent=100,
        secs=5,
        verbose=False,
    )
    my_data = build_my_data_from_parent_state(base_options["parent_state"], processed)

    # Solve Strategic arm with no transfers allowed and def_stack_cap=1 (crisis slacks on Rule 2, 3, 4 exercised)
    strat_opts = apply_scenario_arm(base_options, ARM_STRATEGIC, strategic_options={"def_stack_cap": 1})
    strat_opts["num_transfers"] = 0
    prepared = prep_data(my_data, strat_opts)
    strat_sol = solve_multi_period_fpl(prepared, strat_opts)[0]
    audit = strat_sol["strategic_audit"]
    assert audit["enabled"] is True
    assert len(audit["sub_floor_starters"]) > 0
    assert len(audit["bench_cover_shortfalls"]) == 1
    assert len(audit["def_stack_breaches"]) == 1
    assert audit["total_slack_penalty"] > 0.0

    # Rule 5: Book GK transfer (buy id=17, sell id=1) without chip -> penalized; with Wildcard -> waived!
    gk_normal_opts = apply_scenario_arm(base_options, ARM_STRATEGIC)
    gk_normal_opts["booked_transfers"] = [{"gw": 6, "transfer_in": 17, "transfer_out": 1}]
    gk_normal_sol = solve_multi_period_fpl(prep_data(my_data, gk_normal_opts), gk_normal_opts)[0]
    assert len(gk_normal_sol["strategic_audit"]["gk_transfers_penalized"]) == 1

    gk_wc_opts = apply_scenario_arm(base_options, ARM_STRATEGIC)
    gk_wc_opts["use_wc"] = [6]
    gk_wc_opts["force_keep_gws"] = [[17, 6]]
    gk_wc_sol = solve_multi_period_fpl(prep_data(my_data, gk_wc_opts), gk_wc_opts)[0]
    assert gk_wc_sol["strategic_audit"]["gk_transfers_penalized"] == []


def test_xmins_override_updates_egs_lookup_via_target_to_states(tmp_path: Path) -> None:
    from commands.transfer_plan_scenarios import execute_transfer_plan_scenarios

    p_dir = tmp_path / "processed"
    p_dir.mkdir()
    pd.DataFrame([{"id": 10, "status": "a"}]).to_parquet(p_dir / "players.parquet")
    pd.DataFrame([{"player_id": 10, "is_captain": True, "lineup_index": 11}]).to_parquet(p_dir / "user_picks.parquet")
    pd.DataFrame([{"free_transfers": 1, "bank": 0.0}]).to_parquet(p_dir / "user_state.parquet")

    ext_csv = tmp_path / "custom_ext.csv"
    pd.DataFrame([{"ID": 10, "Pos": "F", "5_Pts": 6.0, "5_xMins": 45.0}]).to_csv(ext_csv, index=False)

    def fake_solve(_options: dict, **_kwargs: object) -> dict:
        return {
            "meta": {"next_gw": 5, "horizon": 1},
            "weeks": [{"gw": 5, "lineup_ids": [10], "bench_ids": [], "captain_id": 10, "vice_id": 10, "hits": 0}],
        }

    with patch("commands.transfer_plan_scenarios.DATA_DIR", tmp_path):
        res = execute_transfer_plan_scenarios(
            processed_dir=p_dir,
            target_gw=5,
            horizon=1,
            dataset={"players": [{"id": 10, "pos": "F", "projections": {"gw5": {"total_xp": 6.0, "xmins": 90.0}}}]},
            execute_plan=fake_solve,
            scenarios_path=tmp_path / "scenarios.json",
            solution_path=tmp_path / "solution.json",
            datasource="custom_ext",
            xmins_override=ext_csv,
            force=True,
        )
    assert res["meta"]["status"] == "ok"
    assert len(res["scenarios"]) == 3
    # Captaincy doubles 6.0 -> 12.0 EGS
    assert res["scenarios"][0]["horizon_egs"] == pytest.approx(12.0)


def test_planner_update_and_reset_strategic_options_invalidates_recommendations() -> None:
    data = dataset()
    planner = Planner(data)
    snap = planner.snapshot()
    week_plan = {
        "meta": {"next_gw": 6, "horizon": 1},
        "weeks": [
            {
                "gw": gw,
                "squad_ids": list(range(1, 16)),
                "lineup_ids": [1, 3, 4, 5, 8, 9, 10, 11, 13, 14, 15],
                "bench_ids": [2, 6, 7, 12],
                "captain_id": 13,
                "vice_id": 14,
                "hits": 0,
                "buy": [],
                "sell": [],
            }
            for gw in range(planner.state["start"], planner.state["end"] + 1)
        ],
    }
    accepted = planner.accept_recommendations(
        {"strategic": week_plan, "unconstrained": week_plan, "no_hit": week_plan},
        snap,
        planner.data_digest,
    )
    assert accepted is True
    assert planner.recommendation_valid() is True
    assert planner.week(6)["needs_recalculation"] is False

    assert planner.state["strategic_options"]["xmins_ramp_width"] == 30.0
    planner.update_strategic_options({"hit_friction": 3.2, "def_stack_cap": 1, "xmins_ramp_width": 0.0})
    assert planner.state["strategic_options"]["hit_friction"] == 3.2
    assert planner.state["strategic_options"]["def_stack_cap"] == 1
    assert planner.state["strategic_options"]["xmins_ramp_width"] == 0.0
    assert planner.recommendation_valid() is False
    assert planner.week(6)["needs_recalculation"] is True

    planner.reset_strategic_options()
    assert planner.state["strategic_options"] == DEFAULT_STRATEGIC_OPTIONS
    assert planner.state["strategic_options"]["xmins_ramp_width"] == 30.0
    assert planner.recommendation_valid() is True
    assert planner.week(6)["needs_recalculation"] is False


def test_solve_request_planner_service_runs_all_3_arms(tmp_path: Path) -> None:
    from dashboard.planner_service import make_solve_request, solve_request

    data = dataset()
    planner = Planner(data)
    processed = tmp_path / "processed"
    processed.mkdir()
    players = [{"id": row["id"], "position_id": row["pos_id"], "now_cost": 50} for row in data["players"]]
    pd.DataFrame(players).to_parquet(processed / "players.parquet")
    pd.DataFrame([{"player_id": 1, "gameweek_id": 1, "minutes": 90, "starts": 1}]).to_parquet(processed / "player_performances.parquet")
    pd.DataFrame([
        {
            "player_id": pid,
            "purchase_price": 50,
            "selling_price": 50,
            "lineup_index": i,
            "multiplier": 1,
            "is_captain": i == 1,
            "is_vice_captain": i == 2,
        }
        for i, pid in enumerate(range(1, 16), 1)
    ]).to_parquet(processed / "user_picks.parquet")
    pd.DataFrame([{"entry_id": 1, "bank": 10, "free_transfers": 1, "value": 1000, "active_chip": None}]).to_parquet(processed / "user_state.parquet")
    paths = PlannerPaths(tmp_path / "dataset.json", processed, tmp_path / "storage")
    req = make_solve_request(planner, paths)

    with patch("commands.solve.execute_transfer_plan", return_value={"weeks": [{"gw": 6}]}):
        result = solve_request(req, paths)
    assert set(result["plans"].keys()) == {"strategic", "unconstrained", "no_hit"}
    assert result["errors"] == {}


def test_strategic_post_transfer_ft_valuation_and_roll_hurdle(tmp_path: Path) -> None:
    data = dataset()
    # Add two unowned forwards (id=16, id=17) on Club 0 at price 5.0 matching owned FWD id=15 (price 5.0)
    for extra_id in (16, 17):
        data["players"].append(
            {
                "id": extra_id,
                "name": f"Player {extra_id}",
                "pos_id": 4,
                "pos": "F",
                "team_id": 0,
                "price": 5.0,
                "selling_price": 5.0,
                "projections": {
                    "gw6": {"total_xp": 6.0, "xmins": 90.0, "p_appear": 1.0},
                    "gw7": {"total_xp": 6.0, "xmins": 90.0, "p_appear": 1.0},
                },
            }
        )
    processed = tmp_path / "processed"
    processed.mkdir()
    players = [{"id": row["id"], "position_id": row["pos_id"], "now_cost": 50} for row in data["players"]]
    pd.DataFrame(players).to_parquet(processed / "players.parquet")

    bootstrap: dict[str, Any] = {
        "elements": [
            {
                "id": row["id"],
                "web_name": row["name"],
                "team": row["team_id"],
                "element_type": row["pos_id"],
                "now_cost": 50,
            }
            for row in data["players"]
        ],
        "teams": [{"id": club, "name": f"Club{club}", "short_name": f"C{club}"} for club in range(5)],
        "events": [
            {"id": 6, "is_next": True, "finished": False},
            {"id": 7, "is_next": False, "finished": False},
        ],
        "element_types": [
            {"id": pos, "singular_name_short": label, "squad_min_play": low, "squad_max_play": high, "squad_select": count}
            for pos, label, low, high, count in [(1, "GKP", 1, 1, 2), (2, "DEF", 3, 5, 5), (3, "MID", 2, 5, 5), (4, "FWD", 1, 3, 3)]
        ],
    }

    def _solve_scenario(gw6_16: float, gw7_16: float, gw6_17: float = 6.0, gw7_17: float = 6.0, horizon: int = 1, ft: int = 1) -> dict[str, Any]:
        planner = Planner(data)
        planner.change_horizon(6, 6 + horizon - 1)
        paths = PlannerPaths(tmp_path / "dataset.json", processed, tmp_path / "storage")
        opts = solver_options(planner, paths)
        opts["parent_state"]["free_transfers"] = ft

        proj_rows = []
        for row in data["players"]:
            pid = int(row["id"])
            base_pts = 10.0 if pid == 13 else (9.0 if pid == 14 else 6.0)
            p6 = gw6_16 if pid == 16 else (gw6_17 if pid == 17 else base_pts)
            p7 = gw7_16 if pid == 16 else (gw7_17 if pid == 17 else base_pts)
            proj_rows.append(
                {
                    "ID": pid,
                    "Name": row["name"],
                    "Pos": row["pos"],
                    "Price": row["price"],
                    "Team": f"Club{row['team_id']}",
                    "6_Pts": p6,
                    "6_xMins": 90.0,
                    "7_Pts": p7,
                    "7_xMins": 90.0,
                }
            )
        proj_path = tmp_path / f"proj_h{horizon}_ft{ft}_{gw6_16}_{gw7_16}_{gw7_17}.csv"
        pd.DataFrame(proj_rows).to_csv(proj_path, index=False)
        opts.update(
            fpl_bootstrap=bootstrap,
            fpl_fixtures=[],
            projections_path=str(proj_path),
            override_next_gw=6,
            horizon=horizon,
            xmin_lb=0,
            keep_top_ev_percent=100,
            secs=5,
            verbose=False,
        )
        opts = apply_live_scenario_arm(opts, ARM_STRATEGIC, horizon=horizon)
        my_data = build_my_data_from_parent_state(opts["parent_state"], processed)
        sol = solve_multi_period_fpl(prep_data(my_data, opts), opts)[0]
        return serialize_transfer_plan(sol, champion="test_model", horizon=horizon, next_gw=6, decay_base=0.85)

    # (a) H=1 with 1 FT: marginal +0.8 xP upgrade (6.8 vs 6.0) rolls; +3.5 xP upgrade (9.5 vs 6.0 > 1.60+0.15=1.75) is bought
    plan_h1_marginal = _solve_scenario(gw6_16=6.8, gw7_16=6.0, horizon=1, ft=1)
    assert plan_h1_marginal["weeks"][0]["transfer_count"] == 0.0

    plan_h1_strong = _solve_scenario(gw6_16=9.5, gw7_16=6.0, horizon=1, ft=1)
    assert plan_h1_strong["weeks"][0]["transfer_count"] == 1.0

    # (b) H=2 with 1 FT (delay1 = 0.15*(1.60+0.15) = 0.2625): +0.2 xP in GW6 rolls to GW7, whereas +0.8 xP buys in GW6 immediately
    plan_h2_roll = _solve_scenario(gw6_16=6.2, gw7_16=10.0, horizon=2, ft=1)
    assert plan_h2_roll["weeks"][0]["transfer_count"] == 0.0
    assert plan_h2_roll["weeks"][1]["transfer_count"] == 1.0

    plan_h2_buy_now = _solve_scenario(gw6_16=6.8, gw7_16=10.0, horizon=2, ft=1)
    assert plan_h2_buy_now["weeks"][0]["transfer_count"] == 1.0

    # (c) Horizon boundary (final week w=H) with 2 FTs: one strong upgrade (+4.0 xP) and one tiny upgrade (+0.6 xP)
    # Solver must NOT dump both FTs at horizon end; it spends 1 FT (keeping post-transfer bank at 2 FTs)
    plan_boundary = _solve_scenario(gw6_16=6.0, gw7_16=10.0, gw6_17=6.0, gw7_17=6.6, horizon=2, ft=1)
    assert plan_boundary["weeks"][0]["transfer_count"] == 0.0
    assert plan_boundary["weeks"][1]["transfer_count"] == 1.0


def test_strategic_chip_weeks_preserve_ft_zero_hold_credit_and_refund_fh(tmp_path: Path) -> None:
    data = dataset()
    data["players"].append(
        {
            "id": 16,
            "name": "Player 16",
            "pos_id": 4,
            "pos": "F",
            "team_id": 0,
            "price": 5.0,
            "selling_price": 5.0,
            "projections": {
                "gw6": {"total_xp": 10.0, "xmins": 90.0, "p_appear": 1.0},
                "gw7": {"total_xp": 10.0, "xmins": 90.0, "p_appear": 1.0},
            },
        }
    )
    processed = tmp_path / "processed"
    processed.mkdir()
    players = [{"id": row["id"], "position_id": row["pos_id"], "now_cost": 50} for row in data["players"]]
    pd.DataFrame(players).to_parquet(processed / "players.parquet")

    bootstrap: dict[str, Any] = {
        "elements": [
            {
                "id": row["id"],
                "web_name": row["name"],
                "team": row["team_id"],
                "element_type": row["pos_id"],
                "now_cost": 50,
            }
            for row in data["players"]
        ],
        "teams": [{"id": club, "name": f"Club{club}", "short_name": f"C{club}"} for club in range(5)],
        "events": [
            {"id": 6, "is_next": True, "finished": False},
            {"id": 7, "is_next": False, "finished": False},
        ],
        "element_types": [
            {"id": pos, "singular_name_short": label, "squad_min_play": low, "squad_max_play": high, "squad_select": count}
            for pos, label, low, high, count in [(1, "GKP", 1, 1, 2), (2, "DEF", 3, 5, 5), (3, "MID", 2, 5, 5), (4, "FWD", 1, 3, 3)]
        ],
    }

    proj_rows = []
    for row in data["players"]:
        pid = int(row["id"])
        pts = 10.0 if pid == 16 else (9.0 if pid in (13, 14) else 6.0)
        proj_rows.append(
            {
                "ID": pid,
                "Name": row["name"],
                "Pos": row["pos"],
                "Price": row["price"],
                "Team": f"Club{row['team_id']}",
                "6_Pts": pts,
                "6_xMins": 90.0,
                "7_Pts": pts,
                "7_xMins": 90.0,
            }
        )
    proj_path = tmp_path / "proj_chips.csv"
    pd.DataFrame(proj_rows).to_csv(proj_path, index=False)

    def _run_chip_solve(chip_opt: str, extra_opts: dict[str, Any] | None = None, *, limit: int = 2, made: int = 1) -> dict[str, Any]:
        planner = Planner(data)
        planner.change_horizon(6, 7)
        paths = PlannerPaths(tmp_path / "dataset.json", processed, tmp_path / "storage")
        opts = solver_options(planner, paths)
        opts.update(
            fpl_bootstrap=bootstrap,
            fpl_fixtures=[],
            projections_path=str(proj_path),
            override_next_gw=6,
            horizon=2,
            xmin_lb=0,
            keep_top_ev_percent=100,
            secs=5,
            verbose=False,
            itb_value=0.0,
        )
        if extra_opts:
            opts.update(extra_opts)
        ft_overrides = {
            key: value for key, value in (extra_opts or {}).items()
            if key in {"spare_ft_hold_weight", "ft_overflow_penalty"}
        }
        opts = apply_live_scenario_arm(opts, ARM_STRATEGIC, horizon=2, ft_options=ft_overrides)
        my_data = build_my_data_from_parent_state(opts["parent_state"], processed)
        my_data["transfers"]["limit"] = limit
        my_data["transfers"]["made"] = made
        if chip_opt == "fh_gw6":
            opts["use_fh"] = [6]
            opts.setdefault("chip_limits", {})["fh"] = 1
        elif chip_opt == "wc_gw6":
            opts["use_wc"] = [6]
            opts.setdefault("chip_limits", {})["wc"] = 1
        elif chip_opt == "active_fh":
            my_data["chips"] = [{"name": "freehit", "status_for_entry": "active"}]
        sol = solve_multi_period_fpl(prep_data(my_data, opts), opts)[0]
        plan = serialize_transfer_plan(sol, champion="test_model", horizon=2, next_gw=6, decay_base=0.85, booked_chips={"use_fh": opts.get("use_fh", [])})
        plan["_opts"] = opts
        return plan

    # 1. FH on GW6 refunds made=1 (limit=2 -> ft=2), preserves ft_after=2, ft_used=0, and adds NO hold credit on GW6
    fh_plan = _run_chip_solve(
        "fh_gw6",
        extra_opts={"vcap_weight": 0.0, "bench_weights": {"0": 0.0, "1": 0.0, "2": 0.0, "3": 0.0}},
    )
    gw6_fh = fh_plan["weeks"][0]
    assert gw6_fh["chip"] == "FH"
    assert gw6_fh["ft"] == 2.0
    assert gw6_fh["ft_used"] == 0.0
    assert gw6_fh["ft_after"] == 2.0
    assert gw6_fh["objective"] == pytest.approx(gw6_fh["xp"], abs=0.01)

    # 2. Active freehit in my_data['chips'] auto-sets use_fh=[6] and preserves ft=2
    active_fh_plan = _run_chip_solve("active_fh", limit=2, made=2)
    assert active_fh_plan["_opts"]["use_fh"] == [6]
    assert active_fh_plan["_opts"]["chip_limits"]["fh"] == 1
    assert active_fh_plan["weeks"][0]["chip"] == "FH"
    assert active_fh_plan["weeks"][0]["ft"] == 2.0
    assert active_fh_plan["weeks"][0]["ft_used"] == 0.0
    assert active_fh_plan["weeks"][0]["ft_after"] == 2.0

    # Verify prep_data merges active FH into existing future bookings rather than overwriting them
    merge_opts = {
        "fpl_bootstrap": bootstrap,
        "fpl_fixtures": [],
        "projections_path": str(proj_path),
        "override_next_gw": 6,
        "horizon": 2,
        "xmin_lb": 0,
        "keep_top_ev_percent": 100,
        "use_fh": [25],
    }
    merge_my_data = {
        "picks": [{"element": pid, "purchase_price": 50, "selling_price": 50, "element_type": 1} for pid in range(1, 16)],
        "transfers": {"bank": 0, "limit": 2, "made": 0},
        "chips": [{"name": "freehit", "status_for_entry": "active"}],
    }
    prep_data(merge_my_data, merge_opts)
    assert merge_opts["use_fh"] == [6, 25]
    assert merge_opts["chip_limits"]["fh"] == 2

    # 3. WC on GW6 refunds made=1, allows squad swaps with transfer_count > 0, ft_used=0, hits=0, ft_after=2, zero hold credit
    wc_plan = _run_chip_solve(
        "wc_gw6",
        extra_opts={"vcap_weight": 0.0, "bench_weights": {"0": 0.0, "1": 0.0, "2": 0.0, "3": 0.0}},
        limit=2,
        made=1,
    )
    gw6_wc = wc_plan["weeks"][0]
    assert gw6_wc["chip"] == "WC"
    assert gw6_wc["ft"] == 2.0
    assert gw6_wc["transfer_count"] >= 1.0
    assert gw6_wc["ft_used"] == 0.0
    assert gw6_wc["hits"] == 0.0
    assert gw6_wc["ft_after"] == 2.0
    assert gw6_wc["objective"] == pytest.approx(gw6_wc["xp"], abs=0.01)

    # 4. 5-FT cap-overflow hold waiver & overflow penalty: ft=5->5 (0 transfers) gets zero hold credit and pays ft_overflow_penalty=0.50, whereas ft=4->5 gets explicit 0.15 * 2.50
    no_tr_extra = {
        "vcap_weight": 0.0,
        "bench_weights": {"0": 0.0, "1": 0.0, "2": 0.0, "3": 0.0},
        "banned": [16],
    }
    plan_ft4_hold = _run_chip_solve("none", extra_opts={**no_tr_extra, "spare_ft_hold_weight": 0.15}, limit=4, made=0)
    plan_ft4_zero = _run_chip_solve("none", extra_opts={**no_tr_extra, "spare_ft_hold_weight": 0.0}, limit=4, made=0)
    assert plan_ft4_hold["meta"]["solver_objective"] - plan_ft4_zero["meta"]["solver_objective"] == pytest.approx(
        0.15 * 2.50,
        abs=1e-3,
    )

    plan_ft5_hold = _run_chip_solve("none", extra_opts={**no_tr_extra, "spare_ft_hold_weight": 0.15}, limit=5, made=0)
    plan_ft5_zero = _run_chip_solve("none", extra_opts={**no_tr_extra, "spare_ft_hold_weight": 0.0}, limit=5, made=0)
    assert plan_ft5_hold["meta"]["solver_objective"] == pytest.approx(
        plan_ft5_zero["meta"]["solver_objective"],
        abs=1e-4,
    )
    plan_ft5_no_ov = _run_chip_solve("none", extra_opts={**no_tr_extra, "ft_overflow_penalty": 0.0}, limit=5, made=0)
    assert plan_ft5_no_ov["meta"]["solver_objective"] - plan_ft5_zero["meta"]["solver_objective"] == pytest.approx(
        0.50 * (1.0 + 0.85),
        abs=1e-4,
    )


def test_multi_set_free_hit_across_gw19_and_gw20(tmp_path: Path) -> None:
    from solver.solver import _resolve_chip_limits

    data = dataset()
    data["players"].append(
        {
            "id": 16,
            "name": "Player 16",
            "pos_id": 4,
            "pos": "F",
            "team_id": 0,
            "price": 5.0,
            "selling_price": 5.0,
            "projections": {
                f"gw{gw}": {"total_xp": 15.0 if gw in (19, 20) else 2.0, "xmins": 90.0, "p_appear": 1.0}
                for gw in (18, 19, 20, 21)
            },
        }
    )

    bootstrap: dict[str, Any] = {
        "elements": [
            {
                "id": row["id"],
                "web_name": row["name"],
                "team": row["team_id"],
                "element_type": row["pos_id"],
                "now_cost": 50,
            }
            for row in data["players"]
        ],
        "teams": [{"id": club, "name": f"Club{club}", "short_name": f"C{club}"} for club in range(5)],
        "events": [{"id": gw, "is_next": gw == 18, "finished": False} for gw in (18, 19, 20, 21)],
        "element_types": [
            {"id": pos, "singular_name_short": label, "squad_min_play": low, "squad_max_play": high, "squad_select": count}
            for pos, label, low, high, count in [(1, "GKP", 1, 1, 2), (2, "DEF", 3, 5, 5), (3, "MID", 2, 5, 5), (4, "FWD", 1, 3, 3)]
        ],
    }

    proj_rows = []
    for row in data["players"]:
        pid = int(row["id"])
        rec: dict[str, Any] = {
            "ID": pid,
            "Name": row["name"],
            "Pos": row["pos"],
            "Price": row["price"],
            "Team": f"Club{row['team_id']}",
        }
        for gw in (18, 19, 20, 21):
            rec[f"{gw}_Pts"] = (15.0 if gw in (19, 20) else 2.0) if pid == 16 else 6.0
            rec[f"{gw}_xMins"] = 90.0
        proj_rows.append(rec)
    proj_path = tmp_path / "proj_multi_fh.csv"
    pd.DataFrame(proj_rows).to_csv(proj_path, index=False)

    opts: dict[str, Any] = {
        "fpl_bootstrap": bootstrap,
        "fpl_fixtures": [],
        "projections_path": str(proj_path),
        "override_next_gw": 18,
        "horizon": 4,
        "xmin_lb": 0,
        "keep_top_ev_percent": 100,
        "secs": 10,
        "verbose": False,
        "itb_value": 0.0,
        "use_fh": [19, 20],
        "chip_limits": {"fh": 2},
    }
    opts = apply_scenario_arm(opts, ARM_STRATEGIC, horizon=4)
    my_data = {
        "picks": [
            {"element": row["id"], "purchase_price": 50, "selling_price": 50, "element_type": row["pos_id"]}
            for row in data["players"]
            if row["id"] <= 15
        ],
        "transfers": {"bank": 50, "limit": 1, "made": 0},
        "chips": [
            {"chip": "fh", "name": "freehit", "status": "available", "chip_set": 1, "start_event": 2, "stop_event": 19},
            {"chip": "fh", "name": "freehit", "status": "available", "chip_set": 2, "start_event": 20, "stop_event": 38},
        ],
    }
    sol = solve_multi_period_fpl(prep_data(my_data, opts), opts)[0]
    plan = serialize_transfer_plan(
        sol,
        champion="test_model",
        horizon=4,
        next_gw=18,
        decay_base=0.85,
        booked_chips={"use_fh": [19, 20]},
    )

    weeks = {int(w["gw"]): w for w in plan["weeks"]}
    assert weeks[18]["chip"] is None
    assert weeks[19]["chip"] == "FH"
    assert weeks[20]["chip"] == "FH"
    assert weeks[21]["chip"] is None
    assert weeks[19]["ft_used"] == 0.0
    assert weeks[20]["ft_used"] == 0.0
    assert weeks[19]["ft_after"] == weeks[19]["ft"]
    assert weeks[20]["ft_after"] == weeks[20]["ft"]
    assert 16 in weeks[19]["squad_ids"]
    assert 16 in weeks[20]["squad_ids"]
    assert 16 not in weeks[21]["squad_ids"]

    # Combine 4 chips across Set 1 + Set 2 in one solve: FH [19, 20] + TC [18, 21]
    opts_multi = dict(opts)
    opts_multi["use_tc"] = [18, 21]
    opts_multi["chip_limits"] = {"fh": 2, "tc": 2}
    my_data_multi = dict(my_data)
    my_data_multi["chips"] = [
        *my_data["chips"],
        {"chip": "tc", "name": "3xc", "status": "available", "chip_set": 1, "start_event": 1, "stop_event": 19},
        {"chip": "tc", "name": "3xc", "status": "available", "chip_set": 2, "start_event": 20, "stop_event": 38},
    ]
    sol_multi = solve_multi_period_fpl(prep_data(my_data_multi, opts_multi), opts_multi)[0]
    plan_multi = serialize_transfer_plan(
        sol_multi,
        champion="test_model",
        horizon=4,
        next_gw=18,
        decay_base=0.85,
        booked_chips={"use_fh": [19, 20], "use_tc": [18, 21]},
    )
    weeks_multi = {int(w["gw"]): w for w in plan_multi["weeks"]}
    assert weeks_multi[18]["chip"] == "TC"
    assert weeks_multi[19]["chip"] == "FH"
    assert weeks_multi[20]["chip"] == "FH"
    assert weeks_multi[21]["chip"] == "TC"
    tc_picks = sol_multi["picks"][sol_multi["picks"]["week"].isin([18, 21])]
    assert (tc_picks["chip"] == "TC").all()
    assert plan_multi["meta"]["total_xp"] == pytest.approx(sum(w["xp"] for w in plan_multi["weeks"]), abs=0.05)

    # prep_data rejects active chip conflicting with booked chip in same GW or same Chip Set
    conflict_opts_gw = dict(opts, use_bb=[18], use_fh=[])
    conflict_my_data = {
        "picks": my_data["picks"],
        "transfers": {"bank": 50, "limit": 1, "made": 0},
        "chips": [{"name": "freehit", "status_for_entry": "active"}],
    }
    with pytest.raises(ValueError, match="conflicts with booked use_bb"):
        prep_data(conflict_my_data, conflict_opts_gw)

    conflict_opts_set = dict(opts, use_fh=[19])
    with pytest.raises(ValueError, match="Chip Set 1"):
        prep_data(conflict_my_data, conflict_opts_set)

    # _resolve_chip_limits does not inflate pre-existing chip_limits or clobber 2-set use_fh
    resolved = _resolve_chip_limits(
        {
            "use_fh": [14, 20],
            "enabled_chip_windows": [{"chip": "bb", "chip_set": 1, "gws": [12, 13]}],
        },
        {"bb": 1, "fh": 1},
        {"fh": [14, 20]},
        {},
    )
    assert resolved["bb"] == 1
    assert resolved["fh"] == 2


def test_live_milp_capped_xmins_risk_ramp_and_binary_fallback(tmp_path: Path) -> None:
    from solver.solver import _is_strategic_solver_options

    assert _is_strategic_solver_options({"xmins_ramp_width": 30.0}) is True

    data = dataset()
    planner = Planner(data)
    planner.change_horizon(6, 6)
    processed = tmp_path / "processed"
    processed.mkdir()
    players = [{"id": row["id"], "position_id": row["pos_id"], "now_cost": 50} for row in data["players"]]
    pd.DataFrame(players).to_parquet(processed / "players.parquet")
    paths = PlannerPaths(tmp_path / "dataset.json", processed, tmp_path / "storage")
    base_options = solver_options(planner, paths)

    # Interior xMins on starters & bench (with num_transfers=0):
    # - DEFs 5..7 (3 required starters): 50m (ramp penalty = 5.0, cover = 0.5)
    # - MIDs 8..12 (5 starters): 60m (ramp penalty = 5/3 = 1.67, cover = 5/6 = 0.8333)
    # - GK 1..2, DEFs 3..4, FWDs 13..15: 90m (penalty = 0.0, cover = 1.0)
    # Make 5..12 high xP (20.0) and 3,4,13..15 low xP (2.0) so 5..12 always start in both ramp & binary.
    proj_rows = []
    for row in data["players"]:
        pid = int(row["id"])
        pts = 20.0 if 5 <= pid <= 12 or pid == 1 else 2.0
        if pid in (5, 6, 7):
            xmins = 50.0
        elif 8 <= pid <= 12:
            xmins = 60.0
        else:
            xmins = 90.0
        proj_rows.append(
            {
                "ID": pid,
                "Name": row["name"],
                "Pos": row["pos"],
                "Price": row["price"],
                "Team": f"Club{row['team_id']}",
                "6_Pts": pts,
                "6_xMins": xmins,
            }
        )
    projection_path = tmp_path / "projections_ramp.csv"
    pd.DataFrame(proj_rows).to_csv(projection_path, index=False)

    bootstrap: dict[str, Any] = {
        "elements": [
            {
                "id": row["id"],
                "web_name": row["name"],
                "team": row["team_id"],
                "element_type": row["pos_id"],
                "now_cost": 50,
            }
            for row in data["players"]
        ],
        "teams": [{"id": club, "name": f"Club{club}", "short_name": f"C{club}"} for club in range(5)],
        "events": [{"id": 6, "is_next": True, "finished": False}],
        "element_types": [
            {"id": pos, "singular_name_short": label, "squad_min_play": low, "squad_max_play": high, "squad_select": count}
            for pos, label, low, high, count in [(1, "GKP", 1, 1, 2), (2, "DEF", 3, 5, 5), (3, "MID", 2, 5, 5), (4, "FWD", 1, 3, 3)]
        ],
    }
    base_options.update(
        fpl_bootstrap=bootstrap,
        fpl_fixtures=[],
        projections_path=str(projection_path),
        override_next_gw=6,
        xmin_lb=0,
        keep_top_ev_percent=100,
        secs=5,
        verbose=False,
        num_transfers=0,
    )
    my_data = build_my_data_from_parent_state(base_options["parent_state"], processed)

    # 1. Default F3 [35m, 65m] ramp (starter_xmins_penalty=4.0, outfield_unified min=11)
    ramp_opts = apply_scenario_arm(base_options, ARM_STRATEGIC)
    ramp_sol = solve_multi_period_fpl(prep_data(my_data, ramp_opts), ramp_opts)[0]
    audit = ramp_sol["strategic_audit"]
    assert audit["parameters"]["xmins_ramp_width"] == 30.0
    assert audit["parameters"]["starter_xmins_penalty"] == 4.0
    assert audit["parameters"]["bench_cover_mode"] == "outfield_unified"
    assert audit["parameters"]["bench_cover_min"] == 11
    pen_by_id = {e["player_id"]: e["penalty"] for e in audit["sub_floor_starters"]}
    assert pen_by_id[5] == pytest.approx(2.0, abs=1e-2)
    assert pen_by_id[8] == pytest.approx(4.0 / 6.0, abs=1e-2)
    # Outfield only (excludes GKs 1, 2): 5 nailed (3,4,13,14,15) + 3*(0.5) + 5*(5/6) = 10.6667; DEF = 3.5 (<4 -> 0.5)
    # Unified slack = max(11 - 10.6667, 0.5) = 0.5 -> penalty 0.75
    assert len(audit["bench_cover_shortfalls"]) == 1
    assert audit["bench_cover_shortfalls"][0]["penalty"] == pytest.approx(0.75, abs=1e-2)
    assert audit["weeks"][6]["bench_cover_nailed"] == 5
    assert audit["weeks"][6]["bench_cover_effective"] == pytest.approx(5 + 1.5 + 25.0 / 6.0, abs=1e-2)

    # 2. F3 binary step (xmins_ramp_width=0.0)
    bin_opts = apply_scenario_arm(base_options, ARM_STRATEGIC, strategic_options={"xmins_ramp_width": 0.0})
    bin_sol = solve_multi_period_fpl(prep_data(my_data, bin_opts), bin_opts)[0]
    bin_audit = bin_sol["strategic_audit"]
    assert bin_audit["parameters"]["xmins_ramp_width"] == 0.0
    bin_pen_by_id = {e["player_id"]: e["penalty"] for e in bin_audit["sub_floor_starters"]}
    assert bin_pen_by_id[5] == pytest.approx(4.0, abs=1e-2)
    assert bin_pen_by_id[8] == pytest.approx(4.0, abs=1e-2)
    # Outfield nailed: 5/11 (gap 6) and DEF 2/4 (-2) + MID 0/3 (-3) + FWD 3/2 (0) = 5 -> unified slack 6, penalty 9.0
    assert len(bin_audit["bench_cover_shortfalls"]) == 1
    assert bin_audit["bench_cover_shortfalls"][0]["nailed_count"] == 5
    assert bin_audit["bench_cover_shortfalls"][0]["effective_cover"] == pytest.approx(5.0, abs=1e-2)
    assert bin_audit["bench_cover_shortfalls"][0]["penalty"] == pytest.approx(9.0, abs=1e-2)
    assert bin_audit["bench_cover_shortfalls"][0]["pos_shortfalls"] == {"DEF": 2.0, "MID": 3.0}

    # 3. Legacy 15-player cover mode + 10.0 penalty backward compatibility
    legacy_opts = apply_scenario_arm(
        base_options,
        ARM_STRATEGIC,
        strategic_options={"starter_xmins_penalty": 10.0, "bench_cover_mode": "legacy_15", "bench_cover_min": 12},
    )
    legacy_sol = solve_multi_period_fpl(prep_data(my_data, legacy_opts), legacy_opts)[0]
    legacy_audit = legacy_sol["strategic_audit"]
    assert legacy_audit["bench_cover_shortfalls"] == []
    assert legacy_audit["weeks"][6]["bench_cover_nailed"] == 7
    assert legacy_audit["weeks"][6]["bench_cover_effective"] == pytest.approx(7 + 1.5 + 25.0 / 6.0, abs=1e-2)


def _solve_f3_synthetic(
    tmp_path: Path,
    *,
    xmins_by_id: dict[int, float] | None = None,
    pts_by_id: dict[int, float] | None = None,
    extra_players: list[dict[str, Any]] | None = None,
    extra_opts: dict[str, Any] | None = None,
    strategic_overrides: dict[str, Any] | None = None,
    horizon: int = 1,
) -> tuple[dict[str, Any], dict[str, Any]]:
    data = dataset()
    if extra_players:
        data["players"].extend(extra_players)
    planner = Planner(data)
    planner.change_horizon(6, 6 + horizon - 1)
    processed = tmp_path / "processed"
    processed.mkdir(parents=True, exist_ok=True)
    players = [{"id": row["id"], "position_id": row["pos_id"], "now_cost": 50} for row in data["players"]]
    pd.DataFrame(players).to_parquet(processed / "players.parquet")
    paths = PlannerPaths(tmp_path / "dataset.json", processed, tmp_path / "storage")
    base_options = solver_options(planner, paths)

    gws = list(range(6, 6 + horizon))
    proj_rows = []
    for row in data["players"]:
        pid = int(row["id"])
        rec: dict[str, Any] = {
            "ID": pid,
            "Name": row["name"],
            "Pos": row["pos"],
            "Price": row["price"],
            "Team": f"Club{row['team_id']}",
        }
        for gw in gws:
            default_pts = float(row.get("projections", {}).get(f"gw{gw}", {}).get("total_xp", float(pid)))
            rec[f"{gw}_Pts"] = float((pts_by_id or {}).get(pid, default_pts))
            rec[f"{gw}_xMins"] = float((xmins_by_id or {}).get(pid, 90.0))
        proj_rows.append(rec)
    proj_path = tmp_path / "proj_f3.csv"
    pd.DataFrame(proj_rows).to_csv(proj_path, index=False)

    bootstrap: dict[str, Any] = {
        "elements": [
            {
                "id": row["id"],
                "web_name": row["name"],
                "team": row["team_id"],
                "element_type": row["pos_id"],
                "now_cost": 50,
            }
            for row in data["players"]
        ],
        "teams": [{"id": club, "name": f"Club{club}", "short_name": f"C{club}"} for club in range(5)],
        "events": [{"id": gw, "is_next": gw == 6, "finished": False} for gw in gws],
        "element_types": [
            {"id": pos, "singular_name_short": label, "squad_min_play": low, "squad_max_play": high, "squad_select": count}
            for pos, label, low, high, count in [(1, "GKP", 1, 1, 2), (2, "DEF", 3, 5, 5), (3, "MID", 2, 5, 5), (4, "FWD", 1, 3, 3)]
        ],
    }
    base_options.update(
        fpl_bootstrap=bootstrap,
        fpl_fixtures=[],
        projections_path=str(proj_path),
        override_next_gw=6,
        horizon=horizon,
        xmin_lb=0,
        keep_top_ev_percent=100,
        secs=10,
        verbose=False,
        **(extra_opts or {}),
    )
    opts = apply_scenario_arm(base_options, ARM_STRATEGIC, horizon=horizon, strategic_options=strategic_overrides)
    if extra_opts and "num_transfers" in extra_opts:
        opts["num_transfers"] = extra_opts["num_transfers"]
    my_data = build_my_data_from_parent_state(opts["parent_state"], processed)
    sol = solve_multi_period_fpl(prep_data(my_data, opts), opts)[0]
    return sol, opts


def test_f3_outfield_unified_cover_excludes_gk_and_enforces_positional_min_plus_1(tmp_path: Path) -> None:
    # Case A: 1+1 GKP strategy (1 nailed GK + 1 non-playing £4.0m GK) + 11 nailed outfield (4D/4M/3F) -> 0 penalty!
    case_a_xmins = {1: 90.0, 2: 0.0, 7: 0.0, 12: 0.0}
    sol_a, _ = _solve_f3_synthetic(
        tmp_path / "case_a",
        xmins_by_id=case_a_xmins,
        extra_opts={"num_transfers": 0},
    )
    audit_a = sol_a["strategic_audit"]
    assert audit_a["bench_cover_shortfalls"] == []
    assert audit_a["sub_floor_starters"] == []
    assert audit_a["total_slack_penalty"] == pytest.approx(0.0, abs=1e-6)
    assert audit_a["weeks"][6]["bench_cover_nailed"] == 11

    # Case B: #345 GKP loophole closed — 2 nailed GKs + 10 nailed outfield (3D, 4M, 3F) -> unified slack 1.0, penalty 1.5!
    case_b_xmins = {1: 90.0, 2: 90.0, 6: 0.0, 7: 0.0, 12: 0.0}
    case_b_pts = {1: 10.0, 2: 2.0, 3: 10.0, 4: 10.0, 5: 10.0, 6: 0.0, 7: 0.0, 8: 10.0, 9: 10.0, 10: 10.0, 11: 10.0, 12: 0.0, 13: 10.0, 14: 10.0, 15: 10.0}
    sol_b, _ = _solve_f3_synthetic(
        tmp_path / "case_b",
        xmins_by_id=case_b_xmins,
        pts_by_id=case_b_pts,
        extra_opts={"num_transfers": 0},
    )
    audit_b = sol_b["strategic_audit"]
    assert len(audit_b["bench_cover_shortfalls"]) == 1
    assert audit_b["bench_cover_shortfalls"][0]["nailed_count"] == 10
    assert audit_b["bench_cover_shortfalls"][0]["penalty"] == pytest.approx(1.5, abs=1e-2)
    assert audit_b["bench_cover_shortfalls"][0]["pos_shortfalls"] == {"DEF": 1.0}
    # Not double-counted (outfield gap=1, DEF gap=1 -> max(1, 1)=1, NOT 2)
    assert audit_b["weeks"][6]["bench_cover_slack"] == pytest.approx(1.0, abs=1e-2)

    # Case C: 11 nailed outfield but unbalanced (5D, 5M, 1F) -> FWD pos_shortfall=1.0 -> penalty 1.5!
    case_c_xmins = {1: 90.0, 2: 0.0, 14: 0.0, 15: 0.0}
    case_c_pts = {**{i: 10.0 for i in range(1, 14)}, 2: 0.0, 14: 0.0, 15: 0.0}
    sol_c, _ = _solve_f3_synthetic(
        tmp_path / "case_c",
        xmins_by_id=case_c_xmins,
        pts_by_id=case_c_pts,
        extra_opts={"num_transfers": 0},
    )
    audit_c = sol_c["strategic_audit"]
    assert len(audit_c["bench_cover_shortfalls"]) == 1
    assert audit_c["bench_cover_shortfalls"][0]["nailed_count"] == 11
    assert audit_c["bench_cover_shortfalls"][0]["penalty"] == pytest.approx(1.5, abs=1e-2)
    assert audit_c["bench_cover_shortfalls"][0]["pos_shortfalls"] == {"FWD": 1.0}


def test_f3_gk_starter_risk_and_injured_gk_friction_waiver(tmp_path: Path) -> None:
    # 1. Starting GK at 50m incurs 2.0 penalty while 0m bench GK incurs 0.0 on normal week
    sol_norm, _ = _solve_f3_synthetic(
        tmp_path / "gk_norm",
        xmins_by_id={1: 50.0, 2: 0.0},
        pts_by_id={1: 20.0, 2: 0.0},
        extra_opts={"num_transfers": 0},
    )
    sub_norm = {e["player_id"]: e["penalty"] for e in sol_norm["strategic_audit"]["sub_floor_starters"]}
    assert sub_norm == {1: pytest.approx(2.0, abs=1e-2)}

    # 2. On Bench Boost, both GKs score and bench 0m GK DOES incur 4.0 starter risk penalty
    sol_bb_gk, _ = _solve_f3_synthetic(
        tmp_path / "gk_bb",
        xmins_by_id={1: 50.0, 2: 0.0},
        pts_by_id={1: 20.0, 2: 0.0},
        extra_opts={"num_transfers": 0, "use_bb": [6]},
    )
    sub_bb = {e["player_id"]: e["penalty"] for e in sol_bb_gk["strategic_audit"]["sub_floor_starters"]}
    assert sub_bb == {1: pytest.approx(2.0, abs=1e-2), 2: pytest.approx(4.0, abs=1e-2)}

    # 3. Injured-GK friction waiver: both owned GKs < 65m -> buying GK 17 incurs 0 friction; healthy backup GK -> penalized
    extra_gk = {
        "id": 17,
        "name": "Player 17",
        "pos_id": 1,
        "pos": "G",
        "team_id": 1,
        "price": 5.0,
        "selling_price": 4.5,
        "projections": {"gw6": {"total_xp": 8.0, "xmins": 90.0, "p_appear": 1.0}},
    }
    sol_waived, _ = _solve_f3_synthetic(
        tmp_path / "gk_waived",
        xmins_by_id={1: 0.0, 2: 0.0},
        pts_by_id={1: 0.0, 2: 0.0, 17: 8.0},
        extra_players=[extra_gk],
        extra_opts={"booked_transfers": [{"gw": 6, "transfer_in": 17, "transfer_out": 1}]},
    )
    assert sol_waived["strategic_audit"]["parameters"]["gk_waived_next_gw"] is True
    assert sol_waived["strategic_audit"]["gk_transfers_penalized"] == []

    sol_penalized, _ = _solve_f3_synthetic(
        tmp_path / "gk_penalized",
        xmins_by_id={1: 0.0, 2: 90.0},
        pts_by_id={1: 0.0, 2: 5.0, 17: 8.0},
        extra_players=[extra_gk],
        extra_opts={"booked_transfers": [{"gw": 6, "transfer_in": 17, "transfer_out": 1}]},
    )
    assert sol_penalized["strategic_audit"]["parameters"]["gk_waived_next_gw"] is False
    assert len(sol_penalized["strategic_audit"]["gk_transfers_penalized"]) == 1


def test_f3_chip_waivers_bb_and_fh_fixed_and_variable_windows(tmp_path: Path) -> None:
    # 1. BB waives bench cover (10 nailed outfield -> 0 bench shortfall), keeps starter risk active (pid 5 @ 50m -> 2.0)
    sol_bb, _ = _solve_f3_synthetic(
        tmp_path / "bb",
        xmins_by_id={2: 90.0, 5: 50.0, 6: 0.0, 7: 0.0, 12: 0.0},
        pts_by_id={5: 20.0, 6: 0.0, 7: 0.0, 12: 0.0},
        extra_opts={"num_transfers": 0, "use_bb": [6]},
    )
    audit_bb = sol_bb["strategic_audit"]
    assert audit_bb["weeks"][6]["bb_cover_waived"] is True
    assert audit_bb["bench_cover_shortfalls"] == []
    assert any(e["player_id"] == 5 and e["penalty"] == pytest.approx(2.0, abs=1e-2) for e in audit_bb["sub_floor_starters"])

    # 2. FH (fixed use_fh=[6] AND variable enabled_chip_windows) waives def stack & applies 0.5 light_outfield cover
    fh_extras = [
        {
            "id": 17,
            "name": "Player 17",
            "pos_id": 2,
            "pos": "D",
            "team_id": 0,
            "price": 5.0,
            "selling_price": 5.0,
            "projections": {"gw6": {"total_xp": 25.0, "xmins": 90.0}, "gw7": {"total_xp": 2.0, "xmins": 90.0}},
        },
        {
            "id": 18,
            "name": "Player 18",
            "pos_id": 2,
            "pos": "D",
            "team_id": 0,
            "price": 5.0,
            "selling_price": 5.0,
            "projections": {"gw6": {"total_xp": 25.0, "xmins": 90.0}, "gw7": {"total_xp": 2.0, "xmins": 90.0}},
        },
    ]
    # 3 Club0 DEFs (5, 17, 18) all start on FH with high xP; MID 12 & FWDs 14, 15 have 0m & 0 xP -> max 10 outfield nailed < 11
    fh_xmins = {12: 0.0, 14: 0.0, 15: 0.0}
    fh_pts = {5: 25.0, 17: 25.0, 18: 25.0, 12: 0.0, 14: 0.0, 15: 0.0}
    for case_name, horizon, chip_opts in (
        ("fh_fixed", 1, {"use_fh": [6]}),
        ("fh_window", 2, {"use_fh": [], "enabled_chip_windows": [{"chip": "fh", "chip_set": 1, "gws": [6, 7]}]}),
    ):
        sol_fh, _ = _solve_f3_synthetic(
            tmp_path / case_name,
            xmins_by_id=fh_xmins,
            pts_by_id=fh_pts,
            extra_players=fh_extras,
            extra_opts=chip_opts,
            horizon=horizon,
        )
        audit_fh = sol_fh["strategic_audit"]
        assert sol_fh["statistics"][6]["chip"] == "FH"
        assert audit_fh["weeks"][6]["fh_cover_mode"] == "light_outfield"
        assert audit_fh["def_stack_breaches"] == []
        gw6_cover = [e for e in audit_fh["bench_cover_shortfalls"] if e["gw"] == 6]
        assert len(gw6_cover) == 1
        assert gw6_cover[0]["mode"] == "light_outfield"
        assert gw6_cover[0]["penalty"] == pytest.approx(0.5, abs=1e-2)


def test_f3_planner_accepts_two_hit_strategic_recommendation() -> None:
    data = dataset()
    for extra_id, pos_id, pos_code, team_id in ((17, 2, "D", 2), (18, 3, "M", 0)):
        data["players"].append(
            {
                "id": extra_id,
                "name": f"Player {extra_id}",
                "pos_id": pos_id,
                "pos": pos_code,
                "team_id": team_id,
                "price": 5.0,
                "selling_price": 5.0,
                "projections": {f"gw{gw}": {"total_xp": 8.0, "xmins": 90.0, "p_appear": 1.0} for gw in range(6, 12)},
            }
        )
    planner = Planner(data)
    planner.change_horizon(6, 6)
    snap = planner.snapshot()
    # 3 transfers with 1 FT = 2 paid hits in GW6; sell Club0 (5) + Club2 (7, 12), buy Club2 (16, 17) + Club0 (18)
    two_hit_plan = {
        "meta": {"next_gw": 6, "horizon": 1},
        "weeks": [
            {
                "gw": 6,
                "buy": [{"id": 16}, {"id": 17}, {"id": 18}],
                "sell": [{"id": 5}, {"id": 7}, {"id": 12}],
            }
        ],
    }
    assert planner.accept_recommendations(
        {"strategic": two_hit_plan, "unconstrained": two_hit_plan, "no_hit": two_hit_plan},
        snap,
        planner.data_digest,
    )
    w6_strat = planner.week(6)
    assert w6_strat["hits"] == 2
    assert w6_strat["complete"] is True
    assert w6_strat["conflicts"] == []

    planner.reset("unconstrained")
    assert any("Unconstrained" in c for c in planner.week(6)["conflicts"])
    planner.reset("no_hit")
    assert any("No Hit" in c for c in planner.week(6)["conflicts"])


def test_f3_promotion_replay_firewall_untouched() -> None:
    from backtesting.rolling_replay import get_strategic_replay_options
    from solver.xmins_risk import DEFAULT_BENCH_COVER_MIN, DEFAULT_STARTER_XMINS_PENALTY

    assert DEFAULT_STARTER_XMINS_PENALTY == 10.0
    assert DEFAULT_BENCH_COVER_MIN == 12
    replay_opts = get_strategic_replay_options(6, rules_version="2025-26")
    assert replay_opts["starter_xmins_penalty"] == 10.0
    assert replay_opts["bench_cover_min"] == 12
    assert replay_opts["weekly_hit_limit"] == 1
    for live_only_key in (
        "bench_cover_mode",
        "include_gk_starter_risk",
        "gk_waive_if_injured",
        "bb_waive_bench_cover",
        "fh_bench_cover_mode",
        "fh_waive_def_stack",
    ):
        assert live_only_key not in replay_opts


def test_f3_legacy_planner_state_auto_upgrades_and_preserves_custom_overrides() -> None:
    from dashboard.planner import digest
    from solver.scenarios import normalize_strategic_options

    # Explicit normalize_strategic_options continues honoring legacy values verbatim
    explicit_norm = normalize_strategic_options({"starter_xmins_penalty": 10.0, "bench_cover_min": 12})
    assert explicit_norm["starter_xmins_penalty"] == 10.0
    assert explicit_norm["bench_cover_min"] == 12

    data = dataset()
    base = Planner(data)
    legacy_defaults = {
        "hit_friction": 1.8,
        "starter_xmins_floor": 65.0,
        "starter_xmins_penalty": 10.0,
        "xmins_ramp_width": 30.0,
        "bench_cover_min": 12,
        "bench_cover_xmins": 65.0,
        "bench_cover_penalty": 1.5,
        "def_stack_cap": 2,
        "def_stack_penalty": 1.2,
        "gk_transfer_friction": 1.5,
    }
    # 1. Pre-F3 persisted state with old defaults auto-upgrades and invalidates cached pre-F3 recs
    state_v0 = {
        **base.state,
        "strategic_options": dict(legacy_defaults),
        "recommendations": {
            "strategic": {
                "plan": {"weeks": [{"gw": gw} for gw in range(6, 12)]},
                "data_digest": base.data_digest,
                "start": base.state["start"],
                "end": base.state["end"],
                "applicable": True,
                "strategic_digest": digest(DEFAULT_STRATEGIC_OPTIONS),
                "model": base.state.get("model"),
            }
        },
    }
    upgraded = Planner(data, state_v0)
    assert upgraded.state["strategic_options"] == DEFAULT_STRATEGIC_OPTIONS
    assert upgraded.recommendation_valid() is False

    # 2. Pre-F3 state with custom tweaks preserves custom values while upgrading untouched old defaults
    state_custom = {
        **base.state,
        "strategic_options": {
            "hit_buffer": 2.5,
            "starter_xmins_penalty": 10.0,
            "bench_cover_min": 12,
            "def_stack_cap": 1,
        },
    }
    custom_planner = Planner(data, state_custom)
    assert custom_planner.state["strategic_options"]["hit_friction"] == 2.5
    assert custom_planner.state["strategic_options"]["def_stack_cap"] == 1
    assert custom_planner.state["strategic_options"]["starter_xmins_penalty"] == 4.0
    assert custom_planner.state["strategic_options"]["bench_cover_min"] == 11
    assert custom_planner.state["strategic_options"]["bench_cover_mode"] == "outfield_unified"
    assert custom_planner.state["strategic_options"]["include_gk_starter_risk"] is True
    assert custom_planner.state["strategic_options"]["bb_waive_bench_cover"] is True
    assert custom_planner.state["strategic_options"]["fh_bench_cover_mode"] == "light_outfield"
    assert custom_planner.state["strategic_options"]["fh_waive_def_stack"] is True

    # Non-default pre-F3 starter penalty / bench cover values stay preserved too
    state_custom_pen = {
        **base.state,
        "strategic_options": {"starter_xmins_penalty": 8.0, "bench_cover_min": 13},
    }
    custom_pen_planner = Planner(data, state_custom_pen)
    assert custom_pen_planner.state["strategic_options"]["starter_xmins_penalty"] == 8.0
    assert custom_pen_planner.state["strategic_options"]["bench_cover_min"] == 13

    # 3. F3-aware state opting into legacy_15 + 10.0 + 12 stays untouched
    state_f3_legacy_mode = {
        **base.state,
        "strategic_options": {
            "bench_cover_mode": "legacy_15",
            "bench_cover_min": 12,
            "starter_xmins_penalty": 10.0,
        },
    }
    explicit_planner = Planner(data, state_f3_legacy_mode)
    assert explicit_planner.state["strategic_options"]["bench_cover_mode"] == "legacy_15"
    assert explicit_planner.state["strategic_options"]["bench_cover_min"] == 12
    assert explicit_planner.state["strategic_options"]["starter_xmins_penalty"] == 10.0


def test_f3_cli_underscore_and_legacy_aliases_preserve_existing_live_settings() -> None:
    from solver.live_ft_policy import DEFAULT_LIVE_FT_OPTIONS

    live_settings = {
        "datasource": "glm_def_l10_sup_k8",
        "horizon": 10,
        "decay_base": 0.85,
        "vcap_weight": 0.1,
        "bench_weights": {"0": 0.03, "1": 0.21, "2": 0.06, "3": 0.002},
        "itb_value": 0.08,
        "itb_loss_per_transfer": 0.05,
        "weekly_hit_limit": 1,
        "banned": [],
        "locked": [],
        "use_wc": [],
        "use_bb": [],
        "use_fh": [],
        "use_tc": [],
    }
    plan = {"meta": {"solver_objective": 15.0}, "summary": "Live Plan"}

    # 1. Single-arm CLI with underscore/legacy flags preserves all live settings and forwards F3 overrides
    with patch("commands.solve.load_settings", return_value=dict(live_settings)), \
         patch("commands.solve.execute_transfer_plan", return_value=plan) as mock_exec, \
         patch(
             "sys.argv",
             [
                 "commands.solve",
                 "--target_gw", "6",
                 "--starter_xmins_penalty", "8.0",
                 "--bench_cover_min", "13",
                 "--strategic_hit_buffer", "2.5",
                 "--strategic_gk_friction_penalty", "2.0",
                 "--use_bb", "8",
                 "--locked", "101",
             ],
         ):
        main()
        opts = mock_exec.call_args.args[0]
        assert opts["strategic_mode"] is True
        assert opts["weekly_hit_limit"] == 2
        assert opts["decay_base"] == 0.85
        assert opts["bench_weights"] == {"0": 0.03, "1": 0.21, "2": 0.06, "3": 0.002}
        assert opts["vcap_weight"] == 0.1
        assert opts["itb_value"] == 0.08
        assert opts["itb_loss_per_transfer"] == 0.05
        assert opts["ft_value_list"] == DEFAULT_LIVE_FT_OPTIONS["ft_value_list"]
        assert opts["ft_use_penalty"] == DEFAULT_LIVE_FT_OPTIONS["ft_use_penalty"]
        assert opts["ft_overflow_penalty"] == DEFAULT_LIVE_FT_OPTIONS["ft_overflow_penalty"]
        assert opts["use_bb"] == [8]
        assert opts["locked"] == [101]
        assert opts["horizon_scale"] == pytest.approx(1.4437, rel=1e-3)
        assert opts["strategic_options"]["starter_xmins_penalty"] == 8.0
        assert opts["strategic_options"]["bench_cover_min"] == 13
        assert opts["strategic_options"]["hit_friction"] == pytest.approx(2.5 * opts["horizon_scale"], rel=1e-3)
        assert opts["strategic_options"]["gk_transfer_friction"] == pytest.approx(2.0 * opts["horizon_scale"], rel=1e-3)

    # 2. --scenarios CLI forwards underscore/legacy overrides + chips intact
    scenarios_payload = {
        "scenarios": [
            {
                "name": "Strategic",
                "rank": 1,
                "horizon_egs": 100.0,
                "plan": {"meta": {"solver_objective": 10.0}, "weeks": [], "summary": "S"},
            }
        ]
    }
    with patch("commands.solve.load_settings", return_value=dict(live_settings)), \
         patch("commands.transfer_plan_scenarios.execute_transfer_plan_scenarios", return_value=scenarios_payload) as mock_scen, \
         patch(
             "sys.argv",
             [
                 "commands.solve",
                 "--scenarios",
                 "--target_gw", "6",
                 "--starter_xmins_penalty", "8.0",
                 "--bench_cover_min", "13",
                 "--hit_buffer", "2.5",
                 "--use_fh", "10",
             ],
         ):
        main()
        scen_kwargs = mock_scen.call_args.kwargs
        assert scen_kwargs["booked_chips"]["use_fh"] == [10]
        assert scen_kwargs["strategic_options"]["starter_xmins_penalty"] == 8.0
        assert scen_kwargs["strategic_options"]["bench_cover_min"] == 13
        assert scen_kwargs["strategic_options"]["hit_friction"] == 2.5




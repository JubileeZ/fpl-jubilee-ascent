import pandas as pd
import pytest

from pathlib import Path
from solver.scenarios import (
    ARM_NO_HIT,
    ARM_STRATEGIC,
    ARM_UNCONSTRAINED,
    DEFAULT_STRATEGIC_OPTIONS,
    DEFAULT_STRATEGIC_FT_SCHEDULE,
    effective_horizon_scale,
    annotate_plan_with_egs,
    apply_scenario_arm,
    compute_scenarios_digest,
    feasible_scenario_arms,
    rank_scenarios,
    scenario_arm_overrides,
)
from projections.expected_gw_score import PlayerGw


def test_unconstrained_allows_live_hits_without_start_pin() -> None:
    overrides = scenario_arm_overrides(ARM_UNCONSTRAINED, start_gw=5, free_transfer_bank=0)
    assert "num_transfers" not in overrides
    assert "no_transfer_gws" not in overrides
    assert overrides["weekly_hit_limit"] == 1
    assert overrides["hit_cost"] == 4.0


def test_no_hit_forbids_hits_for_whole_horizon() -> None:
    overrides = scenario_arm_overrides(ARM_NO_HIT, start_gw=5, free_transfer_bank=2)
    assert "num_transfers" not in overrides
    assert "no_transfer_gws" not in overrides
    assert overrides["weekly_hit_limit"] == 0
    assert overrides["hit_cost"] == 4.0


def test_effective_horizon_scale_discounting() -> None:
    # Baseline H=5 should be exactly 1.0
    assert effective_horizon_scale(5, decay_base=0.85, base_horizon=5) == pytest.approx(1.0, rel=1e-5)
    # H=1 discounted weeks = 1.0, base H=5 discounted weeks = sum(0.85^k for k in range(5)) == 3.70866875
    base_5_discounted = sum(0.85**k for k in range(5))
    assert effective_horizon_scale(1, decay_base=0.85, base_horizon=5) == pytest.approx(1.0 / base_5_discounted, rel=1e-4)
    # H=10 discounted weeks = sum(0.85^k for k in range(10))
    h10_discounted = sum(0.85**k for k in range(10))
    assert effective_horizon_scale(10, decay_base=0.85, base_horizon=5) == pytest.approx(h10_discounted / base_5_discounted, rel=1e-4)


def test_strategic_applies_variance_defaults_and_hit_hurdle() -> None:
    overrides = scenario_arm_overrides(ARM_STRATEGIC, start_gw=5, free_transfer_bank=2, horizon=5)
    assert "num_transfers" not in overrides
    assert "no_transfer_gws" not in overrides
    assert overrides["weekly_hit_limit"] == 2
    assert overrides["hit_cost"] == 4.0
    assert overrides["ft_objective_mode"] == "terminal_v2"
    assert overrides["ft_use_penalty"] == 0.0
    assert overrides["spare_ft_hold_weight"] == 0.0
    assert overrides["ft_overflow_penalty"] == 0.0
    assert overrides["strategic_options"] == DEFAULT_STRATEGIC_OPTIONS
    assert overrides["ft_value_list"] == DEFAULT_STRATEGIC_FT_SCHEDULE

    # Test scaling at H=10: friction scales by scale(10), while FT schedule, hold weight & overflow pen stay unscaled (ADR 0065)
    overrides_h10 = scenario_arm_overrides(ARM_STRATEGIC, start_gw=5, free_transfer_bank=2, horizon=10)
    scale_10 = effective_horizon_scale(10, decay_base=0.85, base_horizon=5)
    assert overrides_h10["hit_friction"] == pytest.approx(1.8 * scale_10, rel=1e-3)
    assert overrides_h10["gk_transfer_friction"] == 0.0
    assert overrides_h10["ft_value_list"] == DEFAULT_STRATEGIC_FT_SCHEDULE
    assert overrides_h10["spare_ft_hold_weight"] == 0.0
    assert overrides_h10["ft_overflow_penalty"] == 0.0

    # Weekly penalties & F3 modes remain unscaled
    assert overrides_h10["starter_xmins_floor"] == 65.0
    assert overrides_h10["starter_xmins_penalty"] == 4.0
    assert overrides_h10["xmins_ramp_width"] == 30.0
    assert overrides_h10["include_gk_starter_risk"] is True
    assert overrides_h10["bench_cover_mode"] == "outfield_unified"
    assert overrides_h10["bench_cover_min"] == 11
    assert overrides_h10["def_stack_cap"] == 2
    assert overrides_h10["gk_waive_if_injured"] is True
    assert overrides_h10["bb_waive_bench_cover"] is True
    assert overrides_h10["fh_bench_cover_mode"] == "light_outfield"
    assert overrides_h10["fh_bench_cover_penalty"] == 0.5
    assert overrides_h10["fh_waive_def_stack"] is True

    base = {"weekly_hit_limit": 0}
    applied = apply_scenario_arm(
        base,
        ARM_STRATEGIC,
        start_gw=5,
        free_transfer_bank=2,
        horizon=5,
        strategic_options={"hit_friction": 3.0},
    )
    assert applied["weekly_hit_limit"] == 2
    assert applied["strategic_options"]["hit_friction"] == 3.0
    assert applied["strategic_options"]["starter_xmins_floor"] == 65.0
    assert applied["strategic_options"]["starter_xmins_penalty"] == 4.0
    assert applied["strategic_options"]["xmins_ramp_width"] == 30.0
    assert DEFAULT_STRATEGIC_OPTIONS["xmins_ramp_width"] == 30.0
    assert DEFAULT_STRATEGIC_OPTIONS["bench_cover_mode"] == "outfield_unified"


def test_both_arms_always_feasible() -> None:
    assert feasible_scenario_arms(0) == (ARM_STRATEGIC, ARM_UNCONSTRAINED, ARM_NO_HIT)
    assert feasible_scenario_arms(1) == (ARM_STRATEGIC, ARM_UNCONSTRAINED, ARM_NO_HIT)
    assert feasible_scenario_arms(5) == (ARM_STRATEGIC, ARM_UNCONSTRAINED, ARM_NO_HIT)


def test_apply_scenario_arm_clears_conflicting_pins() -> None:
    base = {"num_transfers": 2, "no_transfer_gws": [9], "weekly_hit_limit": 99, "hit_cost": 8}
    unconstrained = apply_scenario_arm(base, ARM_UNCONSTRAINED, start_gw=5, free_transfer_bank=2)
    assert "num_transfers" not in unconstrained
    assert "no_transfer_gws" not in unconstrained
    assert unconstrained["weekly_hit_limit"] == 1
    assert unconstrained["hit_cost"] == 4.0
    no_hit = apply_scenario_arm(base, ARM_NO_HIT, start_gw=5, free_transfer_bank=2)
    assert "num_transfers" not in no_hit
    assert "no_transfer_gws" not in no_hit
    assert no_hit["weekly_hit_limit"] == 0
    assert no_hit["hit_cost"] == 4.0


def test_apply_scenario_arm_idempotent_scaling_and_isolation() -> None:
    base = {"horizon": 10, "decay_base": 0.85}
    first_pass = apply_scenario_arm(base, ARM_STRATEGIC)
    first_hit = first_pass["strategic_options"]["hit_friction"]

    # Calling apply_scenario_arm again on the same options should yield identical uncompounded friction
    second_pass = apply_scenario_arm(first_pass, ARM_STRATEGIC)
    assert second_pass["strategic_options"]["hit_friction"] == pytest.approx(first_hit, rel=1e-5)

    # Reapplying another arm clears Strategic risk options and keeps shared FT policy.
    for arm in (ARM_UNCONSTRAINED, ARM_NO_HIT):
        options = apply_scenario_arm(second_pass, arm)
        assert options["ft_objective_mode"] == "terminal_v2"
        assert options["ft_value_list"] == DEFAULT_STRATEGIC_FT_SCHEDULE
        assert options["spare_ft_hold_weight"] == 0.0
        assert options["ft_overflow_penalty"] == 0.0
        assert options["ft_use_penalty"] == 0.0
        for key in DEFAULT_STRATEGIC_OPTIONS.keys() - {"spare_ft_hold_weight", "ft_overflow_penalty"}:
            assert options.get(key) is None


def test_unknown_arm_raises() -> None:
    with pytest.raises(ValueError, match="unknown"):
        scenario_arm_overrides("roll", start_gw=5, free_transfer_bank=1)


def test_rank_scenarios_uses_horizon_egs_not_solver_objective() -> None:
    ranked = rank_scenarios(
        [
            {
                "id": ARM_NO_HIT,
                "name": "No Hit",
                "horizon_egs": 100.0,
                "solver_objective": 400.0,
            },
            {
                "id": ARM_STRATEGIC,
                "name": "Strategic",
                "horizon_egs": 110.0,
                "solver_objective": 10.0,
            },
        ]
    )
    assert [row["id"] for row in ranked] == [ARM_STRATEGIC, ARM_NO_HIT]
    assert [row["rank"] for row in ranked] == [1, 2]


def test_rank_scenarios_ties_prefer_strategic() -> None:
    ranked = rank_scenarios(
        [
            {"id": ARM_NO_HIT, "name": "No Hit", "horizon_egs": 110.0},
            {"id": ARM_STRATEGIC, "name": "Strategic", "horizon_egs": 110.0},
        ]
    )
    assert [row["id"] for row in ranked] == [ARM_STRATEGIC, ARM_NO_HIT]


def test_annotate_plan_adds_expected_gw_score_and_auto_captain_alternatives() -> None:
    lineup = [1, 10, 11, 12, 13, 20, 21, 22, 23, 30, 31]
    players = {
        (1, 5): PlayerGw(1, 1, xp=2.0, p_appear=1.0),
        **{(pid, 5): PlayerGw(pid, 2, xp=2.0, p_appear=1.0) for pid in (10, 11, 12, 13)},
        **{(pid, 5): PlayerGw(pid, 3, xp=2.0, p_appear=1.0) for pid in (20, 21, 22, 23)},
        (30, 5): PlayerGw(30, 4, xp=9.0, p_appear=1.0),
        (31, 5): PlayerGw(31, 4, xp=2.0, p_appear=1.0),
    }
    plan = {
        "meta": {"solver_objective": 12.0, "next_gw": 5, "horizon": 1},
        "weeks": [
            {
                "gw": 5,
                "lineup_ids": lineup,
                "bench_ids": [],
                "captain_id": 30,
                "vice_id": 31,
                "hits": 1,
                "chip": None,
            }
        ],
    }
    annotated = annotate_plan_with_egs(plan, players, hit_cost=4.0)
    assert annotated["weeks"][0]["expected_gw_score"] == 34.0
    assert annotated["horizon_egs"] == 34.0
    assert annotated["auto_captain"]["auto_captain_id"] == 30
    assert annotated["auto_captain"]["auto_vice_id"] == 1


def test_compute_scenarios_digest_sensitivity(tmp_path: Path) -> None:
    p_dir = tmp_path / "processed"
    p_dir.mkdir()
    (p_dir / "players.parquet").write_bytes(b"players_v1")
    (p_dir / "user_picks.parquet").write_bytes(b"picks_v1")
    (p_dir / "user_state.parquet").write_bytes(b"state_v1")

    d1 = compute_scenarios_digest(
        processed_dir=p_dir,
        target_gw=5,
        horizon=6,
        champion="linear_baseline",
        booked_chips={"use_wc": [6]},
        gap=0.0,
    )
    # Same inputs -> identical digest
    d2 = compute_scenarios_digest(
        processed_dir=p_dir,
        target_gw=5,
        horizon=6,
        champion="linear_baseline",
        booked_chips={"use_wc": [6]},
        gap=0.0,
    )
    assert d1 == d2

    # Change parquet file -> changed digest
    (p_dir / "user_picks.parquet").write_bytes(b"picks_v2")
    d3 = compute_scenarios_digest(
        processed_dir=p_dir,
        target_gw=5,
        horizon=6,
        champion="linear_baseline",
        booked_chips={"use_wc": [6]},
        gap=0.0,
    )
    assert d1 != d3

    # Change gap -> changed digest
    d4 = compute_scenarios_digest(
        processed_dir=p_dir,
        target_gw=5,
        horizon=6,
        champion="linear_baseline",
        booked_chips={"use_wc": [6]},
        gap=0.01,
    )
    assert d3 != d4

    # Change spare_ft_hold_weight -> changed digest and normalize_strategic_options respects 0.15
    from solver.scenarios import normalize_strategic_options

    assert normalize_strategic_options({"spare_ft_hold_weight": 0.15})["spare_ft_hold_weight"] == 0.15
    d5 = compute_scenarios_digest(
        processed_dir=p_dir,
        target_gw=5,
        horizon=6,
        champion="linear_baseline",
        booked_chips={"use_wc": [6]},
        gap=0.01,
        strategic_options={"spare_ft_hold_weight": 0.15},
    )
    assert d4 != d5

    # normalize_strategic_options clamps negative xmins_ramp_width to 0.0, supports alias, and invalidates digest
    assert normalize_strategic_options({"xmins_ramp_width": -5.0})["xmins_ramp_width"] == 0.0
    assert normalize_strategic_options({"strategic_xmins_ramp_width": 15.0})["xmins_ramp_width"] == 15.0
    assert normalize_strategic_options({"include_gk_starter_risk": "false"})["include_gk_starter_risk"] is False
    assert normalize_strategic_options({"bench_cover_mode": "LEGACY_15"})["bench_cover_mode"] == "legacy_15"
    with pytest.raises(ValueError, match="bench_cover_mode"):
        normalize_strategic_options({"bench_cover_mode": "invalid_mode"})
    with pytest.raises(ValueError, match="boolean"):
        normalize_strategic_options({"include_gk_starter_risk": "maybe"})
    d6 = compute_scenarios_digest(
        processed_dir=p_dir,
        target_gw=5,
        horizon=6,
        champion="linear_baseline",
        booked_chips={"use_wc": [6]},
        gap=0.01,
        strategic_options={"spare_ft_hold_weight": 0.15, "xmins_ramp_width": 0.0},
    )
    assert d5 != d6
    d7 = compute_scenarios_digest(
        processed_dir=p_dir,
        target_gw=5,
        horizon=6,
        champion="linear_baseline",
        booked_chips={"use_wc": [6]},
        gap=0.01,
        strategic_options={"spare_ft_hold_weight": 0.15, "xmins_ramp_width": 0.0, "bench_cover_mode": "legacy_15"},
    )
    assert d6 != d7

    # starter_dnp_penalty defaults to 2.0 (ADR 0081 amendment #484), clamps negatives, honors aliases, and invalidates digest
    assert normalize_strategic_options({})["starter_dnp_penalty"] == 2.0
    assert normalize_strategic_options({"starter_dnp_penalty": -2.5})["starter_dnp_penalty"] == 0.0
    assert normalize_strategic_options({"strategic_starter_dnp_penalty": 2.0})["starter_dnp_penalty"] == 2.0
    assert normalize_strategic_options({"starter_start_risk_penalty": 3.0})["starter_dnp_penalty"] == 3.0
    assert normalize_strategic_options({"strategic_start_risk_penalty": 4.0})["starter_dnp_penalty"] == 4.0
    d8 = compute_scenarios_digest(
        processed_dir=p_dir,
        target_gw=5,
        horizon=6,
        champion="linear_baseline",
        booked_chips={"use_wc": [6]},
        gap=0.01,
        strategic_options={
            "spare_ft_hold_weight": 0.15,
            "xmins_ramp_width": 0.0,
            "bench_cover_mode": "legacy_15",
            "starter_dnp_penalty": 0.0,
        },
    )
    assert d7 != d8


def test_execute_transfer_plan_scenarios_reuses_cache(tmp_path: Path) -> None:
    from commands.transfer_plan_scenarios import execute_transfer_plan_scenarios
    p_dir = tmp_path / "processed"
    p_dir.mkdir()
    pd.DataFrame([{"id": 10, "status": "a"}]).to_parquet(p_dir / "players.parquet")
    pd.DataFrame([{"player_id": 10, "is_captain": True, "lineup_index": 11}]).to_parquet(p_dir / "user_picks.parquet")
    pd.DataFrame([{"free_transfers": 1, "bank": 0.0}]).to_parquet(p_dir / "user_state.parquet")

    scenarios_json = tmp_path / "scenarios.json"
    solution_json = tmp_path / "solution.json"

    call_count = 0

    def fake_solve(_options: dict, **_kwargs: object) -> dict:
        nonlocal call_count
        call_count += 1
        return {
            "meta": {"next_gw": 5, "horizon": 1},
            "weeks": [{"gw": 5, "lineup_ids": [10], "bench_ids": [], "hits": 0}],
        }

    # First call: runs solver (3 arms)
    res1 = execute_transfer_plan_scenarios(
        processed_dir=p_dir,
        target_gw=5,
        horizon=1,
        dataset={"players": [{"id": 10, "pos": "F", "projections": {"gw5": {"total_xp": 5.0, "xmins": 90.0}}}]},
        execute_plan=fake_solve,
        scenarios_path=scenarios_json,
        solution_path=solution_json,
    )
    assert call_count == 3
    assert res1["meta"]["status"] == "ok"
    assert res1["meta"]["data_digest"] is not None

    # Second call without changes: reuses cache without calling execute_plan!
    res2 = execute_transfer_plan_scenarios(
        processed_dir=p_dir,
        target_gw=5,
        horizon=1,
        dataset={"players": [{"id": 10, "pos": "F", "projections": {"gw5": {"total_xp": 5.0, "xmins": 90.0}}}]},
        execute_plan=fake_solve,
        scenarios_path=scenarios_json,
        solution_path=solution_json,
    )
    assert call_count == 3  # unchanged!
    assert res2["meta"]["data_digest"] == res1["meta"]["data_digest"]

    # Third call with force=True: re-runs solver
    execute_transfer_plan_scenarios(
        processed_dir=p_dir,
        target_gw=5,
        horizon=1,
        dataset={"players": [{"id": 10, "pos": "F", "projections": {"gw5": {"total_xp": 5.0, "xmins": 90.0}}}]},
        execute_plan=fake_solve,
        scenarios_path=scenarios_json,
        solution_path=solution_json,
        force=True,
    )
    assert call_count == 6



@pytest.mark.parametrize("arm", [ARM_STRATEGIC, ARM_UNCONSTRAINED, ARM_NO_HIT])
def test_live_ft_defaults_and_legacy_preset(arm: str) -> None:
    from solver.live_ft_policy import LEGACY_S0, apply_live_scenario_arm

    options = apply_live_scenario_arm({"horizon": 10, "ft_value": 1.5}, arm)
    assert options["ft_value"] == 0.0
    assert options["ft_value_list"] == {"2": 1.60, "3": 0.70, "4": 0.20, "5": 0.00}
    assert options["ft_use_penalty"] == 0.0
    assert options["ft_objective_mode"] == "terminal_v2"
    assert options["ft_overflow_penalty"] == 0.0
    assert options.get("itb_value", 0.0) == 0.0
    assert options.get("no_opposing_play", False) is False
    assert options.get("gk_transfer_friction", 0.0) == 0.0
    assert options["spare_ft_hold_weight"] == 0.0
    assert options["weekly_hit_limit"] == (0 if arm == ARM_NO_HIT else (2 if arm == ARM_STRATEGIC else 1))

    legacy = apply_live_scenario_arm({"horizon": 10}, arm, ft_options=LEGACY_S0)
    assert legacy["ft_objective_mode"] == "legacy_diff"
    assert legacy["ft_value_list"] == {"2": 2.4, "3": 1.44, "4": 0.72, "5": 0.24}
    assert legacy["ft_use_penalty"] == legacy["ft_overflow_penalty"] == 0.4


@pytest.mark.parametrize("arm", [ARM_STRATEGIC, ARM_UNCONSTRAINED, ARM_NO_HIT])
def test_objective_modifiers_require_strategic_opt_in(arm: str) -> None:
    from solver.live_ft_policy import apply_live_scenario_arm

    options = apply_live_scenario_arm(
        {"itb_value": 0.08, "ft_use_penalty": 0.15, "no_opposing_play": "penalty"},
        arm,
        strategic_options={"ft_overflow_penalty": 0.5, "gk_transfer_friction": 2.0},
    )
    strategic = arm == ARM_STRATEGIC
    assert options["itb_value"] == (0.08 if strategic else 0.0)
    assert options["ft_use_penalty"] == (0.15 if strategic else 0.0)
    assert options["ft_overflow_penalty"] == (0.5 if strategic else 0.0)
    assert (options.get("no_opposing_play") == "penalty") is strategic
    assert options.get("gk_transfer_friction", 0.0) == (2.0 if strategic else 0.0)
    assert options["hit_cost"] == 4.0


def test_gk_transfer_friction_opt_in_is_unscaled_across_horizons(tmp_path: Path) -> None:
    from solver.live_ft_policy import apply_live_scenario_arm, compute_live_scenarios_digest

    for horizon in (5, 10):
        strat = apply_live_scenario_arm(
            {"horizon": horizon, "decay_base": 0.85},
            ARM_STRATEGIC,
            strategic_options={"gk_transfer_friction": 1.5},
        )
        assert strat["gk_transfer_friction"] == pytest.approx(1.5, abs=1e-9)
        assert strat["strategic_options"]["gk_transfer_friction"] == pytest.approx(1.5, abs=1e-9)
        assert strat["gk_waive_if_injured"] is True

        unc = apply_live_scenario_arm(
            {"horizon": horizon, "decay_base": 0.85},
            ARM_UNCONSTRAINED,
            strategic_options={"gk_transfer_friction": 1.5},
        )
        assert unc.get("gk_transfer_friction", 0.0) == 0.0

    digest_kwargs = {
        "processed_dir": tmp_path,
        "target_gw": 17,
        "horizon": 10,
        "champion": "glm_def_l10_sup_k8",
    }
    d_base = compute_live_scenarios_digest(**digest_kwargs)
    d_cap5 = compute_live_scenarios_digest(**digest_kwargs, ft_options={"terminal_ft_discount_mode": "cap_5"})
    assert d_base != d_cap5
    assert (
        apply_live_scenario_arm({}, ARM_STRATEGIC, ft_options={"terminal_ft_discount_mode": "undiscounted"})[
            "terminal_ft_discount_mode"
        ]
        == "undiscounted"
    )


def test_terminal_ft_comparison_can_preserve_historical_coefficients() -> None:
    from solver.live_ft_policy import apply_live_scenario_arm

    settings = {"ft_use_penalty": 0.15, "ft_overflow_penalty": 0.50}
    live = apply_live_scenario_arm({}, ARM_NO_HIT, ft_options=settings)
    historical = apply_live_scenario_arm({}, ARM_NO_HIT, ft_options=settings, historical_comparison=True)
    assert live["ft_use_penalty"] == live["ft_overflow_penalty"] == 0.0
    assert all(historical[key] == value for key, value in settings.items())

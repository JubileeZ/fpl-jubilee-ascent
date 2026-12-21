"""Phase 1 audit tests for 10-GW FT objective mechanics, boundaries, and solver certification (#330)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from solver.solver import prep_data, solve_multi_period_fpl
from solver.utils import load_settings


def _build_audit_fixture(
    tmp_path: Path,
    *,
    next_gw: int = 1,
    horizon: int = 10,
    ft: int = 1,
    ft_base: int | None = None,
    itb_tenths: int = 0,
    extra_players: list[dict[str, Any]] | None = None,
    override_points: dict[tuple[int, int], float] | None = None,
    price_overrides: dict[int, tuple[int, int, int]] | None = None,
    chips: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build a self-contained deterministic FPL fixture with hand-calculable lineup xPts.

    Base 15-player squad:
      - IDs 1..2: GKP (starter #1 = 4.0 pts/GW, bench #2 = 0.0 pts/GW)
      - IDs 3..7: DEF (starters #3..#6 = 4.0 pts/GW, bench #7 = 0.0 pts/GW)
      - IDs 8..12: MID (starters #8..#11 = 4.0 pts/GW, bench #12 = 0.0 pts/GW)
      - IDs 13..15: FWD (captain #13 = 10.0 pts/GW, starter #14 = 4.0 pts/GW, bench #15 = 0.0 pts/GW)
    With vcap_weight=0, bench_weights=0, itb_value=0:
      - Normal XI + 2x captain = 10.0*2 + 10*4.0 = 60.0 pts/GW.
    """
    base_specs = [
        (1, "GK_A", "G", 1, 0, 5.0, 4.0, 90.0),
        (2, "GK_B", "G", 1, 1, 4.0, 0.0, 0.0),
        (3, "DEF_1", "D", 2, 0, 5.0, 4.0, 90.0),
        (4, "DEF_2", "D", 2, 1, 5.0, 4.0, 90.0),
        (5, "DEF_3", "D", 2, 2, 5.0, 4.0, 90.0),
        (6, "DEF_4", "D", 2, 3, 5.0, 4.0, 90.0),
        (7, "DEF_5", "D", 2, 4, 4.0, 0.0, 0.0),
        (8, "MID_1", "M", 3, 0, 6.0, 4.0, 90.0),
        (9, "MID_2", "M", 3, 2, 6.0, 4.0, 90.0),
        (10, "MID_3", "M", 3, 3, 6.0, 4.0, 90.0),
        (11, "MID_4", "M", 3, 4, 6.0, 4.0, 90.0),
        (12, "MID_5", "M", 3, 1, 4.5, 0.0, 0.0),
        (13, "FWD_C", "F", 4, 2, 10.0, 10.0, 90.0),
        (14, "FWD_2", "F", 4, 3, 7.0, 4.0, 90.0),
        (15, "FWD_3", "F", 4, 4, 4.5, 0.0, 0.0),
    ]
    players: list[dict[str, Any]] = [
        {
            "id": pid,
            "name": name,
            "pos": pos,
            "pos_id": pos_id,
            "team_id": club_id,
            "price": price,
            "base_pts": pts,
            "xmins": xmins,
        }
        for pid, name, pos, pos_id, club_id, price, pts, xmins in base_specs
    ]
    if extra_players:
        players.extend(extra_players)

    last_gw = min(38, next_gw + horizon - 1)
    gws = list(range(next_gw, last_gw + 1))
    override_points = override_points or {}
    price_overrides = price_overrides or {}

    rows: list[dict[str, Any]] = []
    elements: list[dict[str, Any]] = []
    for p in players:
        pid = int(p["id"])
        now_cost_tenths = price_overrides[pid][2] if pid in price_overrides else int(round(float(p["price"]) * 10))
        row: dict[str, Any] = {
            "ID": pid,
            "Name": p["name"],
            "Pos": p["pos"],
            "Price": now_cost_tenths / 10.0,
            "Team": f"Club{p['team_id']}",
        }
        for gw in gws:
            row[f"{gw}_Pts"] = float(override_points.get((pid, gw), p["base_pts"]))
            row[f"{gw}_xMins"] = float(p.get("xmins", 90.0))
        rows.append(row)
        elements.append(
            {
                "id": pid,
                "web_name": p["name"],
                "team": p["team_id"],
                "element_type": p["pos_id"],
                "now_cost": now_cost_tenths,
            }
        )

    tmp_path.mkdir(parents=True, exist_ok=True)
    projection_path = tmp_path / "projections.csv"
    pd.DataFrame(rows).to_csv(projection_path, index=False)

    bootstrap = {
        "elements": elements,
        "teams": [{"id": club, "name": f"Club{club}", "short_name": f"C{club}"} for club in range(6)],
        "events": [{"id": gw, "is_next": gw == next_gw, "finished": False} for gw in gws],
        "element_types": [
            {"id": pos, "singular_name_short": label, "squad_min_play": low, "squad_max_play": high, "squad_select": count}
            for pos, label, low, high, count in [(1, "GKP", 1, 1, 2), (2, "DEF", 3, 5, 5), (3, "MID", 2, 5, 5), (4, "FWD", 1, 3, 3)]
        ],
    }

    picks = []
    for idx in range(15):
        pid = base_specs[idx][0]
        default_cost = int(round(base_specs[idx][5] * 10))
        purchase_p, selling_p, _ = price_overrides.get(pid, (default_cost, default_cost, default_cost))
        picks.append(
            {
                "element": pid,
                "position": idx + 1,
                "purchase_price": purchase_p,
                "selling_price": selling_p,
                "is_captain": pid == 13,
                "is_vice_captain": pid == 8,
            }
        )

    my_data = {
        "picks": picks,
        "chips": list(chips or []),
        "transfers": {"bank": itb_tenths, "limit": ft if ft_base is None else ft_base, "made": 0 if ft_base is None else max(0, ft_base - ft)},
    }

    options = load_settings()
    options.update(
        {
            "horizon": horizon,
            "override_next_gw": next_gw,
            "fpl_bootstrap": bootstrap,
            "fpl_fixtures": [],
            "projections_path": str(projection_path),
            "xmin_lb": 0,
            "keep_top_ev_percent": 100,
            "ev_per_price_cutoff": 0,
            "secs": 30,
            "gap": 0.0,
            "mip_abs_gap": 0.01,
            "threads": 1,
            "parallel": "off",
            "random_seed": 42,
            "verbose": False,
            "objective": "decay",
            "decay_base": 0.85,
            "itb_value": 0.0,
            "itb_loss_per_transfer": 0.0,
            "vcap_weight": 0.0,
            "bench_weights": {0: 0.0, 1: 0.0, 2: 0.0, 3: 0.0},
            "ft_value": 1.5,
            "ft_value_list": {"2": 1.60, "3": 0.70, "4": 0.20, "5": 0.00},
            "ft_use_penalty": 0.15,
            "ft_overflow_penalty": 0.0,
            "spare_ft_hold_weight": 0.0,
            "hit_cost": 4.0,
            "weekly_hit_limit": 1,
            "chip_limits": {},
        }
    )
    data = prep_data(my_data, options)
    return data, options


@pytest.mark.parametrize(
    ("captain_dnp", "triple_captain", "expected"),
    [(None, False, 61.0), (0.0, False, 60.0), (0.5, True, 74.0)],
)
def test_vice_credit_depends_on_selected_captains_dnp(
    tmp_path: Path, captain_dnp: float | None, triple_captain: bool, expected: float,
) -> None:
    data, options = _build_audit_fixture(tmp_path, next_gw=38, horizon=1)
    options.pop("vcap_weight")
    options.update(force_captain_gws=[(13, 38)], force_vice_gws=[(8, 38)])
    data["merged_data"].loc[13, "38_xMins"] = 67.5
    if captain_dnp is not None:
        data["merged_data"].loc[13, "38_p_dnp"] = captain_dnp
    if triple_captain:
        options.update(chip_limits={"tc": 1}, forced_chip_gws={"tc": [38]})

    solution = solve_multi_period_fpl(data, options)[0]

    assert solution["score"] == pytest.approx(expected)


def test_invalid_ft_objective_mode_raises(tmp_path: Path) -> None:
    data, options = _build_audit_fixture(tmp_path, horizon=1)
    options["ft_objective_mode"] = "bogus_mode"
    with pytest.raises(ValueError, match="ft_objective_mode"):
        solve_multi_period_fpl(data, options)


@pytest.mark.parametrize(
    "horizon,expected_b_end,expected_v_raw",
    [
        (1, 2, 1.60),
        (6, 5, 2.50),
        (10, 5, 2.50),
    ],
)
def test_terminal_v2_prices_terminal_bank_once_across_horizons(
    tmp_path: Path,
    horizon: int,
    expected_b_end: int,
    expected_v_raw: float,
) -> None:
    data, options = _build_audit_fixture(tmp_path, next_gw=1, horizon=horizon, ft=1)
    options["ft_objective_mode"] = "terminal_v2"
    sol = solve_multi_period_fpl(data, options)[0]

    gamma = 0.85
    expected_xp_term = sum((gamma**k) * 60.0 for k in range(horizon))
    expected_ft_term = (gamma**horizon) * expected_v_raw
    expected_obj = expected_xp_term + expected_ft_term

    assert sol["score"] == pytest.approx(expected_obj, abs=1e-6)
    audit = sol["ft_objective_audit"]
    assert audit["ft_objective_mode"] == "terminal_v2"
    assert audit["terminal_ft_state"] == expected_b_end
    assert audit["terminal_ft_raw_value"] == pytest.approx(expected_v_raw, abs=1e-6)
    assert audit["terminal_ft_weight"] == pytest.approx(gamma**horizon, abs=1e-9)
    assert audit["terminal_ft_contribution"] == pytest.approx(expected_ft_term, abs=1e-6)
    assert audit["c_use_total_raw"] == pytest.approx(0.0, abs=1e-9)
    assert audit["c_waste_total_raw"] == pytest.approx(0.0, abs=1e-9)


def test_terminal_v2_regular_objective_uses_gamma_one(tmp_path: Path) -> None:
    data, options = _build_audit_fixture(tmp_path, next_gw=1, horizon=4, ft=1)
    options["ft_objective_mode"] = "terminal_v2"
    options["objective"] = "regular"
    sol = solve_multi_period_fpl(data, options)[0]

    # b_1=1 -> b_5=5 => V(5)=2.50 with weight 1.0^4 = 1.0
    expected_obj = 4 * 60.0 + 2.50
    assert sol["score"] == pytest.approx(expected_obj, abs=1e-6)
    assert sol["ft_objective_audit"]["terminal_ft_weight"] == pytest.approx(1.0, abs=1e-9)


def test_legacy_diff_vs_terminal_v2_exact_residual_on_10gw_roll(tmp_path: Path) -> None:
    data_leg, opt_leg = _build_audit_fixture(tmp_path, next_gw=1, horizon=10, ft=1)
    opt_leg["ft_objective_mode"] = "legacy_diff"
    sol_leg = solve_multi_period_fpl(data_leg, opt_leg)[0]

    data_v2, opt_v2 = _build_audit_fixture(tmp_path, next_gw=1, horizon=10, ft=1)
    opt_v2["ft_objective_mode"] = "terminal_v2"
    sol_v2 = solve_multi_period_fpl(data_v2, opt_v2)[0]

    # Rolling trajectory: b = [1, 2, 3, 4, 5, 5, 5, 5, 5, 5, 5]
    v_norm = {1: 0.0, 2: 1.60, 3: 2.30, 4: 2.50, 5: 2.50}
    b_traj = [1, 2, 3, 4, 5, 5, 5, 5, 5, 5, 5]
    gamma = 0.85
    # Legacy diff: sum_{k=0}^{9} gamma^k (V(b_{k+1}) - V(b_k))
    # Residual (legacy - terminal_v2) = (1 - gamma) * sum_{k=1}^{10} gamma^{k-1} V(b_k)
    expected_residual = (1.0 - gamma) * sum((gamma ** (k - 1)) * v_norm[b_traj[k]] for k in range(1, 11))
    assert sol_leg["score"] - sol_v2["score"] == pytest.approx(expected_residual, abs=1e-6)


def test_terminal_v2_c_use_undiscounted_across_early_and_late_transfers(tmp_path: Path) -> None:
    extra = [
        {"id": 101, "name": "MID_ALT", "pos": "M", "pos_id": 3, "team_id": 5, "price": 6.0, "base_pts": 4.0, "xmins": 90.0},
    ]
    d_early, o_early = _build_audit_fixture(tmp_path / "e", next_gw=1, horizon=4, ft=1, extra_players=extra)
    o_early["ft_objective_mode"] = "terminal_v2"
    o_early["booked_transfers"] = [{"gw": 1, "transfer_out": 11, "transfer_in": 101}]
    sol_early = solve_multi_period_fpl(d_early, o_early)[0]

    d_late, o_late = _build_audit_fixture(tmp_path / "l", next_gw=1, horizon=4, ft=1, extra_players=extra)
    o_late["ft_objective_mode"] = "terminal_v2"
    o_late["booked_transfers"] = [{"gw": 3, "transfer_out": 11, "transfer_in": 101}]
    sol_late = solve_multi_period_fpl(d_late, o_late)[0]

    gamma = 0.85
    expected_xp = sum((gamma**k) * 60.0 for k in range(4))
    # Both end at b_5 = 4 (V(4) = 2.50) and use exactly 1 FT with undiscounted c_use = 0.15
    expected_obj = expected_xp + (gamma**4) * 2.50 - 0.15
    assert sol_early["score"] == pytest.approx(expected_obj, abs=1e-6)
    assert sol_late["score"] == pytest.approx(expected_obj, abs=1e-6)
    assert sol_early["ft_objective_audit"]["c_use_total_weighted"] == pytest.approx(0.15, abs=1e-6)
    assert sol_late["ft_objective_audit"]["c_use_total_weighted"] == pytest.approx(0.15, abs=1e-6)


@pytest.mark.parametrize("fh_enabled", [False, True])
def test_paid_hit_c_use_separation_vs_legacy_stacking(tmp_path: Path, fh_enabled: bool) -> None:
    extra = [
        {"id": 101, "name": "MID_ALT", "pos": "M", "pos_id": 3, "team_id": 5, "price": 6.0, "base_pts": 4.0, "xmins": 90.0},
        {"id": 102, "name": "FWD_ALT", "pos": "F", "pos_id": 4, "team_id": 5, "price": 7.0, "base_pts": 4.0, "xmins": 90.0},
    ]
    booked = [
        {"gw": 1, "transfer_out": 11, "transfer_in": 101},
        {"gw": 1, "transfer_out": 14, "transfer_in": 102},
    ]

    sub = "fh" if fh_enabled else "nofh"
    d_v2, o_v2 = _build_audit_fixture(tmp_path / f"v2_{sub}", next_gw=1, horizon=1, ft=1, extra_players=extra)
    o_v2["ft_objective_mode"] = "terminal_v2"
    o_v2["booked_transfers"] = booked
    if fh_enabled:
        o_v2["chip_limits"] = {"fh": 1}
        o_v2["allowed_chip_gws"] = {"fh": [99]}
    sol_v2 = solve_multi_period_fpl(d_v2, o_v2)[0]

    # 1 FT + 1 hit (-4.0): terminal_v2 charges c_use=0.15 on the 1 FT only, b_2=1 (V(1)=0)
    assert sol_v2["score"] == pytest.approx(60.0 - 4.0 - 0.15, abs=1e-6)
    assert sol_v2["ft_objective_audit"]["c_use_total_raw"] == pytest.approx(0.15, abs=1e-6)
    assert sol_v2["ft_objective_audit"]["free_transfers_used_by_gw"] == {1: 1}
    assert sol_v2["ft_objective_audit"]["hits_by_gw"] == {1: 1}

    # Legacy stacks c_use=0.15 on both transfers (2 * 0.15 = 0.30)
    d_leg, o_leg = _build_audit_fixture(tmp_path / f"leg_{sub}", next_gw=1, horizon=1, ft=1, extra_players=extra)
    o_leg["ft_objective_mode"] = "legacy_diff"
    o_leg["booked_transfers"] = booked
    if fh_enabled:
        o_leg["chip_limits"] = {"fh": 1}
        o_leg["allowed_chip_gws"] = {"fh": [99]}
    sol_leg = solve_multi_period_fpl(d_leg, o_leg)[0]
    assert sol_leg["score"] == pytest.approx(60.0 - 4.0 - 0.30, abs=1e-6)


def test_paid_hit_with_strategic_hit_friction_terminal_v2(tmp_path: Path) -> None:
    from solver.scenarios import apply_scenario_arm

    extra = [
        {"id": 101, "name": "MID_ALT", "pos": "M", "pos_id": 3, "team_id": 5, "price": 6.0, "base_pts": 4.0, "xmins": 90.0},
        {"id": 102, "name": "FWD_ALT", "pos": "F", "pos_id": 4, "team_id": 5, "price": 7.0, "base_pts": 4.0, "xmins": 90.0},
    ]
    d, base_opts = _build_audit_fixture(tmp_path, next_gw=1, horizon=1, ft=1, extra_players=extra)
    opts = apply_scenario_arm(
        base_opts,
        "strategic",
        start_gw=1,
        free_transfer_bank=1,
        horizon=1,
        decay_base=0.85,
        strategic_options={
            "hit_friction": 1.8,
            "starter_xmins_penalty": 0.0,
            "bench_cover_penalty": 0.0,
            "def_stack_penalty": 0.0,
            "gk_transfer_friction": 0.0,
        },
        strategic_ft_schedule={"2": 1.60, "3": 0.70, "4": 0.20, "5": 0.00},
    )
    opts["ft_objective_mode"] = "terminal_v2"
    opts["ft_use_penalty"] = 0.15
    opts["ft_overflow_penalty"] = 0.50
    opts["booked_transfers"] = [
        {"gw": 1, "transfer_out": 11, "transfer_in": 101},
        {"gw": 1, "transfer_out": 14, "transfer_in": 102},
    ]
    sol = solve_multi_period_fpl(d, opts)[0]
    scaled_hit_friction = float(opts["hit_friction"])
    assert sol["score"] == pytest.approx(60.0 - 4.0 - scaled_hit_friction - 0.15, abs=1e-4)


@pytest.mark.parametrize("fh_enabled", [False, True])
def test_terminal_v2_c_waste_discounted_at_gamma_k(tmp_path: Path, fh_enabled: bool) -> None:
    d, opts = _build_audit_fixture(tmp_path, next_gw=1, horizon=2, ft=5)
    opts["ft_objective_mode"] = "terminal_v2"
    opts["ft_overflow_penalty"] = 0.50
    if fh_enabled:
        opts["chip_limits"] = {"fh": 1}
        opts["allowed_chip_gws"] = {"fh": [99]}
    sol = solve_multi_period_fpl(d, opts)[0]

    gamma = 0.85
    expected_xp = 60.0 + gamma * 60.0
    expected_waste = 0.50 * (gamma**0 + gamma**1)
    expected_term = (gamma**2) * 2.50
    assert sol["score"] == pytest.approx(expected_xp - expected_waste + expected_term, abs=1e-6)
    audit = sol["ft_objective_audit"]
    assert audit["c_waste_total_raw"] == pytest.approx(1.0, abs=1e-6)
    assert audit["c_waste_total_weighted"] == pytest.approx(expected_waste, abs=1e-6)
    assert audit["overflow_by_gw"] == {1: 1, 2: 1}


@pytest.mark.parametrize(
    "next_gw,expected_len,expected_last_gw,expected_term_raw,expected_term_weight",
    [
        (28, 10, 37, 2.50, 0.85**10),
        (29, 10, 38, 0.0, 0.0),
        (30, 9, 38, 0.0, 0.0),
        (38, 1, 38, 0.0, 0.0),
    ],
)
def test_terminal_v2_season_end_boundaries(
    tmp_path: Path,
    next_gw: int,
    expected_len: int,
    expected_last_gw: int,
    expected_term_raw: float,
    expected_term_weight: float,
) -> None:
    d, opts = _build_audit_fixture(tmp_path, next_gw=next_gw, horizon=10, ft=1)
    opts["ft_objective_mode"] = "terminal_v2"
    opts["ft_overflow_penalty"] = 0.0
    sol = solve_multi_period_fpl(d, opts)[0]

    audit = sol["ft_objective_audit"]
    assert audit["horizon"] == expected_len
    assert audit["last_gw"] == expected_last_gw
    assert audit["terminal_ft_weight"] == pytest.approx(expected_term_weight, abs=1e-9)
    assert audit["terminal_ft_raw_value"] == pytest.approx(expected_term_raw, abs=1e-6)
    expected_obj = sum((0.85**k) * 60.0 for k in range(expected_len)) + expected_term_weight * expected_term_raw
    assert sol["score"] == pytest.approx(expected_obj, abs=1e-6)


@pytest.mark.parametrize("fh_enabled", [False, True])
def test_terminal_v2_gw38_zeroes_both_terminal_v_and_waste(tmp_path: Path, fh_enabled: bool) -> None:
    d, opts = _build_audit_fixture(tmp_path, next_gw=38, horizon=10, ft=5)
    opts["ft_objective_mode"] = "terminal_v2"
    opts["ft_overflow_penalty"] = 0.50
    if fh_enabled:
        opts["chip_limits"] = {"fh": 1}
        opts["allowed_chip_gws"] = {"fh": [99]}
    sol = solve_multi_period_fpl(d, opts)[0]

    assert sol["score"] == pytest.approx(60.0, abs=1e-6)
    audit = sol["ft_objective_audit"]
    assert audit["terminal_ft_raw_value"] == pytest.approx(0.0, abs=1e-6)
    assert audit["c_waste_total_raw"] == pytest.approx(0.0, abs=1e-6)
    assert audit["c_waste_total_weighted"] == pytest.approx(0.0, abs=1e-6)


@pytest.mark.parametrize("chip_key,chip_gw,init_ft", [("wc", 1, 5), ("wc", 1, 3), ("wc", 2, 3), ("fh", 1, 5), ("fh", 2, 3)])
def test_wc_and_fh_preserve_ft_bank_up_to_five(
    tmp_path: Path,
    chip_key: str,
    chip_gw: int,
    init_ft: int,
) -> None:
    # Add higher-scoring chip targets so chip week uses different players if helpful while preserving FT bank
    extra = [
        {"id": 101, "name": "MID_CHIP", "pos": "M", "pos_id": 3, "team_id": 5, "price": 6.0, "base_pts": 4.0, "xmins": 90.0},
    ]
    d, opts = _build_audit_fixture(
        tmp_path,
        next_gw=1,
        horizon=3,
        ft=init_ft,
        ft_base=init_ft,
        extra_players=extra,
        override_points={(101, chip_gw): 8.0},
    )
    opts["ft_objective_mode"] = "terminal_v2"
    opts["ft_overflow_penalty"] = 0.50
    opts["chip_limits"] = {chip_key: 1}
    opts[f"use_{chip_key}"] = [chip_gw]
    sol = solve_multi_period_fpl(d, opts)[0]

    stats = sol["statistics"]
    # Before chip week (if chip_gw == 2), GW1 rolls init_ft -> min(5, init_ft + 1)
    expected_at_chip = init_ft if chip_gw == 1 else min(5, init_ft + 1)
    assert round(stats[chip_gw]["ft"]) == expected_at_chip
    assert round(stats[chip_gw]["ft_after"]) == expected_at_chip
    assert round(stats[chip_gw]["ft_used"]) == 0
    assert round(stats[chip_gw]["pt"]) == 0
    assert sol["ft_objective_audit"]["overflow_by_gw"][chip_gw] == 0
    if chip_key == "fh":
        assert round(stats[chip_gw]["nt"]) == 0
        picks = sol["picks"]
        chip_squad = set(picks[(picks["week"] == chip_gw) & (picks["squad"] == 1)]["id"].tolist())
        assert 101 in chip_squad
        next_df = picks[picks["week"] == chip_gw + 1]
        next_squad = set(next_df[next_df["squad"] == 1]["id"].tolist())
        next_buys = set(next_df[next_df["transfer_in"] == 1]["id"].tolist())
        next_sells = set(next_df[next_df["transfer_out"] == 1]["id"].tolist())
        backing_squad = (next_squad - next_buys) | next_sells
        assert 101 not in backing_squad
        if chip_gw == 1:
            assert backing_squad == set(range(1, 16))


def test_direct_data_without_ft_base_preserves_bank_on_gw1_wc(tmp_path: Path) -> None:
    d, opts = _build_audit_fixture(tmp_path, next_gw=1, horizon=2, ft=4)
    d_no_base = dict(d)
    d_no_base.pop("ft_base", None)
    opts["ft_objective_mode"] = "terminal_v2"
    opts["chip_limits"] = {"wc": 1}
    opts["use_wc"] = [1]
    sol = solve_multi_period_fpl(d_no_base, opts)[0]
    assert round(sol["statistics"][1]["ft"]) == 4
    d_leg_no_base = dict(d)
    d_leg_no_base.pop("ft_base", None)
    opts_leg = dict(opts)
    opts_leg["ft_objective_mode"] = "legacy_diff"
    sol_leg = solve_multi_period_fpl(d_leg_no_base, opts_leg)[0]
    assert round(sol_leg["statistics"][1]["ft"]) == 1


def test_legacy_diff_gw2_paid_hit_discounts_and_stacks_c_use(tmp_path: Path) -> None:
    extra = [
        {"id": 101, "name": "MID_ALT", "pos": "M", "pos_id": 3, "team_id": 5, "price": 6.0, "base_pts": 4.0, "xmins": 90.0},
        {"id": 102, "name": "FWD_ALT", "pos": "F", "pos_id": 4, "team_id": 5, "price": 7.0, "base_pts": 4.0, "xmins": 90.0},
        {"id": 103, "name": "DEF_ALT", "pos": "D", "pos_id": 2, "team_id": 5, "price": 5.0, "base_pts": 4.0, "xmins": 90.0},
    ]
    booked = [
        {"gw": 2, "transfer_out": 11, "transfer_in": 101},
        {"gw": 2, "transfer_out": 14, "transfer_in": 102},
        {"gw": 2, "transfer_out": 6, "transfer_in": 103},
    ]
    gamma = 0.85

    d_leg, o_leg = _build_audit_fixture(tmp_path / "gw2_leg", next_gw=1, horizon=2, ft=1, extra_players=extra)
    o_leg["ft_objective_mode"] = "legacy_diff"
    o_leg["booked_transfers"] = booked
    sol_leg = solve_multi_period_fpl(d_leg, o_leg)[0]
    # GW1 rolls 1->2 (+1.60); GW2 uses 3 transfers (2 FT + 1 hit -4.0) -> 2->1 (-1.60), c_use stacked 3*0.15=0.45, all discounted by gamma^1
    exp_leg = 60.0 + 1.60 + gamma * (60.0 - 4.0 - 1.60 - 0.45)
    assert sol_leg["score"] == pytest.approx(exp_leg, abs=1e-6)
    assert sol_leg["ft_objective_audit"]["c_use_total_raw"] == pytest.approx(0.45, abs=1e-6)
    assert sol_leg["ft_objective_audit"]["c_use_total_weighted"] == pytest.approx(gamma * 0.45, abs=1e-6)

    d_v2, o_v2 = _build_audit_fixture(tmp_path / "gw2_v2", next_gw=1, horizon=2, ft=1, extra_players=extra)
    o_v2["ft_objective_mode"] = "terminal_v2"
    o_v2["booked_transfers"] = booked
    sol_v2 = solve_multi_period_fpl(d_v2, o_v2)[0]
    # terminal_v2: V(b_3)=V(1)=0, c_use undiscounted on 2 FTs only = 0.30
    exp_v2 = 60.0 + gamma * (60.0 - 4.0) - 0.30
    assert sol_v2["score"] == pytest.approx(exp_v2, abs=1e-6)
    assert sol_v2["ft_objective_audit"]["c_use_total_weighted"] == pytest.approx(0.30, abs=1e-6)


def test_fifty_percent_sell_on_haircut_constrains_budget_independently_of_c_use(tmp_path: Path) -> None:
    # Player 11 (MID_4): purchase=50 (5.0m), now_cost=55 (5.5m) -> sell_price = 50 + 5//2 = 52 (5.2m)
    # Other MIDs priced at 4.5m so ONLY selling #11 can reach 5.2m (and still cannot afford 5.3m).
    extra = [
        {"id": 101, "name": "MID_TOO_PRICY", "pos": "M", "pos_id": 3, "team_id": 5, "price": 5.3, "base_pts": 12.0, "xmins": 90.0},
        {"id": 102, "name": "MID_AFFORDABLE", "pos": "M", "pos_id": 3, "team_id": 5, "price": 5.2, "base_pts": 8.0, "xmins": 90.0},
    ]
    d, opts = _build_audit_fixture(
        tmp_path,
        next_gw=1,
        horizon=1,
        ft=1,
        itb_tenths=0,
        extra_players=extra,
        price_overrides={
            8: (45, 45, 45),
            9: (45, 45, 45),
            10: (45, 45, 45),
            11: (50, 52, 55),
            12: (45, 45, 45),
        },
    )
    opts["ft_objective_mode"] = "terminal_v2"
    opts["weekly_hit_limit"] = 0  # Allow only 1 transfer using sell proceeds of #11
    sol = solve_multi_period_fpl(d, opts)[0]

    # Must sell #11 and buy #102 (5.2m); #101 (5.3m) blocked by 50% sell-on haircut (5.5m -> 5.2m)
    assert "MID_4" in sol["sell"]
    assert "MID_AFFORDABLE" in sol["buy"]
    assert "MID_TOO_PRICY" not in sol["buy"]
    # Lineup xPts gains +4.0 (8.0 vs 4.0) minus undiscounted c_use=0.15 => 63.85
    assert sol["score"] == pytest.approx(60.0 + 4.0 - 0.15, abs=1e-6)
    assert sol["ft_objective_audit"]["c_use_total_raw"] == pytest.approx(0.15, abs=1e-6)


def test_fh_sell_on_haircut_uses_fh_sell_price(tmp_path: Path) -> None:
    extra = [
        {"id": 101, "name": "MID_TOO_PRICY", "pos": "M", "pos_id": 3, "team_id": 5, "price": 5.3, "base_pts": 12.0, "xmins": 90.0},
        {"id": 102, "name": "MID_AFFORDABLE", "pos": "M", "pos_id": 3, "team_id": 5, "price": 5.2, "base_pts": 8.0, "xmins": 90.0},
    ]
    d, opts = _build_audit_fixture(
        tmp_path,
        next_gw=1,
        horizon=1,
        ft=1,
        itb_tenths=0,
        extra_players=extra,
        price_overrides={8: (45, 45, 45), 9: (45, 45, 45), 10: (45, 45, 45), 11: (50, 52, 55), 12: (45, 45, 45)},
    )
    opts["ft_objective_mode"] = "terminal_v2"
    opts["chip_limits"] = {"fh": 1}
    opts["use_fh"] = [1]
    sol = solve_multi_period_fpl(d, opts)[0]

    picks = sol["picks"]
    fh_ids = set(picks[(picks["week"] == 1) & (picks["squad"] == 1)]["id"].tolist())
    assert 102 in fh_ids
    assert 101 not in fh_ids
    # FH preserves ft=1 -> b_2=1 (V(1)=0.0), so score is exact FH lineup xPts 64.0
    assert sol["score"] == pytest.approx(64.0, abs=1e-6)


def test_solver_exposes_incumbent_best_bound_abs_gap_and_certification(tmp_path: Path) -> None:
    from solver.solver import build_solver_certification_metadata
    from solver.transfer_plan import serialize_transfer_plan

    d, opts = _build_audit_fixture(tmp_path, next_gw=1, horizon=2, ft=1)
    opts["ft_objective_mode"] = "terminal_v2"
    opts["gap"] = 0.0
    opts["mip_abs_gap"] = 0.01
    sol = solve_multi_period_fpl(d, opts)[0]

    assert sol["solver_certified"] is True
    assert sol["solver_certification_label"] == "certified"
    assert sol["solver_abs_gap_target"] == pytest.approx(0.01, abs=1e-9)
    assert sol["solver_actual_abs_gap"] <= 0.01 + 1e-9
    assert sol["solver_incumbent"] == pytest.approx(sol["score"], abs=1e-6)
    assert sol["solver_best_bound"] >= sol["solver_incumbent"] - 1e-9

    plan = serialize_transfer_plan(sol, champion="glm_def_l10_sup_k8", horizon=2, next_gw=1, decay_base=0.85)
    assert plan["meta"]["solver_certified"] is True
    assert plan["meta"]["solver_certification_label"] == "certified"
    assert plan["meta"]["solver_actual_abs_gap"] <= 0.01 + 1e-9
    assert plan["meta"]["solver_rel_gap"] == pytest.approx(0.0, abs=1e-9)
    assert plan["meta"]["solver_incumbent"] == pytest.approx(sol["score"], abs=1e-4)

    minimal_plan = serialize_transfer_plan({"score": 50.0, "total_xp": 50.0}, champion="glm_def_l10_sup_k8", horizon=1, next_gw=1, decay_base=0.85)
    assert "solver_certified" not in minimal_plan["meta"]
    assert "solver_incumbent" not in minimal_plan["meta"]
    assert "solver_rel_gap" not in minimal_plan["meta"]

    # Non-certified labels: time-capped, rel_gap > 0, and abs_gap > 0.01 even when target > 0.01
    time_capped = build_solver_certification_metadata(
        model_status="Time limit reached",
        incumbent=100.0,
        best_bound=100.25,
        rel_gap=0.0025,
        gap_target=0.0,
        abs_gap_target=0.01,
        time_limit_secs=60,
    )
    assert time_capped["solver_certified"] is False
    assert time_capped["solver_certification_label"] == "time_capped_uncertified"
    assert time_capped["solver_actual_abs_gap"] == pytest.approx(0.25, abs=1e-9)

    opt_wide = build_solver_certification_metadata(
        model_status="Optimal",
        incumbent=100.0,
        best_bound=100.05,
        rel_gap=0.0005,
        gap_target=0.0,
        abs_gap_target=0.01,
        time_limit_secs=60,
    )
    assert opt_wide["solver_certified"] is False
    assert opt_wide["solver_certification_label"] == "uncertified:Optimal"

    opt_rel_nonzero = build_solver_certification_metadata(
        model_status="Optimal",
        incumbent=1000.0,
        best_bound=1000.005,
        rel_gap=0.000005,
        gap_target=0.0,
        abs_gap_target=0.01,
        time_limit_secs=60,
    )
    assert opt_rel_nonzero["solver_certified"] is False
    assert opt_rel_nonzero["solver_certification_label"] == "uncertified:Optimal"

    opt_loose_target = build_solver_certification_metadata(
        model_status="Optimal",
        incumbent=100.0,
        best_bound=100.4,
        rel_gap=0.0,
        gap_target=0.0,
        abs_gap_target=0.5,
        time_limit_secs=60,
    )
    assert opt_loose_target["solver_certified"] is False
    assert opt_loose_target["solver_certification_label"] == "uncertified:Optimal"


@pytest.mark.parametrize(
    ("mode", "horizon", "expected_weight"),
    [
        ("horizon", 5, 0.85**5),
        ("horizon", 10, 0.85**10),
        ("cap_5", 5, 0.85**5),
        ("cap_5", 10, 0.85**5),
        ("undiscounted", 5, 1.0),
        ("undiscounted", 10, 1.0),
    ],
)
def test_terminal_ft_discount_modes_across_horizons(
    tmp_path: Path,
    mode: str,
    horizon: int,
    expected_weight: float,
) -> None:
    d, opts = _build_audit_fixture(tmp_path, next_gw=1, horizon=horizon, ft=2)
    opts["ft_objective_mode"] = "terminal_v2"
    opts["terminal_ft_discount_mode"] = mode
    opts["decay_base"] = 0.85
    sol = solve_multi_period_fpl(d, opts)[0]
    audit = sol["ft_objective_audit"]
    assert audit["terminal_ft_discount_mode"] == mode
    assert audit["terminal_ft_weight"] == pytest.approx(expected_weight, abs=1e-9)
    assert audit["terminal_ft_contribution"] == pytest.approx(
        audit["terminal_ft_raw_value"] * expected_weight,
        abs=1e-6,
    )


@pytest.mark.parametrize("mode", ["horizon", "cap_5", "undiscounted"])
def test_terminal_ft_discount_modes_zero_at_gw38(tmp_path: Path, mode: str) -> None:
    d, opts = _build_audit_fixture(tmp_path, next_gw=37, horizon=2, ft=2)
    opts["ft_objective_mode"] = "terminal_v2"
    opts["terminal_ft_discount_mode"] = mode
    sol = solve_multi_period_fpl(d, opts)[0]
    audit = sol["ft_objective_audit"]
    assert audit["terminal_ft_discount_mode"] == mode
    assert audit["terminal_ft_weight"] == pytest.approx(0.0, abs=1e-9)
    assert audit["terminal_ft_contribution"] == pytest.approx(0.0, abs=1e-6)


def test_terminal_ft_discount_mode_invalid_raises(tmp_path: Path) -> None:
    d, opts = _build_audit_fixture(tmp_path, next_gw=1, horizon=2, ft=1)
    opts["ft_objective_mode"] = "terminal_v2"
    opts["terminal_ft_discount_mode"] = "bogus_mode"
    with pytest.raises(ValueError, match="terminal_ft_discount_mode"):
        solve_multi_period_fpl(d, opts)




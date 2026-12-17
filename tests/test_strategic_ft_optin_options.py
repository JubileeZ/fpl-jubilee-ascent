"""Unit tests for opt-in Strategic FT options (spare_ft_hold_cap_state, ft_overflow_penalty)."""

from __future__ import annotations

from dataclasses import replace
import importlib.util
from pathlib import Path
import sys
from typing import Any

import pandas as pd
import pytest

from backtesting.native_transfer_solver import _build_native_milp, _forecast_universe, native_strategic_solve
from backtesting.replay_state import Player, initial_state, state_hash
from backtesting.rolling_replay import get_strategic_replay_options
from backtesting.season_rules import get_rules
from commands.solve import build_my_data_from_parent_state
from dashboard.planner import Planner
from dashboard.planner_service import PlannerPaths, solver_options
from models.scoring_matrix import Position
from solver.live_ft_policy import apply_live_scenario_arm
from solver.scenarios import ARM_STRATEGIC
from solver.solver import prep_data, solve_multi_period_fpl
from solver.transfer_plan import serialize_transfer_plan
from test_streamlit_planner import dataset

_STUDY_PATH = Path(__file__).resolve().parents[1] / "docs/research/strategic-ft-calibration/h10_hoarding_study.py"
_STUDY_SPEC = importlib.util.spec_from_file_location("strategic_ft_h10_study", _STUDY_PATH)
assert _STUDY_SPEC is not None and _STUDY_SPEC.loader is not None
h10_study = importlib.util.module_from_spec(_STUDY_SPEC)
sys.modules["strategic_ft_h10_study"] = h10_study
_STUDY_SPEC.loader.exec_module(h10_study)


def _build_fixture(
    tmp_path: Path,
    *,
    horizon: int,
    ft: int,
    extra_gws: dict[int, float],
    use_fh: list[int] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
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
                f"gw{gw}": {"total_xp": xp, "xmins": 90.0, "p_appear": 1.0}
                for gw, xp in extra_gws.items()
            },
        }
    )
    processed = tmp_path / "processed"
    processed.mkdir(parents=True, exist_ok=True)
    players = [{"id": row["id"], "position_id": row["pos_id"], "now_cost": 50} for row in data["players"]]
    pd.DataFrame(players).to_parquet(processed / "players.parquet")

    gws = sorted(extra_gws.keys())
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
            {"id": gw, "is_next": gw == gws[0], "finished": False}
            for gw in gws
        ],
        "element_types": [
            {
                "id": pos,
                "singular_name_short": label,
                "squad_min_play": low,
                "squad_max_play": high,
                "squad_select": count,
            }
            for pos, label, low, high, count in [
                (1, "GKP", 1, 1, 2),
                (2, "DEF", 3, 5, 5),
                (3, "MID", 2, 5, 5),
                (4, "FWD", 1, 3, 3),
            ]
        ],
    }

    planner = Planner(data)
    planner.change_horizon(gws[0], gws[-1])
    paths = PlannerPaths(tmp_path / "dataset.json", processed, tmp_path / "storage")
    opts = solver_options(planner, paths)
    opts["parent_state"]["free_transfers"] = ft

    proj_rows = []
    for row in data["players"]:
        pid = int(row["id"])
        base_pts = 10.0 if pid == 13 else (9.0 if pid == 14 else 6.0)
        rec: dict[str, Any] = {
            "ID": pid,
            "Name": row["name"],
            "Pos": row["pos"],
            "Price": row["price"],
            "Team": f"Club{row['team_id']}",
        }
        for gw in gws:
            rec[f"{gw}_Pts"] = extra_gws[gw] if pid == 16 else base_pts
            rec[f"{gw}_xMins"] = 90.0
        proj_rows.append(rec)

    proj_path = tmp_path / f"proj_{horizon}_{ft}_{len(use_fh or [])}.csv"
    pd.DataFrame(proj_rows).to_csv(proj_path, index=False)
    opts.update(
        fpl_bootstrap=bootstrap,
        fpl_fixtures=[],
        projections_path=str(proj_path),
        override_next_gw=gws[0],
        horizon=horizon,
        xmin_lb=0,
        keep_top_ev_percent=100,
        secs=10,
        verbose=False,
        use_fh=list(use_fh or []),
    )
    opts = apply_live_scenario_arm(
        opts, ARM_STRATEGIC, horizon=horizon, ft_options={"ft_objective_mode": "legacy_diff", "ft_use_penalty": 0.15}
    )
    my_data = build_my_data_from_parent_state(opts["parent_state"], processed)
    my_data["transfers"]["limit"] = ft
    my_data["transfers"]["made"] = 0
    return my_data, opts


def test_optin_default_parity_and_hold_cap_state(tmp_path: Path) -> None:
    for use_fh in ([], [6]):
        sub = tmp_path / f"fh_{len(use_fh)}"
        # Start with 2 FTs (or 2 FTs after FH in GW6) and no worthwhile transfer -> rolls to 3 FT after GW6 (or GW7)
        gws = {6: 6.0, 7: 6.0} if not use_fh else {6: 6.0, 7: 6.0, 8: 6.0}
        my_data, base_opts = _build_fixture(
            sub,
            horizon=len(gws),
            ft=2,
            extra_gws=gws,
            use_fh=use_fh,
        )
        hold_opts = {**base_opts, "spare_ft_hold_weight": 0.15}

        sol_omitted = solve_multi_period_fpl(prep_data(my_data, dict(hold_opts)), dict(hold_opts))[0]
        explicit_default = {**hold_opts, "spare_ft_hold_cap_state": None, "ft_overflow_penalty": 0.0}
        sol_default = solve_multi_period_fpl(prep_data(my_data, explicit_default), explicit_default)[0]
        assert sol_default["score"] == pytest.approx(sol_omitted["score"], abs=1e-9)

        capped_opts = {**hold_opts, "spare_ft_hold_cap_state": 2}
        sol_capped = solve_multi_period_fpl(prep_data(my_data, capped_opts), capped_opts)[0]
        # Non-FH week carries post-transfer 3 FT -> hold weight drops from 0.15*(1.60+0.70) to 0.15*1.60
        expected_drop = 0.15 * 0.70 * (0.85 if use_fh else 1.0)
        assert sol_omitted["score"] - sol_capped["score"] == pytest.approx(expected_drop, abs=1e-6)


def test_optin_ft_overflow_penalty_prevents_terminal_5ft_waste(tmp_path: Path) -> None:
    for use_fh in ([], [6]):
        sub = tmp_path / f"overflow_fh_{len(use_fh)}"
        # Non-FH: GW6 ft=4 -> roll -> GW7 ft=5; small +0.1 xP upgrade available on Player 16 in GW7
        # FH in GW6: GW6 ft=4 (preserved) -> GW7 ft=4 -> roll -> GW8 ft=5; +0.1 xP upgrade in GW8
        extra_gws = {6: 6.0, 7: 6.1} if not use_fh else {6: 6.0, 7: 6.0, 8: 6.1}
        my_data, base_opts = _build_fixture(
            sub,
            horizon=len(extra_gws),
            ft=4,
            extra_gws=extra_gws,
            use_fh=use_fh,
        )

        no_ov_opts = {**base_opts, "ft_overflow_penalty": 0.0}
        sol_base = solve_multi_period_fpl(prep_data(my_data, no_ov_opts), no_ov_opts)[0]
        plan_base = serialize_transfer_plan(
            sol_base,
            champion="test_model",
            horizon=len(extra_gws),
            next_gw=6,
            decay_base=0.85,
        )
        # Without overflow penalty, terminal week rolls 5->5 to dodge ft_use_penalty=0.15
        assert plan_base["weeks"][-1]["ft"] == 5.0
        assert plan_base["weeks"][-1]["transfer_count"] == 0.0

        penalty_opts = {**base_opts, "ft_overflow_penalty": 0.5}
        sol_pen = solve_multi_period_fpl(prep_data(my_data, penalty_opts), penalty_opts)[0]
        plan_pen = serialize_transfer_plan(
            sol_pen,
            champion="test_model",
            horizon=len(extra_gws),
            next_gw=6,
            decay_base=0.85,
        )
        assert plan_pen["weeks"][-1]["ft"] == 5.0
        assert plan_pen["weeks"][-1]["transfer_count"] == 1.0


def test_apply_experimental_ft_costs_native_parity_and_hold_cap() -> None:
    positions: tuple[Position, ...] = (
        "GK", "GK", "D", "D", "D", "D", "D", "M", "M", "M", "M", "M", "F", "F", "F"
    )
    squad = tuple(
        Player(pid, pos, (pid - 1) % 5 + 1, 50, 50, True)
        for pid, pos in enumerate(positions, 1)
    )
    opening = initial_state("2025-26", squad)
    state = replace(opening, deadline=2, free_transfers=2, bank=10, parent_hash=state_hash(opening))
    rows = []
    for p in squad:
        rec: dict[str, Any] = {
            "player_id": p.player_id,
            "position_id": {"GK": 1, "D": 2, "M": 3, "F": 4}[p.position],
            "club_id": p.club,
            "now_cost": p.market,
            "purchase_eligible": True,
        }
        for gw in (2, 3):
            rec[f"{gw}_Pts"] = 4.0 if p.player_id != 15 else 0.0
            rec[f"{gw}_xMins"] = 90.0 if p.player_id != 15 else 0.0
        rows.append(rec)
    forecasts = pd.DataFrame(rows)
    opts = get_strategic_replay_options(2, rules_version="2025-26")
    opts = {**opts, "ft_objective_mode": "legacy_diff", "spare_ft_hold_weight": 0.15, "chip_calendar": (), "target_gap": 0.0, "time_limit_seconds": 10.0}

    players, xp, xmins = _forecast_universe(state, 2, forecasts)
    ids = [p.player_id for p in squad]
    rules = get_rules("2025-26")

    m_noop, h_noop, _ = _build_native_milp(
        state, [2, 3], players, xp, xmins, ids, opts, {}, target_gap=0.0, time_limit=10.0, disable_submip=False
    )
    assert h10_study._apply_experimental_ft_costs(
        m_noop,
        h_noop,
        [2, 3],
        rules,
        {},
        opts,
        state_deadline=2,
        hold_cap=None,
        overflow_pen=float(opts["ft_overflow_penalty"]),
    ) == 0
    m_noop.run()
    _, cert_ref = native_strategic_solve(state, 2, forecasts, opts)
    assert m_noop.getObjectiveValue() == pytest.approx(cert_ref.objective, abs=1e-9)

    m_cap, h_cap, _ = _build_native_milp(
        state, [2, 3], players, xp, xmins, ids, opts, {}, target_gap=0.0, time_limit=10.0, disable_submip=False
    )
    changed = h10_study._apply_experimental_ft_costs(
        m_cap, h_cap, [2, 3], rules, {}, opts, state_deadline=2, hold_cap=2, overflow_pen=0.0
    )
    assert changed > 0
    m_cap.run()
    # In GW2 with 2 FT and 0 transfers, post-FT is 3 FT -> hold weight drops by 0.15 * ft_value_list["3"]
    expected_drop = float(opts["spare_ft_hold_weight"]) * float(opts["ft_value_list"]["3"])
    assert cert_ref.objective - m_cap.getObjectiveValue() == pytest.approx(expected_drop, abs=1e-6)


"""TDD tests for Phase 2 single-deadline counterfactual diagnostic (#332)."""

from __future__ import annotations

from pathlib import Path
import sys

import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
FT_DIR = REPO_ROOT / "docs/research/ft-policy-validation"
if str(FT_DIR) not in sys.path:
    sys.path.insert(0, str(FT_DIR))

from backtesting.replay_state import Outcome, OutcomeBatch, Player, ReplayState, transition  # noqa: E402
from backtesting.season_rules import get_rules  # noqa: E402
from common import (  # type: ignore[import-not-found]  # noqa: E402
    POLICY_BY_ID,
    build_solver_inputs_for_state,
    decompose_plan_objective,
    extract_decision_from_solution,
    solve_deadline_h10,
    validate_admissible_season,
)
from phase2_counterfactual import (  # type: ignore[import-not-found]  # noqa: E402
    certify_counterfactual_preference,
    classify_roll_mechanism,
    run_counterfactual_pair,
    validate_counterfactual_feasibility,
    write_phase2_note,
)


def _synthetic_state_and_wide(
    *,
    deadline: int = 10,
    free_transfers: int = 2,
    bank_tenths: int = 20,
    override_points: dict[tuple[int, int], float] | None = None,
    override_xmins: dict[tuple[int, int], float] | None = None,
) -> tuple[ReplayState, pd.DataFrame]:
    rules = get_rules("2025-26")
    base_players = [
        (1, "GK", 1, 50, 4.0, 90.0),
        (2, "GK", 2, 40, 0.0, 0.0),
        (3, "D", 1, 50, 4.0, 90.0),
        (4, "D", 2, 50, 4.0, 90.0),
        (5, "D", 3, 50, 4.0, 90.0),
        (6, "D", 4, 50, 4.0, 90.0),
        (7, "D", 5, 45, 3.0, 50.0),  # sub-floor bench / starter risk test
        (8, "M", 1, 60, 4.0, 90.0),
        (9, "M", 3, 60, 4.0, 90.0),
        (10, "M", 4, 60, 4.0, 90.0),
        (11, "M", 5, 60, 4.0, 90.0),
        (12, "M", 6, 45, 0.0, 0.0),
        (13, "F", 2, 80, 8.0, 90.0),
        (14, "F", 3, 70, 4.0, 90.0),
        (15, "F", 6, 45, 0.0, 0.0),
        # Unowned upgrade candidates
        (16, "M", 7, 60, 4.0, 90.0),
        (17, "M", 8, 60, 4.0, 90.0),
        (18, "F", 7, 70, 4.0, 90.0),
        (19, "D", 7, 50, 4.0, 90.0),
    ]
    pos_map = {"GK": 1, "D": 2, "M": 3, "F": 4}
    override_points = override_points or {}
    override_xmins = override_xmins or {}
    gws = list(range(deadline, min(39, deadline + 10)))

    rows: list[dict[str, object]] = []
    squad_list: list[Player] = []
    for pid, pos, cid, price, pts, xm in base_players:
        row: dict[str, object] = {
            "player_id": pid,
            "position_id": pos_map[pos],
            "club_id": cid,
            "now_cost": price,
            "purchase_eligible": True,
        }
        for w in gws:
            row[f"{w}_Pts"] = float(override_points.get((pid, w), pts))
            row[f"{w}_xMins"] = float(override_xmins.get((pid, w), xm))
        rows.append(row)
        if pid <= 15:
            squad_list.append(Player(pid, pos, cid, price, price, True))  # type: ignore[arg-type]

    state = ReplayState(
        rules_version="2025-26",
        squad=tuple(squad_list),
        bank=bank_tenths,
        rules_id=rules.rules_id,
        deadline=deadline,
        free_transfers=free_transfers,
        parent_hash="0" * 64 if deadline > 1 else None,
    )
    return state, pd.DataFrame(rows)


def test_validate_counterfactual_feasibility_catches_chip_and_ft_blocks() -> None:
    state_ok, _ = _synthetic_state_and_wide(deadline=10, free_transfers=2)
    assert validate_counterfactual_feasibility(state_ok, None) == (True, "")
    assert validate_counterfactual_feasibility(state_ok, "bench_boost") == (True, "")

    ok_wc, reason_wc = validate_counterfactual_feasibility(state_ok, "wildcard")
    assert not ok_wc
    assert "wildcard" in reason_wc

    ok_fh, reason_fh = validate_counterfactual_feasibility(state_ok, "free_hit")
    assert not ok_fh
    assert "free_hit" in reason_fh

    state_gw1, _ = _synthetic_state_and_wide(deadline=1, free_transfers=0)
    ok_ft0, reason_ft0 = validate_counterfactual_feasibility(state_gw1, None)
    assert not ok_ft0
    assert "FT" in reason_ft0 or "deadline" in reason_ft0


@pytest.mark.parametrize("policy_id", ["S_new_default_u15", "LEGACY_S0"])
def test_decompose_plan_objective_reconciles_to_incumbent(policy_id: str) -> None:
    state, wide = _synthetic_state_and_wide(
        deadline=10,
        free_transfers=2,
        override_points={(16, 10): 7.0, (16, 11): 7.0, (17, 12): 7.0},
    )
    res = solve_deadline_h10(state, wide, policy=POLICY_BY_ID[policy_id], arm="strategic")
    assert res["feasible"] is True
    decomp = decompose_plan_objective(
        res["sol"],
        wide,
        res["options"],
        initial_squad_ids=[p.player_id for p in state.squad],
    )
    assert decomp["reconciliation_abs_err"] <= 1e-6
    assert decomp["solver_certified"] is True


def test_certify_counterfactual_preference_bound_logic() -> None:
    assert certify_counterfactual_preference(
        {"feasible": True, "solver_incumbent": 310.0, "solver_best_bound": 310.0},
        {"feasible": True, "solver_incumbent": 308.0, "solver_best_bound": 309.5},
    ) == ("roll", 0.5)
    assert certify_counterfactual_preference(
        {"feasible": True, "solver_incumbent": 308.0, "solver_best_bound": 309.0},
        {"feasible": True, "solver_incumbent": 310.0, "solver_best_bound": 310.0},
    ) == ("use", 1.0)
    # Bounds overlap even though incumbents differ -> inconclusive
    pref, margin = certify_counterfactual_preference(
        {"feasible": True, "solver_incumbent": 310.0, "solver_best_bound": 311.5},
        {"feasible": True, "solver_incumbent": 309.8, "solver_best_bound": 310.2},
    )
    assert pref == "inconclusive"
    assert margin < 0.0
    assert certify_counterfactual_preference(
        {"feasible": False, "solver_incumbent": float("nan"), "solver_best_bound": float("nan")},
        {"feasible": True, "solver_incumbent": 300.0, "solver_best_bound": 300.0},
    )[0] == "infeasible"


def test_classify_roll_mechanism_labels_all_four_outcomes() -> None:
    def _traj(u_by_gw: list[int], b11: int) -> list[dict[str, int]]:
        return [
            {"gw": 10 + i, "b_t": 2, "u_t": u, "h_t": 0, "b_after": b11 if i == 9 else 2}
            for i, u in enumerate(u_by_gw)
        ]

    # GW2-4 burst (u_t>=2) only, b_11 matches
    assert classify_roll_mechanism(
        _traj([0, 2, 0, 0, 0, 0, 0, 0, 0, 0], 1),
        _traj([1, 1, 0, 0, 0, 0, 0, 0, 0, 0], 1),
    ) == "gw2_4_burst_only"

    # Terminal survival only (no GW2-4 u_t>=2, b_11_R > b_11_U)
    assert classify_roll_mechanism(
        _traj([0, 1, 0, 1, 0, 0, 0, 0, 0, 0], 2),
        _traj([1, 1, 0, 1, 0, 0, 0, 0, 0, 0], 1),
    ) == "terminal_survival_only"

    # Both burst and terminal survival
    assert classify_roll_mechanism(
        _traj([0, 2, 0, 0, 0, 0, 0, 0, 0, 0], 2),
        _traj([1, 1, 0, 0, 0, 0, 0, 0, 0, 0], 1),
    ) == "both_burst_and_terminal"

    # Neither
    assert classify_roll_mechanism(
        _traj([0, 1, 1, 1, 0, 0, 0, 0, 0, 0], 1),
        _traj([1, 1, 1, 1, 0, 0, 0, 0, 0, 0], 1),
    ) == "other_path"


def test_run_counterfactual_pair_executes_r_and_u_and_reconciles() -> None:
    state, wide = _synthetic_state_and_wide(
        deadline=10,
        free_transfers=2,
        override_points={
            (16, 10): 4.5,
            (16, 11): 8.0,
            (16, 12): 8.0,
            (17, 11): 8.0,
            (17, 12): 8.0,
        },
    )
    summary_rows, traj_rows = run_counterfactual_pair(
        case_id="syn_gw10_b2",
        season="2025-26",
        deadline=10,
        state=state,
        wide_df=wide,
        policy=POLICY_BY_ID["S_new_default_u15"],
        arm="strategic",
        chip_calendar=(),
    )
    assert len(summary_rows) == 3  # R, U, R-U
    by_side = {r["side"]: r for r in summary_rows}
    assert by_side["R"]["u_1"] == 0
    assert by_side["U"]["u_1"] == 1
    assert by_side["U"]["h_1"] == 0
    assert by_side["R"]["reconciliation_abs_err"] <= 1e-6
    assert by_side["U"]["reconciliation_abs_err"] <= 1e-6
    assert by_side["R-U"]["certified_preference"] in {"roll", "use", "inconclusive"}
    assert len(traj_rows) == 20  # 10 GWs for R + 10 GWs for U


def test_gw1_transfer_lock_and_free_hit_extraction() -> None:
    # 1. GW1 transfer lock preserved after apply_live_scenario_arm
    gw1_state, gw1_wide = _synthetic_state_and_wide(
        deadline=1,
        free_transfers=0,
        bank_tenths=0,
        override_points={(16, 1): 12.0, (16, 2): 12.0, (16, 3): 12.0},
    )
    _, opts, _ = build_solver_inputs_for_state(gw1_state, gw1_wide, policy=POLICY_BY_ID["S_new_default_u15"])
    assert opts["no_transfer_gws"] == [1]
    res1 = solve_deadline_h10(gw1_state, gw1_wide, policy=POLICY_BY_ID["S_new_default_u15"])
    assert res1["feasible"] is True
    dec1 = extract_decision_from_solution(gw1_state, res1["sol"], gw1_wide)
    assert dec1.transfers == ()

    # 2. Free Hit extraction produces valid Decision(chip="free_hit") that reverts squad after transition
    fh_state, fh_wide = _synthetic_state_and_wide(
        deadline=10,
        free_transfers=2,
        bank_tenths=20,
        override_points={(16, 10): 12.0, (17, 10): 12.0, (18, 10): 12.0, (19, 10): 12.0},
    )
    res_fh = solve_deadline_h10(
        fh_state,
        fh_wide,
        policy=POLICY_BY_ID["S_new_default_u15"],
        chip_calendar=((10, "free_hit"),),
    )
    assert res_fh["feasible"] is True
    dec_fh = extract_decision_from_solution(fh_state, res_fh["sol"], fh_wide)
    assert dec_fh.chip == "free_hit"
    outcomes = OutcomeBatch(
        rules_version="2025-26",
        deadline=10,
        source_identity="synthetic",
        outcomes=tuple(
            (pid, Outcome(points=5, minutes=90, appeared=True))
            for pid in range(1, 20)
        ),
    )
    nxt = transition(fh_state, dec_fh, outcomes).state
    assert [p.player_id for p in nxt.squad] == [p.player_id for p in fh_state.squad]
    assert nxt.bank == fh_state.bank


def test_bench_boost_lineup_extraction() -> None:
    bb_state, bb_wide = _synthetic_state_and_wide(deadline=10, free_transfers=1, bank_tenths=10)
    res_bb = solve_deadline_h10(
        bb_state,
        bb_wide,
        policy=POLICY_BY_ID["S_new_default_u15"],
        chip_calendar=((10, "bench_boost"),),
    )
    assert res_bb["feasible"] is True
    dec_bb = extract_decision_from_solution(bb_state, res_bb["sol"], bb_wide)
    assert dec_bb.chip == "bench_boost"
    assert len(dec_bb.lineup.starters) == 11
    assert len(dec_bb.lineup.bench) == 4
    assert dec_bb.lineup.captain in dec_bb.lineup.starters
    assert dec_bb.lineup.vice in dec_bb.lineup.starters


def test_write_phase2_note_smoke(tmp_path: Path) -> None:
    state, wide = _synthetic_state_and_wide(
        deadline=10,
        free_transfers=2,
        override_points={(16, 10): 4.5, (16, 11): 8.0, (16, 12): 8.0},
    )
    s_rows, t_rows = run_counterfactual_pair(
        case_id="syn_note_test",
        season="2025-26",
        deadline=10,
        state=state,
        wide_df=wide,
        policy=POLICY_BY_ID["S_new_default_u15"],
        arm="strategic",
        chip_calendar=(),
    )
    out_note = tmp_path / "phase2-test-note.md"
    write_phase2_note(pd.DataFrame(s_rows), pd.DataFrame(t_rows), note_path=out_note)
    text = out_note.read_text(encoding="utf-8")
    assert "min_cert_margin" in text
    assert "reconciliation_abs_err" in text
    assert "other_path" in text


def test_validate_admissible_season_blocks_sealed_2026_27() -> None:
    validate_admissible_season("2024-25")
    validate_admissible_season("2025-26")
    with pytest.raises(ValueError, match="2026-27"):
        validate_admissible_season("2026-27")

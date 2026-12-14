"""TDD tests for Phase 3 FT Valuation & Transfer-Penalty Sensitivity Grid (#331)."""

from __future__ import annotations

from pathlib import Path
import sys

import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
FT_DIR = REPO_ROOT / "docs/research/ft-policy-validation"
if str(FT_DIR) not in sys.path:
    sys.path.insert(0, str(FT_DIR))

from backtesting.replay_state import Player, ReplayState  # noqa: E402
from backtesting.season_rules import get_rules  # noqa: E402
from common import PHASE3_CONFIGS, POLICY_BY_ID  # type: ignore[import-not-found]  # noqa: E402
from models.scoring_matrix import Position  # noqa: E402
from phase3_sensitivity import (  # type: ignore[import-not-found]  # noqa: E402
    PHASE3_PANEL_SPECS,
    compute_phase3_contrasts,
    compute_phase3_summary,
    load_completed_keys,
    run_sensitivity_cell,
    select_phase4_leaner_candidate,
    write_phase3_note,
)


def _synthetic_phase3_state_and_wide(
    *,
    deadline: int = 10,
    free_transfers: int = 3,
    bank_tenths: int = 20,
) -> tuple[ReplayState, pd.DataFrame]:
    rules = get_rules("2025-26")
    base_players: list[tuple[int, Position, int, int, float, float]] = [
        (1, "GK", 1, 50, 4.0, 90.0),
        (2, "GK", 2, 40, 0.0, 0.0),
        (3, "D", 1, 50, 4.0, 90.0),
        (4, "D", 2, 50, 4.0, 90.0),
        (5, "D", 3, 50, 4.0, 90.0),
        (6, "D", 4, 50, 4.0, 90.0),
        (7, "D", 5, 45, 2.0, 40.0),
        (8, "M", 1, 60, 4.0, 90.0),
        (9, "M", 3, 60, 4.0, 90.0),
        (10, "M", 4, 60, 4.0, 90.0),
        (11, "M", 5, 60, 4.0, 90.0),
        (12, "M", 6, 45, 0.0, 0.0),
        (13, "F", 2, 80, 8.0, 90.0),
        (14, "F", 3, 70, 4.0, 90.0),
        (15, "F", 6, 45, 0.0, 0.0),
        (16, "M", 7, 60, 7.0, 90.0),
        (17, "F", 7, 70, 6.5, 90.0),
    ]
    pos_map = {"GK": 1, "D": 2, "M": 3, "F": 4}
    gws = list(range(deadline, min(39, deadline + 10)))
    rows: list[dict[str, object]] = []
    squad: list[Player] = []
    for pid, pos, cid, price, pts, xm in base_players:
        row: dict[str, object] = {
            "player_id": pid,
            "position_id": pos_map[pos],
            "club_id": cid,
            "now_cost": price,
            "purchase_eligible": True,
        }
        for w in gws:
            row[f"{w}_Pts"] = float(pts)
            row[f"{w}_xMins"] = float(xm)
        rows.append(row)
        if pid <= 15:
            squad.append(Player(pid, pos, cid, price, price, True))

    state = ReplayState(
        rules_version="2025-26",
        squad=tuple(squad),
        bank=bank_tenths,
        rules_id=rules.rules_id,
        deadline=deadline,
        free_transfers=free_transfers,
        parent_hash="0" * 64,
    )
    return state, pd.DataFrame(rows)


def test_phase3_configs_and_panel_match_locked_spec() -> None:
    expected_ids = [
        "LEGACY_S0",
        "S0_legacy_u00",
        "S0_legacy_u15",
        "S0_legacy_u40",
        "S1_cap_at_3_u15",
        "S3_2ft_only_u15",
        "S_new_default_u00",
        "S_new_default_u15",
    ]
    assert [c.config_id for c in PHASE3_CONFIGS] == expected_ids
    assert POLICY_BY_ID["LEGACY_S0"].ft_objective_mode == "legacy_diff"
    assert POLICY_BY_ID["LEGACY_S0"].c_use == 0.40
    assert POLICY_BY_ID["LEGACY_S0"].c_waste == 0.40
    for cid in expected_ids[1:]:
        assert POLICY_BY_ID[cid].ft_objective_mode == "terminal_v2"
        assert POLICY_BY_ID[cid].c_waste == 0.50
    assert POLICY_BY_ID["S1_cap_at_3_u15"].margins == (2.40, 1.44, 0.00, 0.00)
    assert POLICY_BY_ID["S3_2ft_only_u15"].margins == (2.40, 0.00, 0.00, 0.00)
    assert len(PHASE3_PANEL_SPECS) == 5
    assert {s[0] for s in PHASE3_PANEL_SPECS} == {"2024-25", "2025-26"}


@pytest.mark.parametrize("policy_id", ["LEGACY_S0", "S1_cap_at_3_u15", "S_new_default_u15"])
def test_run_sensitivity_cell_reconciles_and_extracts_metrics(policy_id: str) -> None:
    state, wide = _synthetic_phase3_state_and_wide(deadline=10, free_transfers=3)
    row = run_sensitivity_cell(
        season="2025-26",
        deadline=10,
        deadline_label="mid_norm",
        state=state,
        wide_df=wide,
        policy=POLICY_BY_ID[policy_id],
        arm="strategic",
        chip_calendar=(),
    )
    assert row["feasible"] is True
    assert row["reconciliation_abs_err"] <= 1e-6
    assert row["solver_certified"] is True
    assert row["u_1"] >= 0
    assert row["b_11"] >= 1
    assert "GW10:(" in str(row["trajectory_compact"])


def test_compute_phase3_contrasts_and_leaner_selection_and_resume(tmp_path: Path) -> None:
    rows: list[dict[str, object]] = []
    # Build balanced 2-deadline x 5-b_1 synthetic grid across 8 configs & 2 arms
    roll_by_cfg = {
        "LEGACY_S0": 0.60,
        "S0_legacy_u00": 0.30,
        "S0_legacy_u15": 0.40,
        "S0_legacy_u40": 0.55,
        "S1_cap_at_3_u15": 0.25,
        "S3_2ft_only_u15": 0.20,
        "S_new_default_u00": 0.28,
        "S_new_default_u15": 0.35,
    }
    b11_by_cfg = {
        "LEGACY_S0": 3.0,
        "S0_legacy_u00": 2.0,
        "S0_legacy_u15": 2.2,
        "S0_legacy_u40": 2.8,
        "S1_cap_at_3_u15": 1.6,
        "S3_2ft_only_u15": 1.4,
        "S_new_default_u00": 1.8,
        "S_new_default_u15": 2.0,
    }
    for arm in ("strategic", "unconstrained"):
        for dl in (4, 11):
            for b1 in (1, 2, 3, 4, 5):
                for cfg in PHASE3_CONFIGS:
                    cid = cfg.config_id
                    is_roll = 1 if (b1 >= 3 and roll_by_cfg[cid] >= 0.4) or (b1 == 5 and roll_by_cfg[cid] >= 0.25) else 0
                    u1 = 0 if is_roll else 1
                    rows.append(
                        {
                            "season": "2025-26",
                            "deadline": dl,
                            "deadline_label": "syn",
                            "arm": arm,
                            "policy_id": cid,
                            "ft_objective_mode": cfg.ft_objective_mode,
                            "b_1": b1,
                            "feasible": True,
                            "status": "certified",
                            "solver_certified": True,
                            "u_1": u1,
                            "h_1": 0,
                            "roll_u1_eq_0": is_roll,
                            "u_total_1_10": 8 + u1,
                            "h_total_1_10": 0,
                            "max_b_t": 4 if is_roll else 3,
                            "b_11": b11_by_cfg[cid],
                            "gw1_xp_net": 52.0 if u1 else 50.0,
                            "total_xp_weighted": 360.0 + (0.2 if cid == "S3_2ft_only_u15" else 0.0),
                            "solver_incumbent": 360.0,
                            "solver_best_bound": 360.0,
                            "solver_actual_abs_gap": 0.0,
                            "solver_rel_gap": 0.0,
                            "reconciliation_abs_err": 0.0,
                            "trajectory_compact": "GW04:(1,1,0)",
                            "infeasibility_reason": "",
                        }
                    )
    raw_df = pd.DataFrame(rows)
    summary_df = compute_phase3_summary(raw_df)
    assert not summary_df.empty
    contrasts_df = compute_phase3_contrasts(raw_df)
    contrast_names = set(contrasts_df["contrast_id"].tolist())
    assert {
        "tail_cap3_vs_s0_u15",
        "tail_2ft_only_vs_s0_u15",
        "use_fee_s0_u15_vs_u00",
        "use_fee_s0_u40_vs_u00",
        "use_fee_snew_u15_vs_u00",
        "mode_terminal_v2_vs_legacy_diff_u40",
        "schedule_snew_vs_s0_u15",
    } <= contrast_names

    winner = select_phase4_leaner_candidate(raw_df)
    assert winner == "S3_2ft_only_u15"

    csv_path = tmp_path / "raw.csv"
    raw_df.iloc[:10].to_csv(csv_path, index=False)
    keys = load_completed_keys(csv_path)
    assert len(keys) == 10

    note_path = tmp_path / "phase3-note.md"
    write_phase3_note(raw_df, summary_df, contrasts_df, leaner_id=winner, note_path=note_path)
    txt = note_path.read_text(encoding="utf-8")
    assert "S3_2ft_only_u15" in txt
    assert "Metric Definitions & Direction" in txt


def test_run_sensitivity_cell_surfaces_infeasible_solver() -> None:
    st, wide = _synthetic_phase3_state_and_wide(deadline=10, free_transfers=1, bank_tenths=0)
    # 4 players from club 1 violates <=3/club constraint while all affordable unowned options are club 1
    bad_squad = tuple(
        Player(p.player_id, p.position, 1 if idx < 4 else p.club, 40, 40, True)
        for idx, p in enumerate(st.squad)
    )
    bad_state = ReplayState(
        rules_version=st.rules_version,
        squad=bad_squad,
        bank=0,
        rules_id=st.rules_id,
        deadline=10,
        free_transfers=1,
        parent_hash=st.parent_hash,
    )
    wide.loc[wide["player_id"].isin([p.player_id for p in bad_squad[:4]]), "club_id"] = 1
    wide.loc[~wide["player_id"].isin([p.player_id for p in bad_squad]), "now_cost"] = 999
    row = run_sensitivity_cell(
        season="2025-26",
        deadline=10,
        deadline_label="infeas_club_cap",
        state=bad_state,
        wide_df=wide,
        policy=POLICY_BY_ID["S_new_default_u15"],
        arm="strategic",
        chip_calendar=(),
    )
    assert row["feasible"] is False
    assert row["status"] == "infeasible"

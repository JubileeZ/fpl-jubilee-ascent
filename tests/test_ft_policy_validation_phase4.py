"""TDD tests for Phase 4 zero-lookahead rolling backtest, episode attribution & decision rule (#333)."""

from __future__ import annotations

import math
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
FT_DIR = REPO_ROOT / "docs/research/ft-policy-validation"
if str(FT_DIR) not in sys.path:
    sys.path.insert(0, str(FT_DIR))

from backtesting.replay_state import Lineup, Outcome, Player  # noqa: E402
from common import default_calendar_for_season  # type: ignore[import-not-found]  # noqa: E402
from phase4_backtest import (  # type: ignore[import-not-found]  # noqa: E402
    PHASE4_SEED_CALENDAR_NAMES,
    compute_episode_attribution,
    compute_post_match_xpts_from_frames,
    evaluate_decision_criteria,
    generate_causal_gw1_seeds,
    score_lineup_post_match_xpts,
    write_phase4_note,
)


def test_post_match_xpts_formula_and_lineup_scoring_exact() -> None:
    players_df = pd.DataFrame(
        [
            {"id": 1, "position_id": 1},  # GK
            {"id": 2, "position_id": 2},  # D
            {"id": 3, "position_id": 3},  # M
            {"id": 4, "position_id": 4},  # F
        ]
    )
    perf_df = pd.DataFrame(
        [
            # GK: 90m, 1 CS (+4 realized), 0 goals, 0 assists, 1 gc (0 realized ded), bonus 2, total=8
            # xG=0.05 (10*0.05=0.5), xA=0.0, xGC=0.5 -> exp_cs=4*exp(-0.5), exp_gc=-(0.25 - 0.25*(1-exp(-1)))
            {
                "player_id": 1,
                "gameweek_id": 1,
                "minutes": 90,
                "total_points": 8,
                "goals_scored": 0,
                "assists": 0,
                "clean_sheets": 1,
                "goals_conceded": 0,
                "expected_goals": 0.05,
                "expected_assists": 0.0,
                "expected_goals_conceded": 0.5,
            },
            # DEF DGW fixture 1 & 2: goal(6), assist(3), cs(4), gc_ded(-1) replaced cleanly and summed
            {
                "player_id": 2,
                "gameweek_id": 1,
                "minutes": 90,
                "total_points": 12,
                "goals_scored": 1,
                "assists": 0,
                "clean_sheets": 1,
                "goals_conceded": 0,
                "expected_goals": 0.2,
                "expected_assists": 0.1,
                "expected_goals_conceded": 0.4,
            },
            {
                "player_id": 2,
                "gameweek_id": 1,
                "minutes": 55,
                "total_points": 0,
                "goals_scored": 0,
                "assists": 0,
                "clean_sheets": 0,
                "goals_conceded": 2,
                "expected_goals": 0.0,
                "expected_assists": 0.0,
                "expected_goals_conceded": 1.2,
            },
            # MID: 90m, 0 goals, 1 assist, 1 cs, total=6
            {
                "player_id": 3,
                "gameweek_id": 1,
                "minutes": 90,
                "total_points": 6,
                "goals_scored": 0,
                "assists": 1,
                "clean_sheets": 1,
                "goals_conceded": 0,
                "expected_goals": 0.4,
                "expected_assists": 0.3,
                "expected_goals_conceded": 0.8,
            },
            # FWD: 90m, 1 goal, 0 assists, total=6; non-CS/GC unaffected
            {
                "player_id": 4,
                "gameweek_id": 1,
                "minutes": 90,
                "total_points": 6,
                "goals_scored": 1,
                "assists": 0,
                "clean_sheets": 0,
                "goals_conceded": 2,
                "expected_goals": 0.6,
                "expected_assists": 0.2,
                "expected_goals_conceded": 1.5,
            },
        ]
    )
    by_gw = compute_post_match_xpts_from_frames(perf_df, players_df, season="2025-26")
    pm = by_gw[1]

    exp_gk = (
        8.0
        - 4.0
        + 10.0 * 0.05
        + 4.0 * math.exp(-0.5)
        - (0.5 * 0.5 - 0.25 * (1.0 - math.exp(-1.0)))
    )
    assert pm[1] == pytest.approx(exp_gk, abs=1e-9)

    exp_d_row1 = (
        12.0 - 6.0 - 4.0 + 6.0 * 0.2 + 3.0 * 0.1 + 4.0 * math.exp(-0.4)
        - (0.5 * 0.4 - 0.25 * (1.0 - math.exp(-0.8)))
    )
    exp_d_row2 = (
        0.0 - (-1.0) + 0.0 - (0.5 * 1.2 - 0.25 * (1.0 - math.exp(-2.4)))
    )  # < 60 mins => exp_cs = 0
    assert pm[2] == pytest.approx(exp_d_row1 + exp_d_row2, abs=1e-9)

    exp_m = 6.0 - 3.0 - 1.0 + 5.0 * 0.4 + 3.0 * 0.3 + 1.0 * math.exp(-0.8)
    assert pm[3] == pytest.approx(exp_m, abs=1e-9)

    exp_f = 6.0 - 4.0 + 4.0 * 0.6 + 3.0 * 0.2
    assert pm[4] == pytest.approx(exp_f, abs=1e-9)


def test_score_lineup_post_match_xpts_autosub_and_captain_failover() -> None:
    players = tuple(
        [Player(1, "GK", 1, 50, 50, True), Player(2, "GK", 2, 40, 40, True)]
        + [Player(i, "D", i, 50, 50, True) for i in range(3, 8)]
        + [Player(i, "M", i, 60, 60, True) for i in range(8, 13)]
        + [Player(i, "F", i, 70, 70, True) for i in range(13, 16)]
    )
    lineup = Lineup(
        starters=(1, 3, 4, 5, 8, 9, 10, 11, 13, 14, 15),
        bench=(2, 6, 7, 12),
        captain=15,  # 0 minutes -> captaincy passes to vice (13)
        vice=13,
    )
    outcomes = {pid: Outcome(points=2, minutes=90, appeared=True) for pid in range(1, 16)}
    outcomes[15] = Outcome(points=0, minutes=0, appeared=False)
    pm_map = {pid: float(pid) for pid in range(1, 16)}

    gross, cap_inc = score_lineup_post_match_xpts(players, lineup, outcomes, pm_map, chip=None)
    # 15 subbed out by bench[1]=6; vice=13 doubles (+13.0)
    expected_gross = sum(pm_map[pid] for pid in (1, 3, 4, 5, 8, 9, 10, 11, 13, 14, 6))
    assert gross == pytest.approx(expected_gross, abs=1e-9)
    assert cap_inc == pytest.approx(13.0, abs=1e-9)


def test_generate_causal_gw1_seeds_produces_10_distinct_legal_squads(tmp_path: Path) -> None:
    pos_counts = [("GK", 1, 6), ("D", 2, 12), ("M", 3, 12), ("F", 4, 8)]
    rows: list[dict[str, object]] = []
    pid = 1
    for _, pos_id, n_pos in pos_counts:
        for idx in range(n_pos):
            club_id = (pid % 15) + 1
            price = 45 + (idx % 4) * 5
            base_pts = 5.5 - 0.15 * idx + (0.2 if pos_id in (3, 4) else 0.0)
            row: dict[str, object] = {
                "player_id": pid,
                "position_id": pos_id,
                "club_id": club_id,
                "now_cost": price,
                "purchase_eligible": True,
            }
            for w in range(1, 11):
                row[f"{w}_Pts"] = base_pts
                row[f"{w}_xMins"] = 90.0
            rows.append(row)
            pid += 1
    gw1_wide = pd.DataFrame(rows)
    seeds = generate_causal_gw1_seeds(
        "2025-26",
        gw1_wide,
        n_seeds=10,
        cache_dir=tmp_path / "seeds",
    )
    assert len(seeds) == 10
    squad_sigs = {tuple(sorted(p.player_id for p in st.squad)) for st, _ in seeds}
    assert len(squad_sigs) == 10
    cal_counts = {name: 0 for name in ("early_wildcard", "mid_wildcard", "late_wildcard")}
    for idx, (st, cal) in enumerate(seeds):
        assert st.deadline == 1
        assert st.bank >= 0
        assert tuple(cal) == default_calendar_for_season("2025-26", PHASE4_SEED_CALENDAR_NAMES[idx])
        cal_counts[PHASE4_SEED_CALENDAR_NAMES[idx]] += 1
    assert cal_counts == {"early_wildcard": 4, "mid_wildcard": 3, "late_wildcard": 3}


def test_episode_attribution_tau_cwait_gburst_and_primary_tagging() -> None:
    # Legacy trajectory GW2..9:
    # t0=2: leg rolls (b=2, u=0), alt triggers u=1 from S_2^leg -> tau = first t>2 where b_t<=2
    # Say b_3=3 (u=0), b_4=4 (u=0), b_5=5 (u=3 -> b_after=3?), b_6=3 (u=2 -> b_after=2) => b_7=2 <= 2 => tau=7!
    # Check non-overlapping primary: t0=3 overlaps 2..7 (secondary), t0=8 > 7 (primary)!
    leg_steps = {
        2: {"gw": 2, "b_t": 2, "u_t": 0, "h_t": 0, "chip": None, "pm_lineup_xpts": 50.0, "pm_net": 50.0, "hit_pts": 0.0},
        3: {"gw": 3, "b_t": 3, "u_t": 0, "h_t": 0, "chip": None, "pm_lineup_xpts": 51.0, "pm_net": 51.0, "hit_pts": 0.0},
        4: {"gw": 4, "b_t": 4, "u_t": 0, "h_t": 0, "chip": None, "pm_lineup_xpts": 52.0, "pm_net": 52.0, "hit_pts": 0.0},
        5: {"gw": 5, "b_t": 5, "u_t": 3, "h_t": 0, "chip": None, "pm_lineup_xpts": 60.0, "pm_net": 60.0, "hit_pts": 0.0},
        6: {"gw": 6, "b_t": 3, "u_t": 2, "h_t": 0, "chip": None, "pm_lineup_xpts": 58.0, "pm_net": 58.0, "hit_pts": 0.0},
        7: {"gw": 7, "b_t": 2, "u_t": 0, "h_t": 0, "chip": None, "pm_lineup_xpts": 49.0, "pm_net": 49.0, "hit_pts": 0.0},
        8: {"gw": 8, "b_t": 3, "u_t": 0, "h_t": 0, "chip": None, "pm_lineup_xpts": 45.0, "pm_net": 45.0, "hit_pts": 0.0},
        9: {"gw": 9, "b_t": 2, "u_t": 1, "h_t": 0, "chip": None, "pm_lineup_xpts": 48.0, "pm_net": 48.0, "hit_pts": 0.0},
    }
    # Branch from t0=2 (2..7) and t0=8 (8..9)
    alt_branch_2 = {
        2: {"pm_lineup_xpts": 53.0, "hit_pts": 0.0, "pm_net": 53.0, "u_t": 1},
        3: {"pm_lineup_xpts": 54.0, "hit_pts": 0.0, "pm_net": 54.0, "u_t": 1},
        4: {"pm_lineup_xpts": 54.0, "hit_pts": 4.0, "pm_net": 50.0, "u_t": 2},
        5: {"pm_lineup_xpts": 58.0, "hit_pts": 0.0, "pm_net": 58.0, "u_t": 0},
        6: {"pm_lineup_xpts": 57.0, "hit_pts": 0.0, "pm_net": 57.0, "u_t": 0},
        7: {"pm_lineup_xpts": 51.0, "hit_pts": 0.0, "pm_net": 51.0, "u_t": 1},
    }
    alt_branch_8 = {
        8: {"pm_lineup_xpts": 48.0, "hit_pts": 0.0, "pm_net": 48.0, "u_t": 1},
        9: {"pm_lineup_xpts": 50.0, "hit_pts": 0.0, "pm_net": 50.0, "u_t": 1},
    }
    ep1 = compute_episode_attribution(t0=2, leg_steps=leg_steps, alt_steps=alt_branch_2)
    assert ep1["tau"] == 7
    # Wait weeks (u_leg <= 1): GWs 2, 3, 4, 7 -> diffs (50-53) + (51-54) + (52-50) + (49-51) = -3 - 3 + 2 - 2 = -6
    # Burst weeks (u_leg >= 2): GWs 5, 6 -> diffs (60-58) + (58-57) = +2 + 1 = +3
    assert ep1["C_wait"] == pytest.approx(-6.0, abs=1e-9)
    assert ep1["G_burst"] == pytest.approx(3.0, abs=1e-9)
    assert ep1["C_wait"] + ep1["G_burst"] == pytest.approx(ep1["total_diff"], abs=1e-9)
    assert ep1["reconciliation_abs_err"] <= 1e-9

    ep2 = compute_episode_attribution(t0=8, leg_steps=leg_steps, alt_steps=alt_branch_8)
    assert ep2["tau"] == 9
    assert ep2["C_wait"] == pytest.approx(-5.0, abs=1e-9)
    assert ep2["G_burst"] == pytest.approx(0.0, abs=1e-9)

    # Primary tag rule on synthetic list
    t0s = [2, 3, 8]
    taus = [7, 7, 9]
    primary_flags = []
    prev_tau = 0
    for t0, tau in zip(t0s, taus, strict=True):
        is_p = t0 > prev_tau
        primary_flags.append(is_p)
        if is_p:
            prev_tau = tau
    assert primary_flags == [True, False, True]


def test_evaluate_decision_criteria_pass_fail_inconclusive_and_edge_cases() -> None:
    def _build_weekly(delta_pm_per_gw: float, delta_real_per_gw: float, delta_hits_total: float, delta_lineup_total: float) -> pd.DataFrame:
        rows: list[dict[str, object]] = []
        rng = np.random.default_rng(7)
        for season in ("2024-25", "2025-26"):
            for seed in range(10):
                noise = float(rng.normal(0.0, 0.01))
                for gw in range(1, 39):
                    for pol_id, is_alt in (("LEGACY_S0", False), ("S_alt", True)):
                        hit = (delta_hits_total / 38.0) if is_alt else 0.0
                        lineup_x = (50.0 + delta_lineup_total / 38.0) if is_alt else 50.0
                        pm_net = (50.0 + delta_pm_per_gw + noise) if is_alt else 50.0
                        real_net = (50.0 + delta_real_per_gw) if is_alt else 50.0
                        rows.append(
                            {
                                "season": season,
                                "seed": seed,
                                "arm": "strategic",
                                "policy_id": pol_id,
                                "gw": gw,
                                "pm_lineup_xpts": lineup_x,
                                "hit_pts": hit,
                                "pm_net": pm_net,
                                "realized_net": real_net,
                                "certified": True,
                            }
                        )
        return pd.DataFrame(rows)

    ep_pass = pd.DataFrame(
        [{"season": "2025-26", "seed": 0, "arm": "strategic", "alt_policy": "S_alt", "t0": 2, "b_t0": 2, "is_primary": True, "C_wait": -2.0, "G_burst": 0.5, "C_wait_plus_G_burst": -1.5}]
    )
    ep_fail = pd.DataFrame(
        [{"season": "2025-26", "seed": 0, "arm": "strategic", "alt_policy": "S_alt", "t0": 2, "b_t0": 2, "is_primary": True, "C_wait": 0.5, "G_burst": 0.0, "C_wait_plus_G_burst": 0.5}]
    )

    # 1. Clear PASS
    v_pass = evaluate_decision_criteria(
        _build_weekly(delta_pm_per_gw=0.15, delta_real_per_gw=0.05, delta_hits_total=2.0, delta_lineup_total=10.0),
        ep_pass,
        arm="strategic",
        alt_policy="S_alt",
        bootstrap_reps=300,
    )
    assert v_pass["verdict"] == "PASS"
    assert v_pass["crit1_pass"] is True
    assert v_pass["crit2_pass"] is True
    assert v_pass["crit3_pass"] is True

    # 2. Predeclared nonpositive-gain edge case: delta_lineup_xpts <= 0, delta_hits > 0 -> Criterion 2 FAILS immediately
    v_edge_fail = evaluate_decision_criteria(
        _build_weekly(delta_pm_per_gw=0.15, delta_real_per_gw=0.0, delta_hits_total=1.0, delta_lineup_total=-1.0),
        ep_pass,
        arm="strategic",
        alt_policy="S_alt",
        bootstrap_reps=300,
    )
    assert v_edge_fail["crit2_hit_eff_pass"] is False
    assert v_edge_fail["crit2_pass"] is False
    assert v_edge_fail["verdict"] == "FAIL"

    # 3. Nonpositive lineup gain with delta_hits <= 0 -> hit_eff passes
    v_edge_ok = evaluate_decision_criteria(
        _build_weekly(delta_pm_per_gw=0.15, delta_real_per_gw=0.0, delta_hits_total=0.0, delta_lineup_total=-1.0),
        ep_pass,
        arm="strategic",
        alt_policy="S_alt",
        bootstrap_reps=300,
    )
    assert v_edge_ok["crit2_hit_eff_pass"] is True

    # 4. Inconclusive when gain < +3.0 or ep_fail
    v_inc = evaluate_decision_criteria(
        _build_weekly(delta_pm_per_gw=0.04, delta_real_per_gw=0.0, delta_hits_total=0.0, delta_lineup_total=2.0),
        ep_fail,
        arm="strategic",
        alt_policy="S_alt",
        bootstrap_reps=300,
    )
    assert v_inc["verdict"] in {"INCONCLUSIVE", "FAIL"}

    # 5. Note smoke test
    out_note = FT_DIR / ".tmp_test_phase4_note.md"
    try:
        traj_df = pd.DataFrame(
            [
                {
                    "season": "2025-26",
                    "seed": 0,
                    "arm": "strategic",
                    "policy_id": "LEGACY_S0",
                    "realized_net_total": 2100.0,
                    "pm_net_total": 2050.0,
                    "exante_gw1_net_total": 2020.0,
                    "hit_pts_total": 8.0,
                    "ft_wasted_cap": 1,
                    "unspent_ft_gt1_gw38": 0,
                    "share_gws_enter_ge4_ft": 0.1,
                    "conv_ge3_transfers": 0.5,
                    "gw19_team_value": 1020,
                    "gw19_sell_value": 1010,
                    "gw30_team_value": 1030,
                    "gw30_sell_value": 1015,
                    "n_certified_solves": 36,
                    "n_time_capped_solves": 2,
                }
            ]
        )
        write_phase4_note(
            traj_df=traj_df,
            ep_df=ep_pass,
            verdict_df=pd.DataFrame([v_pass]),
            stage4a_leader="S_alt",
            note_path=out_note,
        )
        text = out_note.read_text(encoding="utf-8")
        assert "PASS" in text
        assert "Metric Definitions & Direction" in text
    finally:
        out_note.unlink(missing_ok=True)

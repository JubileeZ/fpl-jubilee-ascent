"""Unit tests for the causal S-1 schedule-strength bias diagnostic runner."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import numpy as np
import pandas as pd

_RUNNER_PATH: Path = (
    Path(__file__).resolve().parents[1] / "docs/research/schedule-strength-bias-2025-26/runner.py"
)


def _load_runner() -> ModuleType:
    spec = importlib.util.spec_from_file_location("schedule_strength_bias_runner", _RUNNER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_MOD = _load_runner()
attach_past_and_next_sos = _MOD.attach_past_and_next_sos
compute_quartile_bias_table = _MOD.compute_quartile_bias_table
compute_schedule_flip_table = _MOD.compute_schedule_flip_table
fit_schedule_adjusted_club_ratings = _MOD.fit_schedule_adjusted_club_ratings
join_causal_forecasts_with_actuals = _MOD.join_causal_forecasts_with_actuals


def test_ridge_poisson_club_ratings_deconfound_imbalanced_schedule() -> None:
    """Strong club facing tough defences vs weaker club facing leaky defences should rank cleanly."""
    # True latent strengths across 6 clubs (1..6)
    true_att = {1: 0.25, 2: 0.00, 3: 0.15, 4: 0.05, 5: -0.20, 6: -0.25}
    true_def = {1: -0.40, 2: -0.45, 3: -0.45, 4: 0.05, 5: 0.60, 6: 0.65}
    home_beta = 0.20
    intercept = 0.25

    # Give Club 2 an easy attacking schedule (repeatedly faces Clubs 5 & 6)
    # and Club 1 a hard attacking schedule (repeatedly faces Clubs 2 & 3),
    # while keeping enough cross-links for identifiability.
    pairings = [
        (1, 2), (1, 3), (2, 5), (2, 6), (3, 4), (4, 5), (5, 6),
        (2, 1), (3, 1), (5, 2), (6, 2), (4, 3), (5, 4), (6, 5),
        (1, 3), (2, 6), (1, 2), (2, 5), (3, 4), (4, 6), (3, 5),
        (3, 1), (6, 2), (2, 1), (5, 2), (4, 3), (6, 4), (5, 3),
        (1, 3), (2, 6), (1, 3), (2, 5),
        (3, 1), (6, 2), (3, 1), (5, 2),
    ]
    rows: list[dict[str, object]] = []
    fid = 1
    for gw_idx, (h, a) in enumerate(pairings, start=1):
        mu_h = float(np.exp(intercept + home_beta + true_att[h] + true_def[a]))
        mu_a = float(np.exp(intercept + true_att[a] + true_def[h]))
        rows.append(
            {
                "fixture_id": fid,
                "gameweek_id": gw_idx,
                "club_id": h,
                "opponent_id": a,
                "is_home": True,
                "xg_for": mu_h,
                "xg_against": mu_a,
            }
        )
        rows.append(
            {
                "fixture_id": fid,
                "gameweek_id": gw_idx,
                "club_id": a,
                "opponent_id": h,
                "is_home": False,
                "xg_for": mu_a,
                "xg_against": mu_h,
            }
        )
        fid += 1

    club_fx = pd.DataFrame(rows)
    raw_means = club_fx.groupby("club_id")["xg_for"].mean()
    # Confirm the trap exists in raw averages: Club 2 has higher raw xG than Club 1
    assert raw_means[2] > raw_means[1]

    ratings = fit_schedule_adjusted_club_ratings(club_fx, l2_reg=0.1)
    assert ratings["home_beta"] > 0.15
    assert ratings["att"][1] > ratings["att"][2]
    assert ratings["def_"][6] > ratings["def_"][1]


def test_strict_causality_no_future_leakage() -> None:
    """Perturbing GW12+ outcomes must not alter GW11 causal club ratings or past SOS."""
    fixtures_rows: list[dict[str, object]] = []
    perf_rows: list[dict[str, object]] = []
    clubs = [1, 2, 3, 4]
    fid = 1
    for gw in range(1, 15):
        pairs = [(1, 2), (3, 4)] if gw % 2 == 1 else [(1, 3), (2, 4)]
        for h, a in pairs:
            fixtures_rows.append(
                {
                    "id": fid,
                    "gameweek_id": gw,
                    "home_club_id": h,
                    "away_club_id": a,
                    "finished": True,
                }
            )
            for cid, opp, home_flag in ((h, a, True), (a, h, False)):
                pid = cid * 10 + 1
                perf_rows.append(
                    {
                        "player_id": pid,
                        "fixture_id": fid,
                        "gameweek_id": gw,
                        "opponent_club_id": opp,
                        "was_home": home_flag,
                        "minutes": 90,
                        "expected_goals": 0.40 if cid in (1, 3) else 0.15,
                        "expected_assists": 0.20,
                        "expected_goals_conceded": 1.10,
                        "goals_scored": 0,
                        "assists": 0,
                        "clean_sheets": 0,
                        "goals_conceded": 1,
                    }
                )
            fid += 1

    fixtures_df = pd.DataFrame(fixtures_rows)
    perf_base = pd.DataFrame(perf_rows)
    perf_perturbed = perf_base.copy()
    perf_perturbed.loc[perf_perturbed["gameweek_id"] >= 12, "expected_goals"] = 9.5

    pred_rows = [
        {
            "player_id": cid * 10 + 1,
            "fixture_id": int(fixtures_df.loc[fixtures_df["gameweek_id"] == 11, "id"].iloc[0]),
            "gameweek_id": 11,
            "position_id": 3,
            "club_id": cid,
            "opponent_id": 2 if cid == 1 else (1 if cid == 2 else (4 if cid == 3 else 3)),
            "is_home": cid in (1, 3),
            "difficulty": 3.0,
            "projected_minutes": 85.0,
            "per90_xg": 0.30,
            "per90_xa": 0.20,
            "per90_goals_conceded": 1.10,
            "xp_goals": 1.5,
            "xp_assists": 0.6,
            "xp_clean_sheet": 0.3,
            "xp_conceded": 0.0,
            "raw_opp_xg": 1.2,
            "raw_opp_xgc": 1.2,
            "raw_league_xg": 1.2,
            "raw_league_xgc": 1.2,
            "own_raw_xg": 1.2,
            "matchup_applied": True,
        }
        for cid in clubs
    ]
    joined = pd.DataFrame(pred_rows)

    out_base, _, rat_base = attach_past_and_next_sos(joined, perf_base, fixtures_df)
    out_pert, _, rat_pert = attach_past_and_next_sos(joined, perf_perturbed, fixtures_df)

    assert rat_base[11]["att"] == rat_pert[11]["att"]
    assert rat_base[11]["def_"] == rat_pert[11]["def_"]
    np.testing.assert_allclose(
        out_base["past_sos_att_causal"].to_numpy(),
        out_pert["past_sos_att_causal"].to_numpy(),
        equal_nan=True,
    )
    np.testing.assert_allclose(
        out_base["past_sos_def_causal"].to_numpy(),
        out_pert["past_sos_def_causal"].to_numpy(),
        equal_nan=True,
    )


def test_quartile_and_flip_bias_direction() -> None:
    """Easy-past over-projection vs hard-past under-projection yields positive spread and p < 0.05."""
    rows: list[dict[str, object]] = []
    for gw in range(6, 19):
        for idx in range(12):
            # idx 0..3 = easy past (high past_sos_att, hard next = low next_sos_att) -> positive bias
            # idx 4..7 = mid
            # idx 8..11 = hard past (low past_sos_att, easy next = high next_sos_att) -> negative bias
            if idx < 4:
                past_att = 1.35 + 0.02 * (3 - idx)
                next_att = 0.72
                bias = 0.25
            elif idx < 8:
                past_att = 1.00
                next_att = 1.00
                bias = 0.00
            else:
                past_att = 0.70 - 0.02 * (idx - 8)
                next_att = 1.35
                bias = -0.25

            actual_xg = 0.30
            forecast_goals = actual_xg + bias
            rows.append(
                {
                    "player_id": 100 + idx,
                    "fixture_id": gw * 100 + idx,
                    "gameweek_id": gw,
                    "position_id": 4,
                    "pos_goal_pts": 4.0,
                    "pos_cs_pts": 0.0,
                    "prior_played_minutes": 450.0,
                    "actual_minutes": 90.0,
                    "past_sos_att_causal": past_att,
                    "past_sos_def_causal": 1.0,
                    "past_sos_att_oracle": past_att,
                    "past_sos_def_oracle": 1.0,
                    "next_sos_att_causal": next_att,
                    "next_sos_def_causal": 1.0,
                    "next_sos_att_oracle": next_att,
                    "next_sos_def_oracle": 1.0,
                    "forecast_goals": forecast_goals,
                    "forecast_assists": 0.10,
                    "xp_goals": forecast_goals * 4.0,
                    "xp_assists": 0.30,
                    "xp_clean_sheet": 0.0,
                    "xp_conceded": 0.0,
                    "actual_xg": actual_xg,
                    "actual_goals": actual_xg,
                    "actual_xa": 0.10,
                    "actual_assists": 0.10,
                    "actual_clean_sheets": 0.0,
                    "actual_xp_cs_twin": 0.0,
                    "actual_xp_conceded": 0.0,
                }
            )

    df = pd.DataFrame(rows)
    q_tbl = compute_quartile_bias_table(df)
    q_hit = q_tbl[
        (q_tbl["sos_lens"] == "causal")
        & (q_tbl["window"] == "GW6_18")
        & (q_tbl["pool"] == "appeared")
        & (q_tbl["position_group"] == "MID_FWD")
        & (q_tbl["metric"] == "goals_bias_vs_xg")
    ].iloc[0]
    assert q_hit["spread_q1_minus_q4"] > 0.40
    assert q_hit["gw_clustered_p_gt0"] < 0.05

    f_tbl = compute_schedule_flip_table(df)
    f_hit = f_tbl[
        (f_tbl["sos_lens"] == "causal")
        & (f_tbl["window"] == "GW6_18")
        & (f_tbl["pool"] == "appeared")
        & (f_tbl["position_group"] == "MID_FWD")
        & (f_tbl["metric"] == "goals_bias_vs_xg")
    ].iloc[0]
    assert f_hit["flip_spread_a_minus_b"] > 0.40
    assert f_hit["gw_clustered_p_gt0"] < 0.05


def test_position_specific_goal_point_divisors() -> None:
    """xp_goals converts to forecast_goals via 10/6/5/4 by position_id (1/2/3/4)."""
    pred_df = pd.DataFrame(
        [
            {"player_id": 1, "fixture_id": 101, "gameweek_id": 6, "position_id": 1, "xp_goals": 1.0, "xp_assists": 0.3, "xp_clean_sheet": 1.6},
            {"player_id": 2, "fixture_id": 102, "gameweek_id": 6, "position_id": 2, "xp_goals": 1.2, "xp_assists": 0.3, "xp_clean_sheet": 1.2},
            {"player_id": 3, "fixture_id": 103, "gameweek_id": 6, "position_id": 3, "xp_goals": 2.5, "xp_assists": 0.6, "xp_clean_sheet": 0.3},
            {"player_id": 4, "fixture_id": 104, "gameweek_id": 6, "position_id": 4, "xp_goals": 2.0, "xp_assists": 0.3, "xp_clean_sheet": 0.0},
        ]
    )
    perf_df = pd.DataFrame(
        [
            {"player_id": pid, "fixture_id": 100 + pid, "gameweek_id": 6, "minutes": 90}
            for pid in (1, 2, 3, 4)
        ]
    )
    joined, stats = join_causal_forecasts_with_actuals(pred_df, perf_df)
    assert stats["unmatched_played_rows"] == 0
    joined = joined.sort_values("player_id").reset_index(drop=True)
    np.testing.assert_allclose(joined["forecast_goals"].to_numpy(), [0.10, 0.20, 0.50, 0.50])
    np.testing.assert_allclose(joined["forecast_assists"].to_numpy(), [0.10, 0.10, 0.20, 0.10])
    np.testing.assert_allclose(joined["forecast_cs_prob"].to_numpy(), [0.40, 0.30, 0.0, 0.0])

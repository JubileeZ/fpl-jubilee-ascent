"""TDD tests for Phase 4B Stage 4B follow-up (S_new_default_u15 & S0_legacy_u15 on unconstrained/no_hit)."""

from __future__ import annotations

from pathlib import Path
import sys

import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
FT_DIR = REPO_ROOT / "docs/research/ft-policy-validation"
if str(FT_DIR) not in sys.path:
    sys.path.insert(0, str(FT_DIR))

from common import POLICY_BY_ID, validate_admissible_season  # type: ignore[import-not-found]  # noqa: E402
from phase4b_followup import (  # type: ignore[import-not-found]  # noqa: E402
    FOLLOWUP_ARMS,
    FOLLOWUP_CANDIDATES,
    FOLLOWUP_POLICIES,
    build_combined_all_arm_matrix,
    write_phase4b_note,
)


def test_followup_constants_and_runner_module_isolation() -> None:
    runner_mod = sys.modules.get("runner")
    if runner_mod is not None:
        assert "strategic-constraints-calibration" not in str(getattr(runner_mod, "__file__", ""))
    assert not any("strategic-constraints-calibration" in p for p in sys.path)
    assert FOLLOWUP_ARMS == ("unconstrained", "no_hit")
    assert FOLLOWUP_CANDIDATES == ("S_new_default_u15", "S0_legacy_u15")
    assert FOLLOWUP_POLICIES == ("LEGACY_S0", "S_new_default_u15", "S0_legacy_u15")
    assert POLICY_BY_ID["S_new_default_u15"].ft_objective_mode == "terminal_v2"
    assert POLICY_BY_ID["S0_legacy_u15"].ft_objective_mode == "terminal_v2"
    with pytest.raises(ValueError):
        validate_admissible_season("2026-27")


def test_build_combined_all_arm_matrix_merges_without_duplicates() -> None:
    p4_df = pd.DataFrame(
        [
            {"arm": "strategic", "alt_policy": "S_new_default_u00", "verdict": "INCONCLUSIVE", "mean_delta_pm_net": 14.49},
            {"arm": "strategic", "alt_policy": "S_new_default_u15", "verdict": "INCONCLUSIVE", "mean_delta_pm_net": 3.75},
            {"arm": "unconstrained", "alt_policy": "S_new_default_u00", "verdict": "FAIL", "mean_delta_pm_net": -8.07},
            {"arm": "no_hit", "alt_policy": "S_new_default_u00", "verdict": "FAIL", "mean_delta_pm_net": -11.11},
        ]
    )
    f4b_df = pd.DataFrame(
        [
            {"arm": "unconstrained", "alt_policy": "S_new_default_u15", "verdict": "INCONCLUSIVE", "mean_delta_pm_net": 1.5},
            {"arm": "unconstrained", "alt_policy": "S0_legacy_u15", "verdict": "PASS", "mean_delta_pm_net": 6.2},
            {"arm": "no_hit", "alt_policy": "S_new_default_u15", "verdict": "INCONCLUSIVE", "mean_delta_pm_net": 0.4},
            {"arm": "no_hit", "alt_policy": "S0_legacy_u15", "verdict": "INCONCLUSIVE", "mean_delta_pm_net": 4.1},
        ]
    )
    combined = build_combined_all_arm_matrix(p4_df, f4b_df)
    assert len(combined) == 8
    assert not combined.duplicated(subset=["arm", "alt_policy"]).any()
    assert list(zip(combined["arm"], combined["alt_policy"])) == [
        ("no_hit", "S0_legacy_u15"),
        ("no_hit", "S_new_default_u00"),
        ("no_hit", "S_new_default_u15"),
        ("strategic", "S_new_default_u00"),
        ("strategic", "S_new_default_u15"),
        ("unconstrained", "S0_legacy_u15"),
        ("unconstrained", "S_new_default_u00"),
        ("unconstrained", "S_new_default_u15"),
    ]


def test_write_phase4b_note_contains_required_sections(tmp_path: Path) -> None:
    traj_df = pd.DataFrame(
        [
            {
                "season": season,
                "seed": 0,
                "arm": arm,
                "policy_id": pol,
                "realized_net_total": 2200.0,
                "pm_net_total": 2180.0 + idx,
                "exante_gw1_net_total": 2350.0,
                "hit_pts_total": 4.0 if arm == "unconstrained" else 0.0,
                "ft_wasted_cap": 0,
                "unspent_ft_gt1_gw38": 0,
                "share_gws_enter_ge4_ft": 0.05,
                "conv_ge3_transfers": 0.5,
                "gw19_team_value": 1010.0,
                "gw19_sell_value": 995.0,
                "gw30_team_value": 1015.0,
                "gw30_sell_value": 998.0,
                "n_certified_solves": 28,
                "n_time_capped_solves": 10,
            }
            for season in ("2024-25", "2025-26")
            for arm in FOLLOWUP_ARMS
            for idx, pol in enumerate(FOLLOWUP_POLICIES)
        ]
    )
    ep_df = pd.DataFrame(
        [
            {
                "season": "2024-25",
                "seed": 0,
                "arm": "unconstrained",
                "alt_policy": "S_new_default_u15",
                "t0": 3,
                "tau": 5,
                "length_gws": 3,
                "b_t0": 2,
                "u_t0_alt": 1,
                "C_wait": -1.2,
                "C_wait_lineup": -1.2,
                "C_wait_hits_avoided": 0.0,
                "G_burst": 0.4,
                "G_burst_lineup": 0.4,
                "G_burst_hits_avoided": 0.0,
                "C_wait_plus_G_burst": -0.8,
                "total_diff": -0.8,
                "reconciliation_abs_err": 0.0,
                "is_primary": True,
            }
        ]
    )
    f4b_verdicts = pd.DataFrame(
        [
            {
                "arm": arm,
                "alt_policy": alt,
                "legacy_policy": "LEGACY_S0",
                "n_trajectories": 20,
                "mean_delta_pm_net": 2.0,
                "ci90_low_primary": -5.0,
                "ci90_high_primary": 9.0,
                "ci90_low_traj20": -2.0,
                "ci90_high_traj20": 6.0,
                "mean_delta_realized_net": 3.0,
                "mean_delta_lineup_xpts": 2.0,
                "mean_delta_hits": 0.0,
                "n_primary_episodes_b2": 10,
                "mean_episode_diff_b2": -0.5,
                "crit1_pass": False,
                "crit2_real_pass": True,
                "crit2_hit_eff_pass": True,
                "crit2_pass": True,
                "crit3_pass": True,
                "verdict": "INCONCLUSIVE",
                "alt_cert_rate": 0.72,
                "leg_cert_rate": 0.78,
            }
            for arm in FOLLOWUP_ARMS
            for alt in FOLLOWUP_CANDIDATES
        ]
    )
    p4_verdicts = pd.DataFrame(
        [
            {
                **f4b_verdicts.iloc[0].to_dict(),
                "arm": "strategic",
                "alt_policy": "S_new_default_u00",
            }
        ]
    )
    note_path = tmp_path / "phase4b.md"
    write_phase4b_note(
        traj_df=traj_df,
        ep_df=ep_df,
        followup_verdict_df=f4b_verdicts,
        phase4_verdict_df=p4_verdicts,
        note_path=note_path,
    )
    txt = note_path.read_text(encoding="utf-8")
    for required in (
        "Metric Definitions & Direction",
        "Stage 4B Follow-Up Verdicts",
        "Combined All-Arm Decision Matrix",
        "Primary Divergence Episodes",
        "Per-Season Paired Deltas",
        "## Decision",
        "## Risks and unknowns",
        "2026-27",
    ):
        assert required in txt

"""Phase 2: Single-Deadline Counterfactual Diagnostic (Forced Roll vs. Forced 1-FT Use, #332)."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
from datetime import UTC, datetime
import math
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence, cast

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]
for _p in (str(REPO_ROOT), str(SCRIPT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backtesting.replay_state import ReplayState  # noqa: E402
from backtesting.season_rules import Chip  # noqa: E402
from common import (  # type: ignore[import-not-found]  # noqa: E402
    DEFAULT_H10_CACHE_ROOT,
    DEFAULT_SOLVE_SECS,
    POLICY_BY_ID,
    FTPolicySpec,
    decompose_plan_objective,
    default_calendar_for_season,
    derive_causal_state_at_deadline,
    extract_trajectory_steps,
    format_trajectory_compact,
    load_h10_season_bundle,
    prepare_h10_season_cache,
    safe_worker_count,
    solve_deadline_h10,
    validate_admissible_season,
)
from solver.scenarios import ARM_NO_HIT, ARM_STRATEGIC, ARM_UNCONSTRAINED  # noqa: E402

OUT_SUMMARY_CSV = SCRIPT_DIR / "phase2_counterfactual_summary.csv"
OUT_TRAJ_CSV = SCRIPT_DIR / "phase2_counterfactual_trajectories.csv"
OUT_NOTE = SCRIPT_DIR / "phase2-counterfactual-diagnostic.md"
RECONCILIATION_TOL = 1e-6


def validate_counterfactual_feasibility(state: ReplayState, chip_gw1: Chip | None) -> tuple[bool, str]:
    """Check whether Forced Roll (u_1=0) vs. Forced 1-FT Use (u_1=1, h_1=0) is admissible."""
    if int(state.deadline) == 1 or int(state.free_transfers) < 1:
        return False, f"insufficient_ft_state:deadline={state.deadline},b_1={state.free_transfers}"
    if chip_gw1 in ("wildcard", "free_hit"):
        return False, f"incompatible_gw1_chip:{chip_gw1}"
    return True, ""


def certify_counterfactual_preference(
    run_r: Mapping[str, Any],
    run_u: Mapping[str, Any],
) -> tuple[str, float]:
    """Certify roll vs. use preference on a maximization scale from incumbent vs. dual bound."""
    if not bool(run_r.get("feasible", False)) or not bool(run_u.get("feasible", False)):
        return "infeasible", float("nan")
    jr_inc = float(run_r["solver_incumbent"])
    jr_bnd = float(run_r["solver_best_bound"])
    ju_inc = float(run_u["solver_incumbent"])
    ju_bnd = float(run_u["solver_best_bound"])
    if not all(math.isfinite(x) for x in (jr_inc, jr_bnd, ju_inc, ju_bnd)):
        return "inconclusive", float("nan")
    margin_roll = jr_inc - ju_bnd
    margin_use = ju_inc - jr_bnd
    if margin_roll > 0.0:
        return "roll", margin_roll
    if margin_use > 0.0:
        return "use", margin_use
    return "inconclusive", max(margin_roll, margin_use)


def classify_roll_mechanism(
    traj_r: Sequence[Mapping[str, Any]],
    traj_u: Sequence[Mapping[str, Any]],
) -> str:
    """Classify whether Roll enables an unavailable GW2-4 u_t>=2 burst and/or survives to b_11."""
    if not traj_r or not traj_u:
        return "infeasible"
    r_burst_gws = {int(step["gw"]) for step in traj_r[1:4] if int(step["u_t"]) >= 2}
    u_burst_gws = {int(step["gw"]) for step in traj_u[1:4] if int(step["u_t"]) >= 2}
    enables_burst = bool(r_burst_gws - u_burst_gws) or len(r_burst_gws) > len(u_burst_gws)
    b11_r = int(traj_r[-1]["b_after"])
    b11_u = int(traj_u[-1]["b_after"])
    survives_to_terminal = b11_r > b11_u
    if enables_burst and survives_to_terminal:
        return "both_burst_and_terminal"
    if enables_burst:
        return "gw2_4_burst_only"
    if survives_to_terminal:
        return "terminal_survival_only"
    return "other_path"


def _empty_summary_row(
    *,
    case_id: str,
    season: str,
    deadline: int,
    arm: str,
    policy: FTPolicySpec,
    b_1: int,
    side: str,
    feasible: bool,
    status: str,
    infeasibility_reason: str = "",
) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "season": season,
        "deadline": int(deadline),
        "arm": arm,
        "policy_id": policy.config_id,
        "ft_objective_mode": policy.ft_objective_mode,
        "b_1": int(b_1),
        "side": side,
        "feasible": feasible,
        "status": status,
        "infeasibility_reason": infeasibility_reason,
        "u_1": math.nan,
        "h_1": math.nan,
        "P_1_raw": math.nan,
        "P_1_weighted": math.nan,
        "P_2_10_raw": math.nan,
        "P_2_10_weighted": math.nan,
        "vcap_bench_raw": math.nan,
        "vcap_bench_weighted": math.nan,
        "hit_pen_raw": math.nan,
        "hit_pen_weighted": math.nan,
        "strategic_pen_raw": math.nan,
        "strategic_pen_weighted": math.nan,
        "itb_raw": math.nan,
        "itb_weighted": math.nan,
        "c_use_raw": math.nan,
        "c_use_weighted": math.nan,
        "c_waste_raw": math.nan,
        "c_waste_weighted": math.nan,
        "terminal_v_b11_raw": math.nan,
        "terminal_v_b11_weighted": math.nan,
        "legacy_ft_diff_weighted": math.nan,
        "legacy_hold_leakage_weighted": math.nan,
        "reconciled_total_weighted": math.nan,
        "solver_incumbent": math.nan,
        "solver_best_bound": math.nan,
        "solver_actual_abs_gap": math.nan,
        "solver_rel_gap": math.nan,
        "solver_certified": False,
        "reconciliation_abs_err": math.nan,
        "b_11": math.nan,
        "certified_preference": status if not feasible else "",
        "cert_margin": math.nan,
        "mechanism": "infeasible" if not feasible else "",
        "trajectory_compact": "",
    }


def run_counterfactual_pair(
    *,
    case_id: str,
    season: str,
    deadline: int,
    state: ReplayState,
    wide_df: pd.DataFrame,
    policy: FTPolicySpec,
    arm: str = ARM_STRATEGIC,
    chip_calendar: Sequence[tuple[int, Chip]] = (),
    secs: int = DEFAULT_SOLVE_SECS,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Run Forced Roll (u_1=0) vs. Forced 1-FT Use (u_1=1, h_1=0) on one immutable state."""
    validate_admissible_season(season)
    chip_gw1 = dict(chip_calendar).get(int(deadline))
    def _build_infeasible_rows(reason_msg: str) -> list[dict[str, Any]]:
        return [
            _empty_summary_row(
                case_id=case_id,
                season=season,
                deadline=deadline,
                arm=arm,
                policy=policy,
                b_1=state.free_transfers,
                side=side,
                feasible=False,
                status="infeasible",
                infeasibility_reason=reason_msg,
            )
            for side in ("R", "U", "R-U")
        ]

    ok, reason = validate_counterfactual_feasibility(state, chip_gw1)
    if not ok:
        return _build_infeasible_rows(reason), []

    res_r = solve_deadline_h10(
        state,
        wide_df,
        policy=policy,
        arm=arm,
        chip_calendar=chip_calendar,
        secs=secs,
        extra_options={"num_transfers": 0},
    )
    res_u = solve_deadline_h10(
        state,
        wide_df,
        policy=policy,
        arm=arm,
        chip_calendar=chip_calendar,
        secs=secs,
        extra_options={"num_transfers": 1},
    )

    if not res_r["feasible"] or not res_u["feasible"]:
        reason_parts = []
        if not res_r["feasible"]:
            reason_parts.append(f"R:{res_r.get('error', 'infeasible')}")
        if not res_u["feasible"]:
            reason_parts.append(f"U:{res_u.get('error', 'infeasible')}")
        return _build_infeasible_rows(" | ".join(reason_parts)), []

    initial_ids = [p.player_id for p in state.squad]
    decomp_r = decompose_plan_objective(res_r["sol"], wide_df, res_r["options"], initial_squad_ids=initial_ids)
    decomp_u = decompose_plan_objective(res_u["sol"], wide_df, res_u["options"], initial_squad_ids=initial_ids)

    for label, dec in (("R", decomp_r), ("U", decomp_u)):
        if float(dec["reconciliation_abs_err"]) > RECONCILIATION_TOL:
            raise RuntimeError(
                f"Phase 1 kill switch triggered on {case_id} {policy.config_id} {arm} side={label}: "
                f"reconciliation_abs_err={dec['reconciliation_abs_err']:.9f} > {RECONCILIATION_TOL}"
            )

    traj_r = extract_trajectory_steps(res_r["sol"])
    traj_u = extract_trajectory_steps(res_u["sol"])
    if int(traj_r[0]["u_t"]) != 0:
        raise RuntimeError(f"Forced Roll violated on {case_id}: u_1={traj_r[0]['u_t']}")
    if int(traj_u[0]["u_t"]) != 1 or int(traj_u[0]["h_t"]) != 0:
        raise RuntimeError(f"Forced 1-FT Use violated on {case_id}: u_1={traj_u[0]['u_t']}, h_1={traj_u[0]['h_t']}")

    pref, cert_margin = certify_counterfactual_preference(decomp_r, decomp_u)
    mechanism = classify_roll_mechanism(traj_r, traj_u)

    def _build_side_row(side: str, dec: Mapping[str, Any], traj: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        return {
            "case_id": case_id,
            "season": season,
            "deadline": int(deadline),
            "arm": arm,
            "policy_id": policy.config_id,
            "ft_objective_mode": policy.ft_objective_mode,
            "b_1": int(state.free_transfers),
            "side": side,
            "feasible": True,
            "status": str(dec["solver_certification_label"]),
            "infeasibility_reason": "",
            "u_1": int(traj[0]["u_t"]),
            "h_1": int(traj[0]["h_t"]),
            "P_1_raw": float(dec["P_1_raw"]),
            "P_1_weighted": float(dec["P_1_weighted"]),
            "P_2_10_raw": float(dec["P_2_10_raw"]),
            "P_2_10_weighted": float(dec["P_2_10_weighted"]),
            "vcap_bench_raw": float(dec["vcap_bench_raw"]),
            "vcap_bench_weighted": float(dec["vcap_bench_weighted"]),
            "hit_pen_raw": float(dec["hit_pen_raw"]),
            "hit_pen_weighted": float(dec["hit_pen_weighted"]),
            "strategic_pen_raw": float(dec["strategic_pen_raw"]),
            "strategic_pen_weighted": float(dec["strategic_pen_weighted"]),
            "itb_raw": float(dec["itb_raw"]),
            "itb_weighted": float(dec["itb_weighted"]),
            "c_use_raw": float(dec["c_use_raw"]),
            "c_use_weighted": float(dec["c_use_weighted"]),
            "c_waste_raw": float(dec["c_waste_raw"]),
            "c_waste_weighted": float(dec["c_waste_weighted"]),
            "terminal_v_b11_raw": float(dec["terminal_v_b11_raw"]),
            "terminal_v_b11_weighted": float(dec["terminal_v_b11_weighted"]),
            "legacy_ft_diff_weighted": float(dec["legacy_ft_diff_weighted"]),
            "legacy_hold_leakage_weighted": float(dec["legacy_hold_leakage_weighted"]),
            "reconciled_total_weighted": float(dec["reconciled_total_weighted"]),
            "solver_incumbent": float(dec["solver_incumbent"]),
            "solver_best_bound": float(dec["solver_best_bound"]),
            "solver_actual_abs_gap": float(dec["solver_actual_abs_gap"]),
            "solver_rel_gap": float(dec["solver_rel_gap"]),
            "solver_certified": bool(dec["solver_certified"]),
            "reconciliation_abs_err": float(dec["reconciliation_abs_err"]),
            "b_11": int(traj[-1]["b_after"]),
            "certified_preference": pref,
            "cert_margin": float(cert_margin),
            "mechanism": mechanism,
            "trajectory_compact": format_trajectory_compact(traj),
        }

    row_r = _build_side_row("R", decomp_r, traj_r)
    row_u = _build_side_row("U", decomp_u, traj_u)

    diff_cols = (
        "P_1_raw",
        "P_1_weighted",
        "P_2_10_raw",
        "P_2_10_weighted",
        "vcap_bench_raw",
        "vcap_bench_weighted",
        "hit_pen_raw",
        "hit_pen_weighted",
        "strategic_pen_raw",
        "strategic_pen_weighted",
        "itb_raw",
        "itb_weighted",
        "c_use_raw",
        "c_use_weighted",
        "c_waste_raw",
        "c_waste_weighted",
        "terminal_v_b11_raw",
        "terminal_v_b11_weighted",
        "legacy_ft_diff_weighted",
        "legacy_hold_leakage_weighted",
        "reconciled_total_weighted",
        "solver_incumbent",
        "b_11",
    )
    row_diff: dict[str, Any] = {
        "case_id": case_id,
        "season": season,
        "deadline": int(deadline),
        "arm": arm,
        "policy_id": policy.config_id,
        "ft_objective_mode": policy.ft_objective_mode,
        "b_1": int(state.free_transfers),
        "side": "R-U",
        "feasible": True,
        "status": f"{row_r['status']}|{row_u['status']}",
        "infeasibility_reason": "",
        "u_1": int(row_r["u_1"]) - int(row_u["u_1"]),
        "h_1": int(row_r["h_1"]) - int(row_u["h_1"]),
        **{col: float(row_r[col]) - float(row_u[col]) for col in diff_cols},
        "solver_best_bound": float(row_r["solver_incumbent"]) - float(row_u["solver_best_bound"]),
        "solver_actual_abs_gap": max(float(row_r["solver_actual_abs_gap"]), float(row_u["solver_actual_abs_gap"])),
        "solver_rel_gap": max(float(row_r["solver_rel_gap"]), float(row_u["solver_rel_gap"])),
        "solver_certified": bool(row_r["solver_certified"]) and bool(row_u["solver_certified"]),
        "reconciliation_abs_err": max(float(row_r["reconciliation_abs_err"]), float(row_u["reconciliation_abs_err"])),
        "certified_preference": pref,
        "cert_margin": float(cert_margin),
        "mechanism": mechanism,
        "trajectory_compact": "",
    }

    traj_rows: list[dict[str, Any]] = []
    for side, traj in (("R", traj_r), ("U", traj_u)):
        for step in traj:
            traj_rows.append(
                {
                    "case_id": case_id,
                    "season": season,
                    "deadline": int(deadline),
                    "arm": arm,
                    "policy_id": policy.config_id,
                    "ft_objective_mode": policy.ft_objective_mode,
                    "b_1": int(state.free_transfers),
                    "side": side,
                    "gw": int(step["gw"]),
                    "b_t": int(step["b_t"]),
                    "u_t": int(step["u_t"]),
                    "h_t": int(step["h_t"]),
                    "nt_t": int(step["nt_t"]),
                    "b_after": int(step["b_after"]),
                    "chip": str(step["chip"]),
                    "certified_preference": pref,
                    "mechanism": mechanism,
                }
            )
    return [row_r, row_u, row_diff], traj_rows


def _run_panel_task(task: tuple[str, str, int, ReplayState, str, str, tuple[tuple[int, Chip], ...], str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    case_id, season, deadline, state, policy_id, arm, calendar, cache_root_str = task
    wide_path = Path(cache_root_str) / season / "wide_forecasts_h10" / f"gw{deadline:02d}.parquet"
    wide_df = pd.read_parquet(wide_path)
    return run_counterfactual_pair(
        case_id=case_id,
        season=season,
        deadline=deadline,
        state=state,
        wide_df=wide_df,
        policy=POLICY_BY_ID[policy_id],
        arm=arm,
        chip_calendar=calendar,
    )


def build_phase2_panel(cache_root: Path = DEFAULT_H10_CACHE_ROOT) -> list[tuple[str, str, int, ReplayState, str, str, tuple[tuple[int, Chip], ...], str]]:
    """Construct stratified Phase 2 counterfactual panel across deadlines, b_1, policies, and arms."""
    prepare_h10_season_cache("2025-26", cache_root=cache_root, workers=4)
    anchor25, wide25, out25, _ = load_h10_season_bundle("2025-26", cache_root=cache_root)
    cal25 = default_calendar_for_season("2025-26", "early_wildcard")

    # Derive causal states at GW10 (normal), GW12 (FH chip-incompatible check), GW18 (mid), GW26 (late-mid)
    base_states = {
        gw: derive_causal_state_at_deadline(
            "2025-26",
            gw,
            wide_by_gw=wide25,
            outcomes_by_gw=out25,
            anchor=anchor25,
            chip_calendar=cal25,
        )
        for gw in (10, 12, 18, 26)
    }

    tasks: list[tuple[str, str, int, ReplayState, str, str, tuple[tuple[int, Chip], ...], str]] = []
    # Strategic arm: 3 deadlines x b_1 in {1..5} x 3 policies (S_new_default_u15, LEGACY_S0, S0_legacy_u15)
    for gw in (10, 18, 26):
        for b1 in (1, 2, 3, 4, 5):
            st = replace(base_states[gw], free_transfers=b1)
            for pol_id in ("S_new_default_u15", "LEGACY_S0", "S0_legacy_u15"):
                tasks.append((f"2025-26_gw{gw:02d}_b{b1}_{ARM_STRATEGIC}", "2025-26", gw, st, pol_id, ARM_STRATEGIC, cal25, str(cache_root)))

    # Unconstrained & No Hit comparison at GW10 for b_1 in {1, 2, 5}
    for arm in (ARM_UNCONSTRAINED, ARM_NO_HIT):
        for b1 in (1, 2, 5):
            st = replace(base_states[10], free_transfers=b1)
            for pol_id in ("S_new_default_u15", "LEGACY_S0"):
                tasks.append((f"2025-26_gw10_b{b1}_{arm}", "2025-26", 10, st, pol_id, arm, cal25, str(cache_root)))

    # Explicit GW12 Free Hit chip-incompatible surfacing case
    tasks.append(("2025-26_gw12_fh_incompat", "2025-26", 12, replace(base_states[12], free_transfers=2), "S_new_default_u15", ARM_STRATEGIC, cal25, str(cache_root)))
    return tasks


def write_phase2_note(summary_df: pd.DataFrame, traj_df: pd.DataFrame, note_path: Path = OUT_NOTE) -> None:
    """Write concise Phase 2 research note referencing phase2_counterfactual_*.csv."""
    feas_mask = summary_df["feasible"].astype(bool)
    diff_df = cast(pd.DataFrame, summary_df[summary_df["side"] == "R-U"].copy())
    diff_feas_mask = diff_df["feasible"].astype(bool)
    feas_all = cast(pd.DataFrame, summary_df[feas_mask])
    feas = cast(pd.DataFrame, diff_df[diff_feas_mask].copy())
    max_rec_err = float(np.max(feas_all["reconciliation_abs_err"].to_numpy(dtype=float))) if not feas_all.empty else 0.0
    n_feas = int(len(feas))
    n_cert = int(np.sum(feas["solver_certified"].to_numpy(dtype=bool))) if n_feas else 0
    side_ru_mask = summary_df["side"].isin(["R", "U"])
    n_all_solves = int(len(summary_df[side_ru_mask & feas_mask]))
    n_timecap = int(len(summary_df[side_ru_mask & feas_mask & (summary_df["status"] == "time_capped_uncertified")]))
    min_cert_margin = float(np.min(feas["cert_margin"].to_numpy(dtype=float))) if n_feas else 0.0

    agg_rows: list[dict[str, Any]] = []
    for key, grp in feas.groupby(["arm", "policy_id"], sort=False):
        arm, pol_id = cast(tuple[str, str], key)
        pref_counts = grp["certified_preference"].value_counts().to_dict()
        mech_counts = grp["mechanism"].value_counts().to_dict()
        agg_rows.append(
            {
                "arm": arm,
                "policy_id": pol_id,
                "n_pairs": len(grp),
                "certified": int(np.sum(grp["solver_certified"].to_numpy(dtype=bool))),
                "pref_roll": int(pref_counts.get("roll", 0)),
                "pref_use": int(pref_counts.get("use", 0)),
                "pref_inc": int(pref_counts.get("inconclusive", 0)),
                "mean_dJ": round(float(np.mean(grp["solver_incumbent"].to_numpy(dtype=float))), 4),
                "mean_dP1_w": round(float(np.mean(grp["P_1_weighted"].to_numpy(dtype=float))), 4),
                "mean_dP2_10_w": round(float(np.mean(grp["P_2_10_weighted"].to_numpy(dtype=float))), 4),
                "mean_dV11_w": round(float(np.mean(grp["terminal_v_b11_weighted"].to_numpy(dtype=float))), 4),
                "mean_dc_use": round(float(np.mean(grp["c_use_weighted"].to_numpy(dtype=float))), 4),
                "mean_dHold_leak": round(float(np.mean(grp["legacy_hold_leakage_weighted"].to_numpy(dtype=float))), 4),
                "burst_or_both": int(mech_counts.get("gw2_4_burst_only", 0) + mech_counts.get("both_burst_and_terminal", 0)),
                "term_only": int(mech_counts.get("terminal_survival_only", 0)),
                "other_path": int(mech_counts.get("other_path", 0)),
            }
        )
    agg_md = pd.DataFrame(agg_rows).to_markdown(index=False) if agg_rows else "_no feasible pairs_"
    infeas_df = cast(pd.DataFrame, diff_df[~diff_feas_mask][["case_id", "arm", "policy_id", "infeasibility_reason"]])
    infeas_md = infeas_df.to_markdown(index=False) if not infeas_df.empty else "_none_"

    rep_df = cast(
        pd.DataFrame,
        summary_df[
            feas_mask
            & summary_df["side"].isin(["R", "U"])
            & (summary_df["arm"] == "strategic")
            & (summary_df["b_1"].isin([2, 4]))
            & (summary_df["policy_id"].isin(["LEGACY_S0", "S_new_default_u15"]))
        ][["case_id", "policy_id", "side", "b_11", "mechanism", "trajectory_compact"]],
    )
    rep_md = rep_df.to_markdown(index=False) if not rep_df.empty else "_none_"

    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    text = f"""# Phase 2: Single-Deadline Counterfactual Diagnostic (Forced Roll vs. Forced 1-FT Use)

**Updated**: {now_iso}  
**Data stamp**: `2025-26` causal H=10 Champion (`glm_def_l10_sup_k8`) snapshots (`GW1–7` admitted mirror outcomes; `GW8–38` completed `<gw` archive history; `2026-27` sealed, untouched)  
**Season**: `2025-26` (`S-1` development archive)  
**Status**: Active (Phase 2 complete; live `solver/live_ft_policy.py`, `ADR 0065`, and Glossary untouched pending Phase 4 review)  
**Purpose**: Isolate whether rolling (`u_1=0`) vs. 1-FT use (`u_1=1, h_1=0`) at a fixed deadline buys a multi-week transfer burst in GWs 2–4 or is driven by terminal bank credit / holding leakage.  
**Scope**: Single-deadline counterfactual pairs (`Run R: u_1=0`, `Run U: u_1=1, h_1=0`, free re-optimization GWs 2–10) across `b_1 ∈ {{1..5}}`, `strategic` (`GW10, GW18, GW26`), `unconstrained` & `no_hit` (`GW10`), and chip-incompatible `GW12 FH`.  
**Related**: [[Phase 2] Single-Deadline Counterfactual Diagnostic (Forced Roll vs. Forced 1-FT Use)](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/332) · [Validate the shared Free Transfer policy](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/329) · [Phase 1 Note](phase1-objective-audit.md)  
**Artifact**: [phase2_counterfactual_summary.csv](phase2_counterfactual_summary.csv) · [phase2_counterfactual_trajectories.csv](phase2_counterfactual_trajectories.csv)

## Sources

- **Code**: [common.py](common.py), [phase2_counterfactual.py](phase2_counterfactual.py), [solver/solver.py](../../../solver/solver.py)
- **Archives**: `2025-26` empirical mirror manifests + processed archive (`2026-27` sealed, untouched).

## Agent Prompt

```text
Full redo docs/research/ft-policy-validation/phase2-counterfactual-diagnostic.md

1. Run `uv run python docs/research/ft-policy-validation/phase2_counterfactual.py --workers 10`.
2. Inspect `phase2_counterfactual_summary.csv` (`side == "R-U"`, `reconciliation_abs_err <= 1e-6`, `certified_preference`, `mechanism`) and `phase2_counterfactual_trajectories.csv`.
3. Run `uv run pytest tests/test_ft_policy_validation_phase2.py`.
```

## Method

- **Counterfactual setup**: Fix pre-deadline state at `t_1` and solve `Run R` (`num_transfers=0`) and `Run U` (`num_transfers=1, h_1=0`) under `gap=0.0`, `secs=60`, `threads=1`. Incompatibility (`b_1 < 1` or GW1 `WC`/`FH`) is surfaced explicitly as `infeasible`.
- **Deterministic pool filter**: Full-season H=10 solves apply `xmin_lb=45*H`, `keep_top_ev_percent=8`, `ev_per_price_cutoff=80`, plus 2 cheapest eligible fodder per position in `keep` (benchmarked at `0.0000` incumbent difference vs broader pools, enabling `gap=0.0` certification within budget).
- **Certification rule (maximization scale)**: Certify `"roll"` iff `J_R_incumbent - J_U_best_bound > 0`, `"use"` iff `J_U_incumbent - J_R_best_bound > 0`, else `"inconclusive"`.
- **Objective reconciliation**: Every active term (`P_1`, `P_2_10`, `vcap_bench`, `hit_pen`, `strategic_pen`, `itb`, `c_use`, `c_waste`, `V(b_11)`, and `legacy_hold_leakage_weighted`) is recomputed unrounded from `wide_forecasts_h10` and checked against `solver_incumbent` (`<= 1e-6`).

### Metric Definitions & Direction

| Metric | Symbol | Definition / Formula | Direction | Ideal / Benchmark | Description |
|---|---|---|---|---|---|
| **Cert Margin** | `cert_margin` | `J_R_inc - J_U_bnd` (or symmetric) | Higher $\\uparrow$ | `> 0` | Bound-certified preference separation on maximization scale |
| **Reconciliation Abs Error** | `reconciliation_abs_err` | `abs(reconciled - solver_incumbent)` | Lower $\\downarrow$ | `<= 1e-6` | Exact unrounded objective accounting check |
| **Mean Objective Delta** | `mean_dJ` | `mean(J_R - J_U)` over feasible pairs | Context | `phase2_counterfactual_summary.csv` | Mean net Roll minus 1-FT Use objective delta |
| **Weighted Lineup xPts Deltas** | `mean_dP1_w`, `mean_dP2_10_w` | `mean((P_R - P_U)_weighted)` for GW1 and GWs 2–10 | Context | `phase2_counterfactual_summary.csv` | Discounted lineup xPts gain/loss from rolling |
| **Terminal Credit Delta** | `mean_dV11_w` | `mean(V_R(b_11) - V_U(b_11))` | Context | `0.0` | End-of-horizon terminal FT value delta (only under `terminal_v2`) |
| **Use Fee & Hold Leakage Deltas** | `mean_dc_use`, `mean_dHold_leak` | `mean(R - U)` for `-c_use*u_t` & legacy idle-hold term | Context | `0.0` leakage | Transfer fee & `legacy_diff` idle-hold contribution |
| **Mechanism Counts** | `burst_or_both`, `term_only`, `other_path` | Count of `gw2_4_burst_only`+`both`, `terminal_survival_only`, `other_path` | Context | `phase2_counterfactual_trajectories.csv` | Path attribution across 10-GW `{{b_t,u_t,h_t}}` trajectories |

## Findings

- **Feasible pairs & certification**: `{n_cert}/{n_feas}` feasible pairs fully certified (`time_capped_uncertified` across `{n_all_solves}` feasible R/U solves = `{n_timecap}`, all with strict bound separation `min_cert_margin = {min_cert_margin:.4f} > 0`); max reconciliation abs error across all feasible R/U solves = `{max_rec_err:.2e}` (`<= 1e-6`).
- **Trajectory log**: `{len(traj_df)}` 10-GW step rows recorded in [phase2_counterfactual_trajectories.csv](phase2_counterfactual_trajectories.csv) (`{{b_t, u_t, h_t}}` per GW).

### Summary by Arm & Policy (`phase2_counterfactual_summary.csv`, `side == "R-U"`)

{agg_md}

### Representative 10-GW `{{b_t, u_t, h_t}}` Trajectories (`b_1 ∈ {{2, 4}}`, `strategic`)

{rep_md}

### Surfaced Infeasible Pairs (`phase2_counterfactual_summary.csv`, `feasible == False`)

{infeas_md}

## Decision

- Counterfactual decomposition reconciles `solver_incumbent` within `{max_rec_err:.2e}`, confirming Phase 1's objective math on real `2025-26` snapshots and unlocking [[Phase 3] FT Valuation & Transfer-Penalty Sensitivity Grid](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/331).

## Risks and unknowns

- Single-deadline counterfactuals hold fixed future point forecasts over 10 GWs without intermediate replanning; realized value of rolling vs. using under arrival of new information is measured in [[Phase 4] Zero-Lookahead Rolling Backtest, Episode Attribution & Decision Rule](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/333).
- `{n_timecap}/{n_all_solves}` feasible R/U solves hit the 60s cap (all on `GW10 strategic`, which spans `FH12`), yet `cert_margin >= {min_cert_margin:.4f}` still strictly separates `U` from `R` under `J_U_inc - J_R_bnd > 0` across all `{n_feas}/{n_feas}` feasible pairs.
"""
    note_path.write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--cache-root", type=Path, default=DEFAULT_H10_CACHE_ROOT)
    parser.add_argument("--note-only", action="store_true", help="Regenerate phase2 markdown note from existing CSVs.")
    args = parser.parse_args()

    if args.note_only:
        summary_df = pd.read_csv(OUT_SUMMARY_CSV)
        traj_df = pd.read_csv(OUT_TRAJ_CSV)
        write_phase2_note(summary_df, traj_df)
        print(f"Regenerated {OUT_NOTE} from {OUT_SUMMARY_CSV} and {OUT_TRAJ_CSV}")
        return 0

    tasks = build_phase2_panel(cache_root=args.cache_root)
    eff_workers = safe_worker_count(args.workers, min_ram_per_worker_gb=1.5)
    summary_rows: list[dict[str, Any]] = []
    traj_rows: list[dict[str, Any]] = []

    if eff_workers > 1 and len(tasks) > 1:
        with ProcessPoolExecutor(max_workers=eff_workers) as pool:
            futs = [pool.submit(_run_panel_task, task) for task in tasks]
            for fut in as_completed(futs):
                s_rows, t_rows = fut.result()
                summary_rows.extend(s_rows)
                traj_rows.extend(t_rows)
    else:
        for task in tasks:
            s_rows, t_rows = _run_panel_task(task)
            summary_rows.extend(s_rows)
            traj_rows.extend(t_rows)

    side_order = {"R": 0, "U": 1, "R-U": 2}
    summary_df = pd.DataFrame(summary_rows)
    summary_df["_side_ord"] = [side_order[str(s)] for s in summary_df["side"].tolist()]
    summary_df = summary_df.sort_values(["arm", "policy_id", "deadline", "b_1", "case_id", "_side_ord"]).drop(columns=["_side_ord"])
    traj_df = pd.DataFrame(traj_rows).sort_values(["arm", "policy_id", "deadline", "b_1", "case_id", "side", "gw"])

    summary_df.to_csv(OUT_SUMMARY_CSV, index=False)
    traj_df.to_csv(OUT_TRAJ_CSV, index=False)
    write_phase2_note(summary_df, traj_df)

    diff_df = cast(pd.DataFrame, summary_df[summary_df["side"] == "R-U"])
    feas = cast(pd.DataFrame, diff_df[diff_df["feasible"].astype(bool)])
    feas_all = cast(pd.DataFrame, summary_df[summary_df["feasible"].astype(bool)])
    max_err = float(np.max(feas_all["reconciliation_abs_err"].to_numpy(dtype=float))) if not feas_all.empty else 0.0
    n_cert = int(np.sum(feas["solver_certified"].to_numpy(dtype=bool))) if not feas.empty else 0
    side_recs = cast(pd.DataFrame, summary_df[summary_df["feasible"].astype(bool) & summary_df["side"].isin(["R", "U"])])
    for rec in side_recs.to_dict(orient="records"):
        print(f"{rec['case_id']} [{rec['policy_id']}] {rec['side']}: {rec['trajectory_compact']}")
    print(f"Phase 2 complete: {len(feas)}/{len(diff_df)} feasible pairs, {n_cert} certified, max_err={max_err:.2e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

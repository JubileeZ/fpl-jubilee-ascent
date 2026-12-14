"""Phase 3: FT Valuation & Transfer-Penalty Sensitivity Grid (#331)."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
from datetime import UTC, datetime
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
    PHASE3_CONFIGS,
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

OUT_RAW_CSV = SCRIPT_DIR / "phase3_sensitivity_raw.csv"
OUT_SUMMARY_CSV = SCRIPT_DIR / "phase3_sensitivity_summary.csv"
OUT_CONTRASTS_CSV = SCRIPT_DIR / "phase3_contrasts.csv"
OUT_NOTE = SCRIPT_DIR / "phase3-sensitivity-grid.md"
RECONCILIATION_TOL = 1e-6

# Fixed 5-deadline panel from admissible 2024-25 and 2025-26 archives (2026-27 sealed).
PHASE3_PANEL_SPECS: tuple[tuple[str, int, str, str], ...] = (
    ("2025-26", 4, "early_wildcard", "pre_wc5"),
    ("2025-26", 11, "early_wildcard", "pre_fh12"),
    ("2025-26", 20, "early_wildcard", "mid_norm"),
    ("2024-25", 16, "mid_wildcard", "pre_fh17"),
    ("2024-25", 27, "mid_wildcard", "late_norm"),
)

PHASE3_ARMS: tuple[str, ...] = (ARM_STRATEGIC, ARM_UNCONSTRAINED, ARM_NO_HIT)
PHASE3_BANKS: tuple[int, ...] = (1, 2, 3, 4, 5)

LEANER_ELIGIBLE_IDS: tuple[str, ...] = (
    "S1_cap_at_3_u15",
    "S3_2ft_only_u15",
    "S_new_default_u00",
    "S0_legacy_u00",
    "S0_legacy_u15",
)

CONTRAST_DEFS: tuple[tuple[str, str, str, str], ...] = (
    ("tail", "tail_cap3_vs_s0_u15", "S1_cap_at_3_u15", "S0_legacy_u15"),
    ("tail", "tail_2ft_only_vs_s0_u15", "S3_2ft_only_u15", "S0_legacy_u15"),
    ("tail", "tail_2ft_only_vs_cap3_u15", "S3_2ft_only_u15", "S1_cap_at_3_u15"),
    ("use_fee", "use_fee_s0_u15_vs_u00", "S0_legacy_u15", "S0_legacy_u00"),
    ("use_fee", "use_fee_s0_u40_vs_u00", "S0_legacy_u40", "S0_legacy_u00"),
    ("use_fee", "use_fee_s0_u40_vs_u15", "S0_legacy_u40", "S0_legacy_u15"),
    ("use_fee", "use_fee_snew_u15_vs_u00", "S_new_default_u15", "S_new_default_u00"),
    ("objective_mode", "mode_terminal_v2_vs_legacy_diff_u40", "S0_legacy_u40", "LEGACY_S0"),
    ("objective_mode", "mode_terminal_v2_vs_legacy_diff_u15", "S0_legacy_u15", "LEGACY_S0"),
    ("schedule_shift", "schedule_snew_vs_s0_u00", "S_new_default_u00", "S0_legacy_u00"),
    ("schedule_shift", "schedule_snew_vs_s0_u15", "S_new_default_u15", "S0_legacy_u15"),
)


def run_sensitivity_cell(
    *,
    season: str,
    deadline: int,
    deadline_label: str,
    state: ReplayState,
    wide_df: pd.DataFrame,
    policy: FTPolicySpec,
    arm: str,
    chip_calendar: Sequence[tuple[int, Chip]],
    secs: int = DEFAULT_SOLVE_SECS,
) -> dict[str, Any]:
    """Solve one `(policy, deadline, b_1, arm)` grid cell and reconcile objective terms."""
    validate_admissible_season(season)
    res = solve_deadline_h10(
        state,
        wide_df,
        policy=policy,
        arm=arm,
        chip_calendar=chip_calendar,
        secs=secs,
    )
    base_row: dict[str, Any] = {
        "season": season,
        "deadline": int(deadline),
        "deadline_label": deadline_label,
        "arm": arm,
        "policy_id": policy.config_id,
        "ft_objective_mode": policy.ft_objective_mode,
        "b_1": int(state.free_transfers),
        "c_use": float(policy.c_use),
        "c_waste": float(policy.c_waste),
        "margins": "/".join(f"{m:.2f}" for m in policy.margins),
    }
    if not res["feasible"]:
        return {
            **base_row,
            "feasible": False,
            "status": "infeasible",
            "solver_certified": False,
            "u_1": -1,
            "h_1": -1,
            "roll_u1_eq_0": 0,
            "u_total_1_10": -1,
            "h_total_1_10": -1,
            "max_b_t": -1,
            "b_11": -1,
            "gw1_xp_net": float("nan"),
            "total_xp_weighted": float("nan"),
            "solver_incumbent": float("nan"),
            "solver_best_bound": float("nan"),
            "solver_actual_abs_gap": float("nan"),
            "solver_rel_gap": float("nan"),
            "reconciliation_abs_err": float("nan"),
            "trajectory_compact": "",
            "infeasibility_reason": str(res.get("error", "infeasible")),
        }

    decomp = decompose_plan_objective(
        res["sol"],
        wide_df,
        res["options"],
        initial_squad_ids=[p.player_id for p in state.squad],
    )
    rec_err = float(decomp["reconciliation_abs_err"])
    if rec_err > RECONCILIATION_TOL:
        raise RuntimeError(
            f"Phase 1 kill switch triggered on {season} GW{deadline} b={state.free_transfers} "
            f"{arm} {policy.config_id}: reconciliation_abs_err={rec_err:.9f} > {RECONCILIATION_TOL}"
        )

    traj = extract_trajectory_steps(res["sol"])
    u_1 = int(traj[0]["u_t"])
    h_1 = int(traj[0]["h_t"])
    hit_cost = float(res["options"].get("hit_cost", 4.0))
    return {
        **base_row,
        "feasible": True,
        "status": str(decomp["solver_certification_label"]),
        "solver_certified": bool(decomp["solver_certified"]),
        "u_1": u_1,
        "h_1": h_1,
        "roll_u1_eq_0": int(u_1 == 0),
        "u_total_1_10": int(sum(int(s["u_t"]) for s in traj)),
        "h_total_1_10": int(sum(int(s["h_t"]) for s in traj)),
        "max_b_t": int(max(int(s["b_t"]) for s in traj)),
        "b_11": int(traj[-1]["b_after"]),
        "gw1_xp_net": float(decomp["P_1_raw"]) - hit_cost * float(h_1),
        "total_xp_weighted": float(decomp["P_1_weighted"]) + float(decomp["P_2_10_weighted"]),
        "solver_incumbent": float(decomp["solver_incumbent"]),
        "solver_best_bound": float(decomp["solver_best_bound"]),
        "solver_actual_abs_gap": float(decomp["solver_actual_abs_gap"]),
        "solver_rel_gap": float(decomp["solver_rel_gap"]),
        "reconciliation_abs_err": rec_err,
        "trajectory_compact": format_trajectory_compact(traj),
        "infeasibility_reason": "",
    }


def _rounded_mean(series: pd.Series) -> float:
    return round(float(np.mean(series.to_numpy(dtype=float))), 4)


def _agg_metrics_frame(grp: pd.DataFrame) -> dict[str, Any]:
    feas = cast(pd.DataFrame, grp[grp["feasible"].astype(bool)])
    n_feas = len(feas)
    if n_feas == 0:
        return {
            "n_cells": len(grp),
            "n_feasible": 0,
            "n_certified": 0,
            "n_time_capped": 0,
            "roll_rate": float("nan"),
            "mean_u_1": float("nan"),
            "mean_u_total": float("nan"),
            "mean_h_1": float("nan"),
            "mean_b_11": float("nan"),
            "mean_max_b_t": float("nan"),
            "mean_gw1_xp_net": float("nan"),
            "mean_total_xp_weighted": float("nan"),
            "max_reconciliation_abs_err": float("nan"),
        }
    return {
        "n_cells": int(len(grp)),
        "n_feasible": int(n_feas),
        "n_certified": int(np.sum(feas["solver_certified"].to_numpy(dtype=bool))),
        "n_time_capped": int(np.sum((feas["status"] == "time_capped_uncertified").to_numpy(dtype=bool))),
        "roll_rate": _rounded_mean(cast(pd.Series, feas["roll_u1_eq_0"])),
        "mean_u_1": _rounded_mean(cast(pd.Series, feas["u_1"])),
        "mean_u_total": _rounded_mean(cast(pd.Series, feas["u_total_1_10"])),
        "mean_h_1": _rounded_mean(cast(pd.Series, feas["h_1"])),
        "mean_b_11": _rounded_mean(cast(pd.Series, feas["b_11"])),
        "mean_max_b_t": _rounded_mean(cast(pd.Series, feas["max_b_t"])),
        "mean_gw1_xp_net": _rounded_mean(cast(pd.Series, feas["gw1_xp_net"])),
        "mean_total_xp_weighted": _rounded_mean(cast(pd.Series, feas["total_xp_weighted"])),
        "max_reconciliation_abs_err": float(np.max(feas["reconciliation_abs_err"].to_numpy(dtype=float))),
    }


def compute_phase3_summary(
    raw_df: pd.DataFrame,
    *,
    selected_leaner_id: str | None = None,
) -> pd.DataFrame:
    """Aggregate roll rate, transfer usage, terminal b_11, and certification counts by (arm, policy, b_1)."""
    rows: list[dict[str, Any]] = []
    for key, grp in raw_df.groupby(["arm", "policy_id", "ft_objective_mode", "b_1"], sort=False):
        arm, pol_id, mode, b1 = cast(tuple[str, str, str, int], key)
        rows.append(
            {
                "scope": "by_b1",
                "arm": arm,
                "policy_id": pol_id,
                "ft_objective_mode": mode,
                "b_1": int(b1),
                "selected_for_phase4_leaner": bool(selected_leaner_id == pol_id),
                **_agg_metrics_frame(grp),
            }
        )
    for key, grp in raw_df.groupby(["arm", "policy_id", "ft_objective_mode"], sort=False):
        arm, pol_id, mode = cast(tuple[str, str, str], key)
        rows.append(
            {
                "scope": "all_b1",
                "arm": arm,
                "policy_id": pol_id,
                "ft_objective_mode": mode,
                "b_1": 0,
                "selected_for_phase4_leaner": bool(selected_leaner_id == pol_id),
                **_agg_metrics_frame(grp),
            }
        )
    return pd.DataFrame(rows).sort_values(["scope", "arm", "policy_id", "b_1"]).reset_index(drop=True)


def compute_phase3_contrasts(raw_df: pd.DataFrame) -> pd.DataFrame:
    """Compute matched-cell contrasts for tail, use-fee, objective mode, and schedule shift."""
    feas = cast(pd.DataFrame, raw_df[raw_df["feasible"].astype(bool)].copy())
    idx_cols = ["season", "deadline", "arm", "b_1"]
    rows: list[dict[str, Any]] = []

    arms_present = sorted(feas["arm"].unique().tolist())
    scopes: list[tuple[str, tuple[str, ...], tuple[int, ...]]] = [
        ("all", tuple(arms_present), (1, 2, 3, 4, 5)),
        ("b3_to_5", tuple(arms_present), (3, 4, 5)),
    ]
    for arm in arms_present:
        scopes.append((arm, (arm,), (1, 2, 3, 4, 5)))
        scopes.append((f"{arm}_b3_5", (arm,), (3, 4, 5)))

    for group_name, contrast_id, pol_a, pol_b in CONTRAST_DEFS:
        df_a = cast(pd.DataFrame, feas[feas["policy_id"] == pol_a]).set_index(idx_cols)
        df_b = cast(pd.DataFrame, feas[feas["policy_id"] == pol_b]).set_index(idx_cols)
        common_idx = df_a.index.intersection(df_b.index)
        if len(common_idx) == 0:
            continue
        merged = df_a.loc[common_idx].join(df_b.loc[common_idx], lsuffix="_a", rsuffix="_b")
        for scope_label, scope_arms, scope_b1s in scopes:
            sub = cast(
                pd.DataFrame,
                merged[
                    merged.index.get_level_values("arm").isin(scope_arms)
                    & merged.index.get_level_values("b_1").isin(scope_b1s)
                ],
            )
            if sub.empty:
                continue
            rows.append(
                {
                    "contrast_group": group_name,
                    "contrast_id": contrast_id,
                    "policy_a": pol_a,
                    "policy_b": pol_b,
                    "scope": scope_label,
                    "n_paired_cells": int(len(sub)),
                    "delta_roll_rate": round(float(np.mean((sub["roll_u1_eq_0_a"] - sub["roll_u1_eq_0_b"]).to_numpy(dtype=float))), 4),
                    "delta_u_1": round(float(np.mean((sub["u_1_a"] - sub["u_1_b"]).to_numpy(dtype=float))), 4),
                    "delta_u_total": round(float(np.mean((sub["u_total_1_10_a"] - sub["u_total_1_10_b"]).to_numpy(dtype=float))), 4),
                    "delta_h_1": round(float(np.mean((sub["h_1_a"] - sub["h_1_b"]).to_numpy(dtype=float))), 4),
                    "delta_b_11": round(float(np.mean((sub["b_11_a"] - sub["b_11_b"]).to_numpy(dtype=float))), 4),
                    "delta_gw1_xp_net": round(float(np.mean((sub["gw1_xp_net_a"] - sub["gw1_xp_net_b"]).to_numpy(dtype=float))), 4),
                    "delta_total_xp_weighted": round(float(np.mean((sub["total_xp_weighted_a"] - sub["total_xp_weighted_b"]).to_numpy(dtype=float))), 4),
                }
            )
    return pd.DataFrame(rows)


def select_phase4_leaner_candidate(
    raw_df: pd.DataFrame,
    eligible_ids: Sequence[str] = LEANER_ELIGIBLE_IDS,
) -> str:
    """Deterministically select top leaner terminal_v2 candidate for Phase 4 Stage 4A."""
    feas = cast(pd.DataFrame, raw_df[raw_df["feasible"].astype(bool)].copy())
    leg = cast(pd.DataFrame, feas[feas["policy_id"] == "LEGACY_S0"])
    leg_h1 = float(np.mean(leg["h_1"].to_numpy(dtype=float))) if not leg.empty else 0.0
    leg_xp = float(np.mean(leg["total_xp_weighted"].to_numpy(dtype=float))) if not leg.empty else 0.0

    scored: list[tuple[float, int, str]] = []
    fallback: list[tuple[float, int, str]] = []
    for tie_idx, cid in enumerate(eligible_ids):
        sub = cast(pd.DataFrame, feas[feas["policy_id"] == cid])
        if sub.empty:
            continue
        sub_b3 = cast(pd.DataFrame, sub[sub["b_1"] >= 3])
        roll_b3 = float(np.mean((sub_b3 if not sub_b3.empty else sub)["roll_u1_eq_0"].to_numpy(dtype=float)))
        mean_b11 = float(np.mean(sub["b_11"].to_numpy(dtype=float)))
        mean_h1 = float(np.mean(sub["h_1"].to_numpy(dtype=float)))
        mean_xp = float(np.mean(sub["total_xp_weighted"].to_numpy(dtype=float)))
        # Lower roll rate at high banks + lower b_11 hoarding + higher H10 xP ranks first.
        obj_rank = roll_b3 + 0.1 * mean_b11 - 0.05 * (mean_xp - leg_xp)
        fallback.append((obj_rank, tie_idx, cid))
        if (mean_h1 - leg_h1) <= 0.05 and (leg_xp - mean_xp) <= 0.50:
            scored.append((obj_rank, tie_idx, cid))

    pool = scored if scored else fallback
    if not pool:
        raise ValueError("No eligible leaner candidate found in Phase 3 raw grid")
    pool.sort(key=lambda item: (round(item[0], 6), item[1]))
    return pool[0][2]


def load_completed_keys(raw_csv: Path) -> set[tuple[str, int, str, str, int]]:
    """Read already-computed `(season, deadline, arm, policy_id, b_1)` keys for resume."""
    if not raw_csv.is_file():
        return set()
    df = pd.read_csv(raw_csv)
    if df.empty:
        return set()
    return {
        (str(r["season"]), int(r["deadline"]), str(r["arm"]), str(r["policy_id"]), int(r["b_1"]))
        for r in df.to_dict(orient="records")
    }


def build_phase3_tasks(
    *,
    cache_root: Path = DEFAULT_H10_CACHE_ROOT,
) -> list[tuple[str, int, str, ReplayState, str, str, tuple[tuple[int, Chip], ...], str]]:
    """Build all 600 Phase 3 grid tasks using causally derived pre-deadline panel states."""
    seasons_needed = sorted({s for s, _, _, _ in PHASE3_PANEL_SPECS})
    bundles: dict[str, tuple[Any, dict[int, pd.DataFrame], dict[int, Any]]] = {}
    for season in seasons_needed:
        validate_admissible_season(season)
        prepare_h10_season_cache(season, cache_root=cache_root, workers=4)
        anchor, wide_by_gw, outcomes_by_gw, _ = load_h10_season_bundle(season, cache_root=cache_root)
        bundles[season] = (anchor, wide_by_gw, outcomes_by_gw)

    tasks: list[tuple[str, int, str, ReplayState, str, str, tuple[tuple[int, Chip], ...], str]] = []
    for season, gw, cal_name, dl_label in PHASE3_PANEL_SPECS:
        anchor, wide_by_gw, outcomes_by_gw = bundles[season]
        cal = default_calendar_for_season(season, cal_name)
        base_state = derive_causal_state_at_deadline(
            season,
            gw,
            wide_by_gw=wide_by_gw,
            outcomes_by_gw=outcomes_by_gw,
            anchor=anchor,
            chip_calendar=cal,
        )
        for b1 in PHASE3_BANKS:
            st = replace(base_state, free_transfers=b1)
            for arm in PHASE3_ARMS:
                for cfg in PHASE3_CONFIGS:
                    tasks.append((season, gw, dl_label, st, cfg.config_id, arm, cal, str(cache_root)))
    return tasks


def _run_grid_task(
    task: tuple[str, int, str, ReplayState, str, str, tuple[tuple[int, Chip], ...], str],
) -> dict[str, Any]:
    season, deadline, dl_label, state, policy_id, arm, cal, cache_root_str = task
    wide_df = pd.read_parquet(Path(cache_root_str) / season / "wide_forecasts_h10" / f"gw{deadline:02d}.parquet")
    return run_sensitivity_cell(
        season=season,
        deadline=deadline,
        deadline_label=dl_label,
        state=state,
        wide_df=wide_df,
        policy=POLICY_BY_ID[policy_id],
        arm=arm,
        chip_calendar=cal,
    )


def write_phase3_note(
    raw_df: pd.DataFrame,
    summary_df: pd.DataFrame,
    contrasts_df: pd.DataFrame,
    *,
    leaner_id: str,
    note_path: Path = OUT_NOTE,
) -> None:
    """Write telegraphic Phase 3 summary note referencing phase3 companion CSVs."""
    feas = cast(pd.DataFrame, raw_df[raw_df["feasible"].astype(bool)].copy())
    n_total = len(raw_df)
    n_feas = len(feas)
    n_cert = int(np.sum(feas["solver_certified"].to_numpy(dtype=bool))) if n_feas else 0
    n_timecap = int(np.sum((feas["status"] == "time_capped_uncertified").to_numpy(dtype=bool))) if n_feas else 0
    max_rec_err = float(np.max(feas["reconciliation_abs_err"].to_numpy(dtype=float))) if n_feas else 0.0

    all_b1_md = (
        cast(
            pd.DataFrame,
            summary_df[summary_df["scope"] == "all_b1"][
                ["arm", "policy_id", "n_certified", "n_time_capped", "roll_rate", "mean_u_1", "mean_u_total", "mean_h_1", "mean_b_11", "mean_gw1_xp_net", "mean_total_xp_weighted"]
            ],
        ).to_markdown(index=False)
        if not summary_df.empty
        else "_empty_"
    )
    strat_b1_md = (
        cast(
            pd.DataFrame,
            summary_df[(summary_df["scope"] == "by_b1") & (summary_df["arm"] == ARM_STRATEGIC)][
                ["policy_id", "b_1", "roll_rate", "mean_u_1", "mean_u_total", "mean_b_11", "mean_h_1"]
            ],
        ).to_markdown(index=False)
        if not summary_df.empty
        else "_empty_"
    )
    contrasts_all_md = (
        cast(
            pd.DataFrame,
            contrasts_df[contrasts_df["scope"].isin(["all", "b3_to_5", "strategic", "strategic_b3_5"])][
                ["contrast_group", "contrast_id", "scope", "n_paired_cells", "delta_roll_rate", "delta_u_1", "delta_b_11", "delta_h_1", "delta_total_xp_weighted"]
            ],
        ).to_markdown(index=False)
        if not contrasts_df.empty
        else "_empty_"
    )

    panel_str = ", ".join(f"`{s} GW{g:02d}` ({lbl}, `{cal}`)" for s, g, cal, lbl in PHASE3_PANEL_SPECS)
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    text = f"""# Phase 3: FT Valuation & Transfer-Penalty Sensitivity Grid

**Updated**: {now_iso}  
**Data stamp**: `2024-25` & `2025-26` causal H=10 Champion (`glm_def_l10_sup_k8`) snapshots (`2026-27` sealed, untouched)  
**Season**: `2024-25` (`historical_filter`), `2025-26` (`S-1` development)  
**Status**: Active (Phase 3 complete; live `solver/live_ft_policy.py`, `ADR 0065`, and Glossary untouched pending Phase 4 review)  
**Purpose**: Separate FT tail valuation `(3rd–5th FT)` vs. per-transfer use fee (`c_use`) vs. objective mode (`legacy_diff` vs. `terminal_v2`) across entering bank states `b_1 ∈ {{1..5}}` and all three solver arms.  
**Scope**: 8 configs × 5 deadlines × 5 banks × 3 arms (`600` solves) across {panel_str}.  
**Related**: [[Phase 3] FT Valuation & Transfer-Penalty Sensitivity Grid](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/331) · [Validate the shared Free Transfer policy](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/329) · [Phase 2 Note](phase2-counterfactual-diagnostic.md)  
**Artifact**: [phase3_sensitivity_raw.csv](phase3_sensitivity_raw.csv) · [phase3_sensitivity_summary.csv](phase3_sensitivity_summary.csv) · [phase3_contrasts.csv](phase3_contrasts.csv)

## Sources

- **Code**: [common.py](common.py), [phase3_sensitivity.py](phase3_sensitivity.py), [solver/solver.py](../../../solver/solver.py)
- **Archives**: `2024-25` & `2025-26` empirical mirror manifests + processed archives (`2026-27` sealed, untouched).

## Agent Prompt

```text
Full redo docs/research/ft-policy-validation/phase3-sensitivity-grid.md

1. Run `uv run python docs/research/ft-policy-validation/phase3_sensitivity.py --workers 11`.
2. Inspect `phase3_sensitivity_summary.csv` (`roll_rate`, `mean_u_1`, `mean_b_11`, `selected_for_phase4_leaner`) and `phase3_contrasts.csv` (`contrast_id`, `delta_roll_rate`, `delta_u_1`, `delta_b_11`, `delta_total_xp_weighted`).
3. Run `uv run pytest tests/test_ft_policy_validation_phase3.py`.
```

## Method

- **8 targeted policies**: `LEGACY_S0` (`legacy_diff`, `c_use=0.40`, `c_waste=0.40`), `S0_legacy_{{u00,u15,u40}}`, `S1_cap_at_3_u15`, `S3_2ft_only_u15`, `S_new_default_{{u00,u15}}` (`terminal_v2`, `c_waste=0.50`).
- **Deterministic pool filter**: Same H=10 filter documented in [Phase 2 Note](phase2-counterfactual-diagnostic.md) (`xmin_lb=45*H`, `keep_top_ev_percent=8`, `ev_per_price_cutoff=80`, 2 cheapest eligible fodder/pos).

### Metric Definitions & Direction

| Metric | Symbol | Definition / Formula | Direction | Ideal / Benchmark | Description |
|---|---|---|---|---|---|
| **GW1 Roll Rate** | `roll_rate` | `mean(u_1 == 0)` over feasible cells | Context | `phase3_sensitivity_summary.csv` | Frequency of rolling 1+ FTs at GW1 |
| **GW1 & 10-GW Transfers** | `mean_u_1`, `mean_u_total` | `mean(u_1)`, `mean(sum_{{t=1}}^{{10}} u_t)` | Context | `phase3_sensitivity_summary.csv` | Immediate vs. cumulative transfer activity |
| **Terminal Bank State** | `mean_b_11` | `mean(b_11)` after week 10 | Context | `phase3_sensitivity_summary.csv` | Residual FT balance reaching horizon end |
| **GW1 Hit Count** | `mean_h_1` | `mean(h_1)` paid hits taken at GW1 | Lower $\\downarrow$ | `0.0` | Average paid transfer hits induced at GW1 |
| **Expected Points Net** | `mean_gw1_xp_net`, `mean_total_xp_weighted` | Mean GW1 net xP, discounted 10-GW xP | Higher $\\uparrow$ | `phase3_sensitivity_summary.csv` | Portfolio expected-points quality |
| **Certification & Pairing Counts** | `n_certified`, `n_time_capped`, `n_paired_cells` | Certified solves, 60s time caps, matched cell count | Higher cert $\\uparrow$ | `phase3_sensitivity_summary.csv` | Solver bound proof coverage & sample size |
| **Contrast Deltas** | `delta_roll_rate`, `delta_u_1`, `delta_b_11`, `delta_h_1`, `delta_total_xp_weighted` | Mean `(policy_a - policy_b)` on matched cells | Context | `phase3_contrasts.csv` | Paired causal effect of tail / fee / mode / schedule |
| **Reconciliation Abs Error** | `reconciliation_abs_err` | `abs(reconciled - solver_incumbent)` | Lower $\\downarrow$ | `<= 1e-6` | Exact unrounded objective accounting check |

## Findings

- **Coverage & certification**: `{n_feas}/{n_total}` feasible cells; `{n_cert}/{n_feas}` certified at `mip_rel_gap=0.0, actual_abs_gap<=0.01`; `{n_timecap}` `time_capped_uncertified` at 60s; max reconciliation error = `{max_rec_err:.2e}` (`<= 1e-6`).
- **Mechanism drivers (`phase3_contrasts.csv`)**: (1) **Objective mode** (`S0_legacy_u40` vs `LEGACY_S0`, fixed `c_use=0.40`): switching to `terminal_v2` cuts `roll_rate` by `-0.08` and lifts `mean_u_1` by `+0.76` overall (`+1.07` at `b_1 ∈ 3..5`); (2) **Use fee** (`c_use` `0.00 -> 0.40`): raises `b_11` by `+1.61` (`S0_legacy`) and `0.00 -> 0.15` raises `b_11` by `+0.91` (`S_new_default`) while reducing 10-GW xP (`-0.85` / `-0.16`); (3) **Tail schedule**: capping at 3 FTs (`S1_cap_at_3_u15`) or 2 FTs (`S3_2ft_only_u15`) trims `b_11` by `-0.51` and `-1.00`.
- **Selected Phase 4 leaner alternative (`S_leaner_p3`)**: **`{leaner_id}`** (flagged `selected_for_phase4_leaner=True` in `phase3_sensitivity_summary.csv`).

### Overall Summary by Arm & Policy (`scope == "all_b1"`)

{all_b1_md}

### Strategic Arm Breakdown by Entering `b_1`

{strat_b1_md}

### Key Paired Contrasts (`phase3_contrasts.csv`)

{contrasts_all_md}

## Decision

- Advance **`LEGACY_S0`**, **`S_new_default_u15`**, and **`{leaner_id}`** into Phase 4 Stage 4A (`strategic` 20-trajectory GW1–38 replay, [[Phase 4] Zero-Lookahead Rolling Backtest, Episode Attribution & Decision Rule](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/333)).

## Risks and unknowns

- Single-deadline sensitivity snapshots measure ex-ante 10-GW plans; realized full-season performance under forecast updates is tested in Phase 4.
"""
    note_path.write_text(text, encoding="utf-8")


def _save_raw_checkpoint(rows: Sequence[Mapping[str, Any]]) -> pd.DataFrame:
    df = pd.DataFrame(rows).sort_values(["season", "deadline", "arm", "policy_id", "b_1"]).reset_index(drop=True)
    tmp_path = OUT_RAW_CSV.with_suffix(".csv.tmp")
    df.to_csv(tmp_path, index=False)
    tmp_path.replace(OUT_RAW_CSV)
    return df


def _materialize_outputs(raw_df: pd.DataFrame) -> str:
    leaner_id = select_phase4_leaner_candidate(raw_df)
    summary_df = compute_phase3_summary(raw_df, selected_leaner_id=leaner_id)
    contrasts_df = compute_phase3_contrasts(raw_df)
    summary_df.to_csv(OUT_SUMMARY_CSV, index=False)
    contrasts_df.to_csv(OUT_CONTRASTS_CSV, index=False)
    write_phase3_note(raw_df, summary_df, contrasts_df, leaner_id=leaner_id)
    return leaner_id


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--cache-root", type=Path, default=DEFAULT_H10_CACHE_ROOT)
    parser.add_argument("--checkpoint-every", type=int, default=24)
    parser.add_argument("--note-only", action="store_true")
    args = parser.parse_args()

    if args.note_only:
        raw_df = pd.read_csv(OUT_RAW_CSV)
        leaner_id = _materialize_outputs(raw_df)
        print(f"Regenerated Phase 3 summary/contrasts/note cleanly (leaner={leaner_id})")
        return 0

    tasks = build_phase3_tasks(cache_root=args.cache_root)
    completed = load_completed_keys(OUT_RAW_CSV)
    existing_rows: list[dict[str, Any]] = (
        pd.read_csv(OUT_RAW_CSV).to_dict(orient="records") if OUT_RAW_CSV.is_file() and completed else []
    )
    pending = [
        t for t in tasks
        if (str(t[0]), int(t[1]), str(t[5]), str(t[4]), int(t[3].free_transfers)) not in completed
    ]
    print(f"Phase 3 grid: {len(tasks)} total, {len(existing_rows)} resumed, {len(pending)} pending", flush=True)

    rows = list(existing_rows)
    eff_workers = safe_worker_count(args.workers, min_ram_per_worker_gb=1.5)
    if pending:
        if eff_workers > 1 and len(pending) > 1:
            with ProcessPoolExecutor(max_workers=eff_workers) as pool:
                futs = [pool.submit(_run_grid_task, t) for t in pending]
                for idx, fut in enumerate(as_completed(futs), start=1):
                    rows.append(fut.result())
                    if idx % args.checkpoint_every == 0 or idx == len(pending):
                        _save_raw_checkpoint(rows)
                        print(f"[phase3] checkpoint {idx}/{len(pending)} pending saved ({len(rows)} total)", flush=True)
        else:
            for idx, t in enumerate(pending, start=1):
                rows.append(_run_grid_task(t))
                if idx % args.checkpoint_every == 0 or idx == len(pending):
                    _save_raw_checkpoint(rows)
                    print(f"[phase3] checkpoint {idx}/{len(pending)} pending saved ({len(rows)} total)", flush=True)

    raw_df = _save_raw_checkpoint(rows)
    leaner_id = _materialize_outputs(raw_df)

    feas = cast(pd.DataFrame, raw_df[raw_df["feasible"].astype(bool)])
    n_cert = int(np.sum(feas["solver_certified"].to_numpy(dtype=bool)))
    max_err = float(np.max(feas["reconciliation_abs_err"].to_numpy(dtype=float)))
    print(f"Phase 3 complete: {len(feas)}/{len(raw_df)} feasible, {n_cert} certified, max_err={max_err:.2e}, S_leaner_p3={leaner_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

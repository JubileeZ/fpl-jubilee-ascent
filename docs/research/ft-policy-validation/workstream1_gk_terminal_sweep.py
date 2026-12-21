"""Workstream 1.2: H=10 rolling sweep over terminal_ft_discount_mode x gk_transfer_friction.

Strictly scoped to ADMISSIBLE_SEASONS (2024-25, 2025-26). Sealed 2026-27 is barred.
Reuses causal H=10 staging and solver adapter from common.py and phase4_backtest.py.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import time
from typing import Any, Mapping, Sequence, cast

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]
for _p in (str(REPO_ROOT), str(SCRIPT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backtesting.replay_state import (  # noqa: E402
    Decision,
    OutcomeBatch,
    ReplayState,
    state_hash,
    transition,
)
from backtesting.rolling_replay import (  # noqa: E402
    refresh_replay_market,
    solve_lineup_milp,
    validate_decision_legality,
)
from backtesting.season_rules import Chip  # noqa: E402
from common import (  # type: ignore[import-not-found]  # noqa: E402
    DEFAULT_H10_CACHE_ROOT,
    DEFAULT_SOLVE_SECS,
    FTPolicySpec,
    deserialize_replay_state,
    extract_decision_from_solution,
    load_h10_season_bundle,
    prepare_h10_season_cache,
    safe_worker_count,
    serialize_replay_state,
    solve_deadline_h10,
    validate_admissible_season,
)
from phase4_backtest import (  # type: ignore[import-not-found]  # noqa: E402
    PHASE4_SEED_DIR,
    generate_causal_gw1_seeds,
)
from solver.ft_policy import TERMINAL_FT_DISCOUNT_MODES  # noqa: E402
from solver.scenarios import ARM_STRATEGIC  # noqa: E402

OUT_WEEKLY_CSV = SCRIPT_DIR / "workstream1_sweep_weekly.csv"
OUT_SUMMARY_CSV = SCRIPT_DIR / "workstream1_sweep_summary.csv"
DEFAULT_CKPT_DIR = REPO_ROOT / ".tmp/agent/ft-policy-validation/workstream1_ckpt"

BASE_POLICY = FTPolicySpec(
    config_id="neutral_terminal_v2",
    ft_objective_mode="terminal_v2",
    margins=(1.60, 0.70, 0.20, 0.00),
    c_use=0.0,
    c_waste=0.0,
    w_hold=0.0,
    ft_value=0.0,
    description="ADR 0065 neutral terminal_v2 defaults (c_use=0.0, c_waste=0.0)",
)

GK_FRICTION_GRID: tuple[float, ...] = (0.0, 1.5)


@dataclass(frozen=True)
class SweepConfig:
    config_id: str
    terminal_ft_discount_mode: str
    gk_transfer_friction: float


def build_sweep_grid(
    discount_modes: Sequence[str] = TERMINAL_FT_DISCOUNT_MODES,
    gk_frictions: Sequence[float] = GK_FRICTION_GRID,
) -> list[SweepConfig]:
    """Return ordered 3x2 (or filtered) sweep grid."""
    configs: list[SweepConfig] = []
    for mode in discount_modes:
        norm_mode = str(mode).strip().lower()
        if norm_mode not in TERMINAL_FT_DISCOUNT_MODES:
            raise ValueError(
                f"Invalid terminal_ft_discount_mode {mode!r}; expected one of {TERMINAL_FT_DISCOUNT_MODES}"
            )
        for gk in gk_frictions:
            gk_f = max(0.0, float(gk))
            gk_tag = str(gk_f).replace(".", "p")
            configs.append(
                SweepConfig(
                    config_id=f"{norm_mode}_gk{gk_tag}",
                    terminal_ft_discount_mode=norm_mode,
                    gk_transfer_friction=gk_f,
                )
            )
    return configs


def _step_deadline(
    state: ReplayState,
    gw: int,
    wide_df: pd.DataFrame,
    outcome_batch: OutcomeBatch,
    *,
    cfg: SweepConfig,
    chip_calendar: Sequence[tuple[int, Chip]],
    secs: int = DEFAULT_SOLVE_SECS,
) -> tuple[ReplayState, dict[str, Any]]:
    """Solve one causal deadline and log realized net points, GK transfers, hits, and cert stats."""
    t0 = time.perf_counter()
    refreshed = refresh_replay_market(state, wide_df)
    cal_map = dict(chip_calendar)

    if gw == 1:
        if cal_map.get(1) in ("wildcard", "free_hit"):
            raise ValueError("GW1 cannot use wildcard or free_hit in causal K=3 calendar")
        gw_xp = {
            p.player_id: float(wide_df.loc[wide_df["player_id"] == p.player_id, "1_Pts"].iloc[0])
            for p in refreshed.squad
        }
        lineup = solve_lineup_milp(refreshed.squad, gw_xp, allow_club_overage=False)
        decision = Decision(
            transfers=(),
            lineup=lineup,
            expected_state_hash=state_hash(refreshed),
            issued_deadline=1,
            chip=cal_map.get(1),
        )
        validate_decision_legality(refreshed, decision)
        cert_flag = True
        cert_label = "certified"
        abs_gap = 0.0
        rel_gap = 0.0
        term_weight = 0.0
        term_raw_val = 0.0
    else:
        extra_options = {
            "terminal_ft_discount_mode": cfg.terminal_ft_discount_mode,
            "gk_transfer_friction": cfg.gk_transfer_friction,
            "gk_waive_if_injured": True,
        }
        res = solve_deadline_h10(
            refreshed,
            wide_df,
            policy=BASE_POLICY,
            arm=ARM_STRATEGIC,
            chip_calendar=chip_calendar,
            secs=secs,
            extra_options=extra_options,
        )
        if not res["feasible"]:
            raise RuntimeError(
                f"Infeasible solve at {refreshed.rules_version} GW{gw} cfg={cfg.config_id}: {res.get('error')}"
            )
        sol = res["sol"]
        decision = extract_decision_from_solution(refreshed, sol, wide_df)
        cert_flag = bool(sol["solver_certified"])
        cert_label = str(sol["solver_certification_label"])
        abs_gap = float(sol["solver_actual_abs_gap"])
        rel_gap = float(sol["solver_rel_gap"])
        audit = sol.get("ft_objective_audit") or {}
        term_weight = float(audit.get("terminal_ft_weight", 0.0))
        term_raw_val = float(audit.get("terminal_ft_raw_value", 0.0))

    wall_s = time.perf_counter() - t0
    owned_pos = {p.player_id: p.position for p in refreshed.squad}
    n_gk_transfers = sum(1 for sold_id, _ in decision.transfers if owned_pos.get(sold_id) == "GK")
    is_wc_or_fh = decision.chip in ("wildcard", "free_hit")
    n_gk_nonchip = 0 if is_wc_or_fh else n_gk_transfers
    u_t = 0 if is_wc_or_fh else len(decision.transfers)

    t_res = transition(refreshed, decision, outcome_batch)
    hit_pts = float(t_res.hit)
    h_t = int(round(hit_pts / 4.0))

    step = {
        "gw": int(gw),
        "b_t": int(refreshed.free_transfers),
        "u_t": int(u_t),
        "gk_transfers": int(n_gk_transfers),
        "gk_transfers_nonchip": int(n_gk_nonchip),
        "h_t": h_t,
        "chip": decision.chip or "",
        "hit_pts": hit_pts,
        "realized_gross": float(t_res.gross + t_res.captain_increment),
        "realized_net": float(t_res.net),
        "b_after": int(t_res.state.free_transfers),
        "terminal_ft_weight": term_weight,
        "terminal_ft_raw_value": term_raw_val,
        "certified": cert_flag,
        "status": cert_label,
        "abs_gap": abs_gap,
        "rel_gap": rel_gap,
        "wall_s": round(wall_s, 3),
    }
    return t_res.state, step


def _run_trajectory_worker(
    task: tuple[str, int, str, str, float, dict[str, Any], list[list[Any]], str, str, int, int],
) -> dict[str, Any]:
    (
        season,
        seed,
        config_id,
        discount_mode,
        gk_friction,
        state_dict,
        cal_list,
        cache_root_str,
        ckpt_dir_str,
        max_gw,
        secs,
    ) = task
    validate_admissible_season(season)
    cfg = SweepConfig(
        config_id=config_id,
        terminal_ft_discount_mode=discount_mode,
        gk_transfer_friction=gk_friction,
    )
    ckpt_dir = Path(ckpt_dir_str)
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    ckpt_path = ckpt_dir / f"{season}_s{seed:02d}_{cfg.config_id}_gw{max_gw}.json"
    if ckpt_path.is_file():
        return cast(dict[str, Any], json.loads(ckpt_path.read_text(encoding="utf-8")))

    _, wide_by_gw, outcomes_by_gw, _ = load_h10_season_bundle(season, Path(cache_root_str))
    init_state = deserialize_replay_state(state_dict)
    chip_calendar = tuple((int(g), cast(Chip, str(c))) for g, c in cal_list)

    state = init_state
    steps: list[dict[str, Any]] = []
    for gw in range(1, int(max_gw) + 1):
        state, step = _step_deadline(
            state,
            gw,
            wide_by_gw[gw],
            outcomes_by_gw[gw],
            cfg=cfg,
            chip_calendar=chip_calendar,
            secs=secs,
        )
        steps.append(step)

    payload = {
        "season": season,
        "seed": int(seed),
        "config_id": cfg.config_id,
        "terminal_ft_discount_mode": cfg.terminal_ft_discount_mode,
        "gk_transfer_friction": cfg.gk_transfer_friction,
        "max_gw": int(max_gw),
        "steps": steps,
    }
    ckpt_path.write_text(json.dumps(payload), encoding="utf-8")
    return payload


def summarize_payloads(payloads: Sequence[Mapping[str, Any]]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Flatten trajectory payloads into weekly and config-level summary DataFrames."""
    weekly_rows: list[dict[str, Any]] = []
    for p in payloads:
        for s in p["steps"]:
            weekly_rows.append(
                {
                    "season": p["season"],
                    "seed": int(p["seed"]),
                    "config_id": p["config_id"],
                    "terminal_ft_discount_mode": p["terminal_ft_discount_mode"],
                    "gk_transfer_friction": float(p["gk_transfer_friction"]),
                    **s,
                }
            )
    weekly_df = pd.DataFrame(weekly_rows).sort_values(
        ["config_id", "season", "seed", "gw"]
    ).reset_index(drop=True)

    summary_rows: list[dict[str, Any]] = []
    for (cfg_id, mode, gk_f), grp in weekly_df.groupby(
        ["config_id", "terminal_ft_discount_mode", "gk_transfer_friction"],
        sort=True,
    ):
        traj_totals = grp.groupby(["season", "seed"], sort=True)["realized_net"].sum()
        solved_gws = grp[grp["gw"] >= 2]
        summary_rows.append(
            {
                "config_id": cfg_id,
                "terminal_ft_discount_mode": mode,
                "gk_transfer_friction": float(gk_f),
                "n_trajectories": int(len(traj_totals)),
                "n_gws_total": int(len(grp)),
                "mean_traj_net_pts": round(float(traj_totals.mean()), 3),
                "sum_net_pts": round(float(grp["realized_net"].sum()), 2),
                "total_gk_transfers": int(grp["gk_transfers"].sum()),
                "total_gk_transfers_nonchip": int(grp["gk_transfers_nonchip"].sum()),
                "total_transfers_nonchip": int(grp["u_t"].sum()),
                "total_paid_hits": int(grp["h_t"].sum()),
                "min_gw_score": round(float(grp["realized_net"].min()), 2),
                "p10_gw_score": round(float(np.percentile(grp["realized_net"], 10)), 2),
                "cert_rate": round(float(solved_gws["certified"].mean()) if len(solved_gws) else 1.0, 4),
                "mean_wall_s_per_solved_gw": round(
                    float(solved_gws["wall_s"].mean()) if len(solved_gws) else 0.0,
                    3,
                ),
            }
        )
    summary_df = pd.DataFrame(summary_rows).sort_values(
        ["mean_traj_net_pts", "total_gk_transfers_nonchip"],
        ascending=[False, True],
    ).reset_index(drop=True)
    return weekly_df, summary_df


def _parse_csv_ints(raw: str) -> list[int]:
    return [int(x.strip()) for x in raw.split(",") if x.strip()]


def _parse_csv_strs(raw: str) -> list[str]:
    return [x.strip() for x in raw.split(",") if x.strip()]


def _parse_csv_floats(raw: str) -> list[float]:
    return [float(x.strip()) for x in raw.split(",") if x.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", default="2025-26,2024-25")
    parser.add_argument("--seeds", default="0,1,2")
    parser.add_argument("--discount-modes", default="horizon,cap_5,undiscounted")
    parser.add_argument("--gk-frictions", default="0.0,1.5")
    parser.add_argument("--max-gw", type=int, default=38)
    parser.add_argument("--secs", type=int, default=DEFAULT_SOLVE_SECS)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--cache-root", type=Path, default=DEFAULT_H10_CACHE_ROOT)
    parser.add_argument("--ckpt-dir", type=Path, default=DEFAULT_CKPT_DIR)
    parser.add_argument("--seed-dir", type=Path, default=PHASE4_SEED_DIR)
    parser.add_argument("--out-weekly", type=Path, default=OUT_WEEKLY_CSV)
    parser.add_argument("--out-summary", type=Path, default=OUT_SUMMARY_CSV)
    args = parser.parse_args()

    seasons = _parse_csv_strs(args.seasons)
    for season in seasons:
        validate_admissible_season(season)
    seeds = _parse_csv_ints(args.seeds)
    n_seeds_needed = max(seeds) + 1
    max_gw = max(1, min(38, int(args.max_gw)))
    configs = build_sweep_grid(
        _parse_csv_strs(args.discount_modes),
        _parse_csv_floats(args.gk_frictions),
    )

    tasks: list[tuple[str, int, str, str, float, dict[str, Any], list[list[Any]], str, str, int, int]] = []
    for season in seasons:
        print(f"[ws1] ensuring H=10 causal cache for {season}...", flush=True)
        prepare_h10_season_cache(season, args.cache_root)
        _, wide_by_gw, _, _ = load_h10_season_bundle(season, args.cache_root)
        all_seeds = generate_causal_gw1_seeds(
            season,
            wide_by_gw[1],
            n_seeds=n_seeds_needed,
            cache_dir=args.seed_dir,
        )
        for seed_idx in seeds:
            init_st, cal = all_seeds[seed_idx]
            st_dict = serialize_replay_state(init_st)
            cal_list = [[int(g), str(c)] for g, c in cal]
            for cfg in configs:
                tasks.append(
                    (
                        season,
                        seed_idx,
                        cfg.config_id,
                        cfg.terminal_ft_discount_mode,
                        cfg.gk_transfer_friction,
                        st_dict,
                        cal_list,
                        str(args.cache_root),
                        str(args.ckpt_dir),
                        max_gw,
                        int(args.secs),
                    )
                )

    eff_workers = safe_worker_count(args.workers)
    print(f"[ws1] running {len(tasks)} tasks (max_gw={max_gw}, workers={eff_workers})", flush=True)
    payloads: list[dict[str, Any]] = []
    if eff_workers > 1 and len(tasks) > 1:
        with ProcessPoolExecutor(max_workers=eff_workers) as pool:
            futs = [pool.submit(_run_trajectory_worker, t) for t in tasks]
            for idx, fut in enumerate(as_completed(futs), start=1):
                payloads.append(fut.result())
                print(f"[ws1] done {idx}/{len(tasks)}", flush=True)
    else:
        for idx, t in enumerate(tasks, start=1):
            payloads.append(_run_trajectory_worker(t))
            print(f"[ws1] done {idx}/{len(tasks)}", flush=True)

    weekly_df, summary_df = summarize_payloads(payloads)
    args.out_weekly.parent.mkdir(parents=True, exist_ok=True)
    args.out_summary.parent.mkdir(parents=True, exist_ok=True)
    weekly_df.to_csv(args.out_weekly, index=False)
    summary_df.to_csv(args.out_summary, index=False)
    print("\n=== WORKSTREAM 1 SWEEP SUMMARY ===")
    print(summary_df.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

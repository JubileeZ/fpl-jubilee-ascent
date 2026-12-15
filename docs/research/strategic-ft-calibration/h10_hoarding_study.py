"""Strategic FT H=10 Hoarding Study (GW15-24 Live Pre-Deadline Bench + H=6 Certified Check)."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import time
from typing import Any, cast

import highspy
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
REPO = SCRIPT_DIR.parents[2]
for _p in (str(REPO), str(SCRIPT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backtesting.native_transfer_solver import (  # noqa: E402
    _HEURISTIC_SEED_GAP,
    _LP_KERNEL_GAP,
    _LP_TIME_CAP,
    _LP_TIME_FRACTION,
    _SEED_AFTER_LP_CAP,
    _SEED_AFTER_LP_FRACTION,
    _SEED_AFTER_LP_MIN,
    _SEED_MIN_BUDGET_SECONDS,
    _SEED_MIN_CANDIDATES,
    _SEED_TIME_CAP,
    _SEED_TIME_FRACTION,
    _build_native_milp,
    _exact_undominated_ids,
    _forecast_universe,
    _inject_mip_start,
    _lp_kernel_candidate_ids,
    _seed_candidate_ids,
    _set_highs_heuristics,
    extract_native_solution,
)
from backtesting.replay_state import Decision, Player, ReplayState, transition, validate_squad  # noqa: E402
from backtesting.rolling_replay import (  # noqa: E402
    DEFAULT_CERTIFIED_TIME_LIMIT_SECONDS,
    DEFAULT_HORIZON,
    SolverCertificate,
    UncertifiedSolveError,
    clipped_replay_horizon,
    get_strategic_replay_options,
    refresh_replay_market,
    replay_solver_binary_sha256,
    validate_decision_legality,
)
from backtesting.season_rules import Chip, SeasonRules, get_rules, next_free_transfers, validate_chip_calendar  # noqa: E402
from commands.solve import build_my_data_from_parquet  # noqa: E402
from prototype_230 import _build_player_gw_lookup  # noqa: E402
from runner import (  # noqa: E402
    DEFAULT_CACHE_ROOT,
    DIMINISHING_RATIOS,
    OUTPUT_DIR,
    RAW_HIT_COST,
    compute_realized_4gw_transfer_gain,
    compute_wasted_ft,
    load_cached_season_bundle,
    prepare_season_cache,
    validate_calibration_season,
)
from solver.parallelism import recommended_backtest_workers  # noqa: E402
from solver.scenarios import annotate_plan_with_egs, apply_scenario_arm  # noqa: E402
from solver.solver import prep_data, solve_multi_period_fpl  # noqa: E402
from solver.transfer_plan import serialize_transfer_plan  # noqa: E402
from solver.utils import load_settings  # noqa: E402

LIVE_TARGET_GW = 15
LIVE_HORIZON = 10
DECAY_BASE = 0.85

BOARDS: tuple[tuple[str, str, tuple[int, ...]], ...] = (
    ("internal_no_chip", "planner/gw15-comparison/internal-solver", ()),
    ("internal_fh15", "planner/gw15-comparison/internal-solver", (15,)),
    ("external_no_chip", "planner/gw15-comparison/external-solver", ()),
    ("external_fh15", "planner/gw15-comparison/external-solver", (15,)),
)


@dataclass(frozen=True)
class HoardingStudySpec:
    """Candidate FT mechanism configuration for the H=10 hoarding calibration study."""

    config_id: str
    family: str
    v2: float
    spare_ft_hold_weight: float
    ft_use_penalty: float
    horizon_normalize_hold: bool = False
    spare_ft_hold_cap_state: int | None = None
    ft_overflow_penalty: float = 0.0
    decay_base: float = DECAY_BASE


def build_study_configs() -> list[HoardingStudySpec]:
    """Build the 9 candidate configs (b2_current + M1 + M2 + M3 families)."""
    return [
        HoardingStudySpec(
            config_id="b2_current",
            family="B2",
            v2=2.4,
            spare_ft_hold_weight=0.15,
            ft_use_penalty=0.6,
            horizon_normalize_hold=False,
            spare_ft_hold_cap_state=None,
            ft_overflow_penalty=0.0,
        ),
        HoardingStudySpec(
            config_id="m1a_hnorm_b2",
            family="M1",
            v2=2.4,
            spare_ft_hold_weight=0.15,
            ft_use_penalty=0.6,
            horizon_normalize_hold=True,
            spare_ft_hold_cap_state=None,
            ft_overflow_penalty=0.6,
        ),
        HoardingStudySpec(
            config_id="m1b_hnorm_lt4",
            family="M1",
            v2=2.0,
            spare_ft_hold_weight=0.15,
            ft_use_penalty=0.4,
            horizon_normalize_hold=True,
            spare_ft_hold_cap_state=None,
            ft_overflow_penalty=0.4,
        ),
        HoardingStudySpec(
            config_id="m2a_cap2_v24_u4",
            family="M2",
            v2=2.4,
            spare_ft_hold_weight=0.15,
            ft_use_penalty=0.4,
            horizon_normalize_hold=True,
            spare_ft_hold_cap_state=2,
            ft_overflow_penalty=0.4,
        ),
        HoardingStudySpec(
            config_id="m2b_cap2_v20_u4",
            family="M2",
            v2=2.0,
            spare_ft_hold_weight=0.15,
            ft_use_penalty=0.4,
            horizon_normalize_hold=True,
            spare_ft_hold_cap_state=2,
            ft_overflow_penalty=0.4,
        ),
        HoardingStudySpec(
            config_id="m2c_cap2_v18_u4",
            family="M2",
            v2=1.8,
            spare_ft_hold_weight=0.15,
            ft_use_penalty=0.4,
            horizon_normalize_hold=True,
            spare_ft_hold_cap_state=2,
            ft_overflow_penalty=0.4,
        ),
        HoardingStudySpec(
            config_id="m3a_zero_v30_u5",
            family="M3",
            v2=3.0,
            spare_ft_hold_weight=0.0,
            ft_use_penalty=0.5,
            horizon_normalize_hold=False,
            spare_ft_hold_cap_state=None,
            ft_overflow_penalty=0.5,
        ),
        HoardingStudySpec(
            config_id="m3b_zero_v28_u4",
            family="M3",
            v2=2.8,
            spare_ft_hold_weight=0.0,
            ft_use_penalty=0.4,
            horizon_normalize_hold=False,
            spare_ft_hold_cap_state=None,
            ft_overflow_penalty=0.4,
        ),
        HoardingStudySpec(
            config_id="m3c_zero_v24_u4",
            family="M3",
            v2=2.4,
            spare_ft_hold_weight=0.0,
            ft_use_penalty=0.4,
            horizon_normalize_hold=False,
            spare_ft_hold_cap_state=None,
            ft_overflow_penalty=0.4,
        ),
    ]


def _geom_sum(n: int, decay_base: float = DECAY_BASE) -> float:
    if n <= 0:
        return 0.0
    return sum(decay_base**k for k in range(n))


def effective_hold_weight(spec: HoardingStudySpec, horizon: int) -> float:
    """Resolve effective spare_ft_hold_weight at a given planning horizon."""
    w_ref = float(spec.spare_ft_hold_weight)
    if w_ref <= 0.0:
        return 0.0
    if not spec.horizon_normalize_hold:
        return w_ref
    if horizon <= 1:
        return 0.0
    return round(w_ref * (_geom_sum(5, spec.decay_base) / _geom_sum(horizon - 1, spec.decay_base)), 6)


def compute_study_hurdles(spec: HoardingStudySpec, horizon: int) -> dict[str, float]:
    """Compute exact permanent and 1-GW delay hurdles for 2->1 and 3->2 FT at `horizon`."""
    d = float(spec.decay_base)
    v = {1: 0.0}
    for s in (2, 3, 4, 5):
        v[s] = v[s - 1] + float(spec.v2) * float(DIMINISHING_RATIOS[str(s)])
    w_eff = effective_hold_weight(spec, horizon)
    cap = spec.spare_ft_hold_cap_state
    hold_w = {
        s: w_eff * max(0.0, v[min(s, cap) if cap is not None else s] - v[1])
        for s in (1, 2, 3, 4, 5)
    }
    gh = _geom_sum(max(0, horizon - 1), d)
    out: dict[str, float] = {"effective_hold_weight": round(w_eff, 4)}
    for s in (2, 3):
        dv = v[s] - v[s - 1]
        dh = hold_w[s] - hold_w[s - 1]
        perm = dv + dh * gh + float(spec.ft_use_penalty)
        delay1 = (1.0 - d) * dv + dh + (1.0 - d) * float(spec.ft_use_penalty)
        out[f"perm_{s}to{s-1}"] = round(perm, 4)
        out[f"delay1_{s}to{s-1}"] = round(delay1, 4)
    return out


def _map_plan_chip(chip_str: str | None) -> Chip | None:
    if chip_str == "FH":
        return "free_hit"
    if chip_str == "WC":
        return "wildcard"
    if chip_str == "BB":
        return "bench_boost"
    if chip_str == "TC":
        return "triple_captain"
    return None


def _run_live_board_cell(task: tuple[str, str, tuple[int, ...], HoardingStudySpec, int]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Execute one read-only GW15-24 (H=10) solve on one board and one config."""
    board_id, datasource, use_fh, spec, secs = task
    bootstrap_path = REPO / "data/raw/bootstrap_static.json"
    fixtures_path = REPO / "data/raw/fixtures_all.json"
    fpl_bootstrap = json.loads(bootstrap_path.read_text(encoding="utf-8"))
    fpl_fixtures = json.loads(fixtures_path.read_text(encoding="utf-8"))
    id_to_name = {int(el["id"]): str(el["web_name"]) for el in fpl_bootstrap["elements"]}

    csv_path = REPO / "data" / f"{datasource}.csv"
    gws = list(range(LIVE_TARGET_GW, LIVE_TARGET_GW + LIVE_HORIZON))
    lookup = _build_player_gw_lookup(csv_path, gws)

    my_data = build_my_data_from_parquet(REPO / "data/processed")
    free_transfer_bank = int(my_data["transfers"]["limit"] or 1)

    base_options = load_settings()
    base_options.update(
        {
            "horizon": LIVE_HORIZON,
            "decay_base": spec.decay_base,
            "override_next_gw": LIVE_TARGET_GW,
            "datasource": datasource,
            "projections_path": str(csv_path),
            "gap": 0.0,
            "secs": secs,
            "threads": 1,
            "parallel": "off",
            "verbose": False,
            "use_wc": [],
            "use_bb": [],
            "use_fh": list(use_fh),
            "use_tc": [],
            "banned": [],
            "locked": [],
            "fpl_bootstrap": fpl_bootstrap,
            "fpl_fixtures": fpl_fixtures,
        }
    )
    opts = apply_scenario_arm(
        base_options,
        "strategic",
        start_gw=LIVE_TARGET_GW,
        free_transfer_bank=free_transfer_bank,
        horizon=LIVE_HORIZON,
        decay_base=spec.decay_base,
    )
    opts.update(ft_objective_mode="legacy_diff", ft_value=1.5)
    opts["ft_value_list"] = {
        k: round(float(spec.v2) * mult, 4) for k, mult in DIMINISHING_RATIOS.items()
    }
    opts["ft_use_penalty"] = float(spec.ft_use_penalty)
    opts["spare_ft_hold_weight"] = effective_hold_weight(spec, LIVE_HORIZON)
    opts["spare_ft_hold_cap_state"] = spec.spare_ft_hold_cap_state
    opts["ft_overflow_penalty"] = float(spec.ft_overflow_penalty)

    t0 = time.perf_counter()
    solver_data = prep_data(my_data, opts)
    solutions = solve_multi_period_fpl(solver_data, opts)
    if not solutions:
        raise RuntimeError(f"Live solve returned no solution for {board_id}/{spec.config_id}")
    best_sol = solutions[0]
    booked_chips = {"use_wc": [], "use_bb": [], "use_fh": list(use_fh), "use_tc": []}
    plan = serialize_transfer_plan(
        best_sol,
        champion=datasource,
        horizon=LIVE_HORIZON,
        next_gw=LIVE_TARGET_GW,
        decay_base=spec.decay_base,
        booked_chips=booked_chips,
    )
    annotated = annotate_plan_with_egs(plan, lookup)
    solve_secs = round(time.perf_counter() - t0, 2)

    weeks = annotated.get("weeks") or []
    hurdles = compute_study_hurdles(spec, LIVE_HORIZON)
    non_chip_weeks = [w for w in weeks if w.get("chip") not in ("FH", "WC")]
    ft_banks = [int(round(float(w.get("ft") or 0))) for w in non_chip_weeks]
    total_transfers = sum(int(round(float(w.get("transfer_count") or 0))) for w in non_chip_weeks)
    total_hits = sum(int(round(float(w.get("hits") or 0))) for w in weeks)
    gw15_18_transfers = sum(
        int(round(float(w.get("transfer_count") or 0)))
        for w in non_chip_weeks
        if 15 <= int(w["gw"]) <= 18
    )
    wasted = sum(
        compute_wasted_ft(
            "2026-27",
            int(w["gw"]),
            int(round(float(w.get("ft") or 0))),
            int(round(float(w.get("transfer_count") or 0))),
            _map_plan_chip(w.get("chip")),
        )
        for w in weeks
    )
    rel_gap = best_sol.get("solver_rel_gap")
    rel_gap_val = float(rel_gap) if rel_gap is not None else 0.0

    summary = {
        "board_id": board_id,
        "datasource": datasource.split("/")[-1],
        "chip_mode": "fh15" if use_fh else "no_chip",
        "config_id": spec.config_id,
        "family": spec.family,
        "v2": spec.v2,
        "spare_ft_hold_weight_ref6": spec.spare_ft_hold_weight,
        "effective_hold_weight_h10": hurdles["effective_hold_weight"],
        "horizon_normalize_hold": spec.horizon_normalize_hold,
        "spare_ft_hold_cap_state": spec.spare_ft_hold_cap_state if spec.spare_ft_hold_cap_state is not None else "",
        "ft_use_penalty": spec.ft_use_penalty,
        "ft_overflow_penalty": spec.ft_overflow_penalty,
        "perm_2to1_h10": hurdles["perm_2to1"],
        "perm_3to2_h10": hurdles["perm_3to2"],
        "delay1_2to1_h10": hurdles["delay1_2to1"],
        "delay1_3to2_h10": hurdles["delay1_3to2"],
        "horizon_egs": round(float(annotated.get("horizon_egs") or 0.0), 4),
        "total_xp": round(float(best_sol.get("total_xp") or 0.0), 4),
        "solver_objective": round(float(best_sol.get("score") or 0.0), 4),
        "avg_ft_bank": round(sum(ft_banks) / float(len(ft_banks)), 4) if ft_banks else 0.0,
        "min_ft_bank": min(ft_banks) if ft_banks else 0,
        "max_ft_bank": max(ft_banks) if ft_banks else 0,
        "non_chip_transfers_per_gw": round(total_transfers / float(len(non_chip_weeks)), 4) if non_chip_weeks else 0.0,
        "total_transfers": int(total_transfers),
        "gw15_18_transfers": int(gw15_18_transfers),
        "total_hits": int(total_hits),
        "wasted_fts": int(wasted),
        "solver_model_status": str(best_sol.get("solver_model_status") or "Optimal"),
        "relative_gap": round(rel_gap_val, 6),
        "solve_seconds": solve_secs,
    }

    weekly_rows: list[dict[str, Any]] = []
    for w in weeks:
        cap_id = w.get("captain_id")
        w_waste = compute_wasted_ft(
            "2026-27",
            int(w["gw"]),
            int(round(float(w.get("ft") or 0))),
            int(round(float(w.get("transfer_count") or 0))),
            _map_plan_chip(w.get("chip")),
        )
        weekly_rows.append(
            {
                "board_id": board_id,
                "config_id": spec.config_id,
                "gw": int(w["gw"]),
                "chip": w.get("chip") or "",
                "pre_ft": int(round(float(w.get("ft") or 0))),
                "transfers": int(round(float(w.get("transfer_count") or 0))),
                "hits": int(round(float(w.get("hits") or 0))),
                "post_ft": int(round(float(w.get("ft_after") or 0))),
                "wasted_ft": int(w_waste),
                "gw_xp": round(float(w.get("xp") or 0.0), 4),
                "gw_egs": round(float(w.get("expected_gw_score") or 0.0), 4),
                "buys": "; ".join(str(b["name"]) for b in (w.get("buy") or [])),
                "sells": "; ".join(str(s["name"]) for s in (w.get("sell") or [])),
                "captain": id_to_name.get(int(cap_id), str(cap_id)) if cap_id is not None else "",
            }
        )
    return summary, weekly_rows


def annotate_q6_h10_status(df: pd.DataFrame) -> pd.DataFrame:
    """Compute delta_egs_vs_b2 and Q6 H=10 pass status per row and config."""
    out = df.copy()
    b2_egs = (
        out[out["config_id"] == "b2_current"]
        .set_index("board_id")["horizon_egs"]
        .to_dict()
    )
    out["delta_egs_vs_b2"] = out.apply(
        lambda r: round(float(r["horizon_egs"]) - float(b2_egs[r["board_id"]]), 4),
        axis=1,
    )
    pass_by_cfg: dict[str, bool] = {}
    strict_bank_by_cfg: dict[str, bool] = {}
    for cid, grp in out.groupby("config_id"):
        perm_ok = bool((grp["perm_2to1_h10"] < RAW_HIT_COST).all())
        waste_ok = bool((grp["wasted_fts"] == 0).all())
        mean_bank = float(grp["avg_ft_bank"].mean())
        mean_bank_ok = 1.6 <= mean_bank <= 2.2
        all_bank_ok = bool(((grp["avg_ft_bank"] >= 1.6) & (grp["avg_ft_bank"] <= 2.2)).all())
        beat_b2_all = bool((grp["delta_egs_vs_b2"] > 0.0).all())
        pass_by_cfg[str(cid)] = perm_ok and waste_ok and mean_bank_ok and beat_b2_all
        strict_bank_by_cfg[str(cid)] = all_bank_ok
    out["q6_h10_pass"] = out["config_id"].map(lambda c: pass_by_cfg[str(c)])
    out["q6_h10_all_boards_bank_in_band"] = out["config_id"].map(lambda c: strict_bank_by_cfg[str(c)])
    return out


def run_h10_phase(*, secs: int = 180, workers: int | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Run Phase A (9 configs x 4 live GW15-24 H=10 boards)."""
    t0 = time.perf_counter()
    configs = build_study_configs()
    tasks = [
        (board_id, ds, use_fh, spec, secs)
        for board_id, ds, use_fh in BOARDS
        for spec in configs
    ]
    n_workers = min(len(tasks), workers if workers is not None else min(6, recommended_backtest_workers()))
    summary_rows: list[dict[str, Any]] = []
    weekly_rows: list[dict[str, Any]] = []
    print(f"Phase A H=10 sweep: {len(tasks)} solves on {n_workers} workers (secs={secs})...", flush=True)
    with ProcessPoolExecutor(max_workers=n_workers) as pool:
        futs = {pool.submit(_run_live_board_cell, t): (t[0], t[3].config_id) for t in tasks}
        for fut in as_completed(futs):
            summary, weekly = fut.result()
            summary_rows.append(summary)
            weekly_rows.extend(weekly)
            print(
                f"  [{summary['board_id']}] {summary['config_id']}: "
                f"EGS={summary['horizon_egs']:.2f} bank={summary['avg_ft_bank']:.2f} "
                f"tr={summary['total_transfers']} waste={summary['wasted_fts']} "
                f"gap={summary['relative_gap']:.4f} ({summary['solve_seconds']}s)",
                flush=True,
            )

    board_order = {b[0]: idx for idx, b in enumerate(BOARDS)}
    cfg_order = {c.config_id: idx for idx, c in enumerate(configs)}
    summary_df = annotate_q6_h10_status(pd.DataFrame(summary_rows))
    summary_df["_bo"] = summary_df["board_id"].map(board_order)
    summary_df["_co"] = summary_df["config_id"].map(cfg_order)
    summary_df = summary_df.sort_values(["_bo", "_co"]).drop(columns=["_bo", "_co"]).reset_index(drop=True)

    weekly_df = pd.DataFrame(weekly_rows)
    weekly_df["_bo"] = weekly_df["board_id"].map(board_order)
    weekly_df["_co"] = weekly_df["config_id"].map(cfg_order)
    weekly_df = weekly_df.sort_values(["_bo", "_co", "gw"]).drop(columns=["_bo", "_co"]).reset_index(drop=True)

    sweep_path = OUTPUT_DIR / "h10_gw15_24_sweep.csv"
    weekly_path = OUTPUT_DIR / "h10_gw15_24_weekly.csv"
    summary_df.to_csv(sweep_path, index=False)
    weekly_df.to_csv(weekly_path, index=False)
    print(f"Wrote {sweep_path} ({len(summary_df)} rows) and {weekly_path} ({len(weekly_df)} rows) in {time.perf_counter() - t0:.1f}s", flush=True)
    print_h10_aggregate(summary_df)
    return summary_df, weekly_df


def print_h10_aggregate(df: pd.DataFrame) -> None:
    """Print aggregated 4-board summary table."""
    agg = (
        df.groupby(["config_id", "family", "perm_2to1_h10", "delay1_2to1_h10", "q6_h10_pass"], as_index=False)
        .agg(
            mean_egs=("horizon_egs", "mean"),
            mean_delta_egs=("delta_egs_vs_b2", "mean"),
            min_delta_egs=("delta_egs_vs_b2", "min"),
            max_delta_egs=("delta_egs_vs_b2", "max"),
            mean_bank=("avg_ft_bank", "mean"),
            mean_tr_per_gw=("non_chip_transfers_per_gw", "mean"),
            total_wasted_fts=("wasted_fts", "sum"),
        )
        .sort_values(["q6_h10_pass", "mean_delta_egs"], ascending=[False, False])
    )
    print("\n=== Phase A H=10 Aggregate (4 Boards: internal/external x no_chip/fh15) ===")
    print(agg.to_string(index=False, float_format=lambda v: f"{v:.3f}"))


def select_h6_winners(df: pd.DataFrame) -> list[str]:
    """Select b2_current + top 2 H=10 winners per Q6 selection bar."""
    cand = df[df["config_id"] != "b2_current"].copy()
    agg = (
        cand.groupby(["config_id", "family"], as_index=False)
        .agg(
            q6_pass=("q6_h10_pass", "all"),
            all_bank_ok=("q6_h10_all_boards_bank_in_band", "all"),
            perm_ok=("perm_2to1_h10", lambda s: bool((s < RAW_HIT_COST).all())),
            waste_total=("wasted_fts", "sum"),
            mean_delta_egs=("delta_egs_vs_b2", "mean"),
            min_delta_egs=("delta_egs_vs_b2", "min"),
        )
    )
    passers = agg[agg["q6_pass"]].sort_values(
        ["all_bank_ok", "mean_delta_egs", "min_delta_egs"],
        ascending=[False, False, False],
    )
    chosen: list[str] = list(passers["config_id"].head(2))
    if len(chosen) < 2:
        # Closest passers if fewer than 2 strict passers, preferring distinct M2/M3 families
        rem = agg[~agg["config_id"].isin(chosen)].sort_values(
            ["perm_ok", "waste_total", "min_delta_egs", "mean_delta_egs"],
            ascending=[False, True, False, False],
        )
        for cid in rem["config_id"]:
            chosen.append(str(cid))
            if len(chosen) >= 2:
                break
    return ["b2_current", *chosen[:2]]


def _apply_experimental_ft_costs(
    model: highspy.Highs,
    handles: dict[str, Any],
    weeks: list[int],
    rules: SeasonRules,
    chip_by_gw: dict[int, Chip],
    options: dict[str, Any],
    *,
    state_deadline: int,
    hold_cap: int | None,
    overflow_pen: float,
) -> int:
    """Adjust jvars column costs in _build_native_milp for hold_cap and overflow_pen without editing backtesting/."""
    base_overflow_pen = max(0.0, float(options.get("ft_overflow_penalty") or 0.0))
    net_overflow_delta = float(overflow_pen) - base_overflow_pen
    if hold_cap is None and abs(net_overflow_delta) <= 1e-12:
        return 0
    ft_states = list(range(rules.free_transfer_cap + 1))
    ft_value = {
        f: sum(float(options["ft_value_list"].get(str(n), 1.5)) for n in range(f + 1))
        for f in ft_states
    }
    w_hold = float(options.get("spare_ft_hold_weight") or 0.0)
    ft_hold_weights = {
        f: w_hold * max(0.0, ft_value[f] - ft_value[1])
        for f in ft_states
    }
    capped_val = ft_hold_weights[max(1, min(rules.free_transfer_cap, int(hold_cap)))] if hold_cap is not None else None
    decay_base = float(options["decay_base"])
    lp = model.getLp()
    col_costs = lp.col_cost_
    joints: dict[int, dict[tuple[int, int], Any]] = handles["j"]
    modified = 0

    for gw in weeks:
        chip = chip_by_gw.get(gw)
        free = chip in ("wildcard", "free_hit")
        if free:
            continue
        disc = decay_base ** (gw - state_deadline)
        is_afcon_topup = bool(rules.afcon_gw15_topup and gw == 15)
        for (previous, n), var in joints[gw].items():
            delta = 0.0
            is_overflow = (
                gw > 1
                and not is_afcon_topup
                and (max(previous - n, 0) + 1 > rules.free_transfer_cap)
            )
            if (
                capped_val is not None
                and options.get("ft_value_list")
                and gw < weeks[-1]
                and not is_overflow
            ):
                next_f = next_free_transfers(rules, previous, n, chip, gw)
                if next_f > int(hold_cap):
                    delta += disc * (capped_val - ft_hold_weights[next_f])
            if abs(net_overflow_delta) > 1e-12 and is_overflow:
                delta -= disc * net_overflow_delta
            if abs(delta) > 1e-12:
                idx = int(var.index)
                model.changeColCost(idx, float(col_costs[idx]) + delta)
                modified += 1
    return modified


def _native_solve_with_study_ft(
    state: ReplayState,
    horizon: int,
    forecast_df: pd.DataFrame,
    options: dict[str, Any],
    *,
    hold_cap: int | None,
    overflow_pen: float,
) -> tuple[Decision, SolverCertificate]:
    """Certified native solve matching native_strategic_solve plus study FT cost adjustments."""
    rules = get_rules(state.rules_version)
    validate_squad(state.squad, allow_club_overage=state.deadline > 1)
    calendar = cast(
        tuple[tuple[int, Chip], ...],
        tuple(tuple(item) for item in options.get("chip_calendar", ())),
    )
    validate_chip_calendar(rules, calendar)
    chip_by_gw = dict(calendar)

    solve_t0 = time.perf_counter()
    players, xp, xmins = _forecast_universe(state, horizon, forecast_df)
    weeks = list(range(state.deadline, state.deadline + horizon))
    ids = _exact_undominated_ids(state, players, xp, xmins, weeks, options)
    target_gap = float(options.get("target_gap", 0.0))
    total_limit = float(options.get("time_limit_seconds", DEFAULT_CERTIFIED_TIME_LIMIT_SECONDS))

    seed_run_time = 0.0
    total_assembly_seconds = 0.0
    seed_model: highspy.Highs | None = None
    seed_vars: dict[str, Any] | None = None
    has_start = False
    if len(ids) > _SEED_MIN_CANDIDATES and total_limit >= _SEED_MIN_BUDGET_SECONDS:
        has_free_chip = any(chip_by_gw.get(gw) in ("wildcard", "free_hit") for gw in weeks)
        if has_free_chip:
            seed_ids, lp_run_time, lp_asm = _lp_kernel_candidate_ids(
                state,
                ids,
                weeks,
                players,
                xp,
                xmins,
                options,
                chip_by_gw,
                time_limit=min(_LP_TIME_CAP, _LP_TIME_FRACTION * total_limit),
            )
            seed_run_time += lp_run_time
            total_assembly_seconds += lp_asm
            seed_gap = max(target_gap, _LP_KERNEL_GAP)
            seed_budget = min(
                _SEED_AFTER_LP_CAP,
                max(_SEED_AFTER_LP_MIN, _SEED_AFTER_LP_FRACTION * (total_limit - seed_run_time)),
            )
        else:
            seed_ids = _seed_candidate_ids(state, ids, players, xp, xmins, weeks, options)
            seed_gap = max(target_gap, _HEURISTIC_SEED_GAP)
            seed_budget = min(_SEED_TIME_CAP, _SEED_TIME_FRACTION * total_limit)
        seed_model, seed_vars, seed_asm = _build_native_milp(
            state,
            weeks,
            players,
            xp,
            xmins,
            seed_ids,
            options,
            chip_by_gw,
            target_gap=seed_gap,
            time_limit=seed_budget,
            disable_submip=False,
        )
        _apply_experimental_ft_costs(
            seed_model,
            seed_vars,
            weeks,
            rules,
            chip_by_gw,
            options,
            state_deadline=state.deadline,
            hold_cap=hold_cap,
            overflow_pen=overflow_pen,
        )
        total_assembly_seconds += seed_asm
        seed_model.run()
        seed_run_time += float(seed_model.getRunTime())
        has_start = (
            seed_model.getSolution().value_valid
            and seed_model.getInfo().primal_solution_status
            == highspy.SolutionStatus.kSolutionStatusFeasible
        )

    elapsed_wall = time.perf_counter() - solve_t0
    remaining_budget = (
        max(1e-3, min(total_limit - seed_run_time - 0.5, total_limit - elapsed_wall))
        if seed_model is not None
        else max(1e-3, total_limit)
    )
    model, hvars, full_asm = _build_native_milp(
        state,
        weeks,
        players,
        xp,
        xmins,
        ids,
        options,
        chip_by_gw,
        target_gap=target_gap,
        time_limit=remaining_budget,
        disable_submip=has_start,
    )
    _apply_experimental_ft_costs(
        model,
        hvars,
        weeks,
        rules,
        chip_by_gw,
        options,
        state_deadline=state.deadline,
        hold_cap=hold_cap,
        overflow_pen=overflow_pen,
    )
    assembly_time_seconds = round(total_assembly_seconds + full_asm, 6)
    if has_start and seed_model is not None and seed_vars is not None:
        if not _inject_mip_start(seed_model, seed_vars, model, hvars):
            _set_highs_heuristics(model, enabled=True)
    model.run()

    info = model.getInfo()
    status = model.getModelStatus()
    if (
        not model.getSolution().value_valid
        or info.primal_solution_status != highspy.SolutionStatus.kSolutionStatusFeasible
    ):
        raise UncertifiedSolveError(f"Native solve has no feasible incumbent: {model.modelStatusToString(status)}")
    if status != highspy.HighsModelStatus.kOptimal or float(info.mip_gap) > target_gap + 1e-8:
        raise UncertifiedSolveError(
            f"Certified solve failed optimality at GW{state.deadline}: "
            f"{model.modelStatusToString(status)} gap={float(info.mip_gap)}"
        )

    decision, plans = extract_native_solution(model, hvars, state, weeks, ids, players, chip_by_gw, rules)
    objective_value, bound = model.getObjectiveValue(), float(info.mip_dual_bound)
    cert = SolverCertificate(
        True,
        objective_value,
        bound,
        abs(bound - objective_value),
        float(info.mip_gap),
        "OPTIMAL",
        round(seed_run_time + float(model.getRunTime()), 6),
        1,
        42,
        f"highs-{model.version()}-study-ft",
        "certified",
        {**options, "assembly_time_seconds": assembly_time_seconds, "plans": plans},
        solver_binary_sha256=replay_solver_binary_sha256(),
    )
    return decision, cert


def _run_h6_trajectory(task: tuple[HoardingStudySpec, str, Path]) -> dict[str, Any]:
    """Run one certified 38-GW H=6 rolling replay on S-1 or S-2."""
    spec, season, cache_root = task
    validate_calibration_season(season)
    meta = json.loads((cache_root / season / "meta.json").read_text(encoding="utf-8"))
    anchor, calendar, wide_by_gw, outcomes_by_gw, actual_points = load_cached_season_bundle(
        season, cache_root=cache_root
    )
    rules = get_rules(season)
    state = anchor.to_replay_state(season, rules_id=rules.rules_id)
    chip_by_gw = dict(calendar)

    wall_t0 = time.perf_counter()
    gw_rows: list[dict[str, Any]] = []
    transfers_by_gw: list[tuple[int, Chip | None, tuple[tuple[int, Player], ...]]] = []

    for gw in range(1, 39):
        forecast_df = wide_by_gw[gw]
        state = refresh_replay_market(state, forecast_df)
        eff_horizon = clipped_replay_horizon(gw, last_gw=38, horizon=DEFAULT_HORIZON)
        base_opts = get_strategic_replay_options(eff_horizon, decay_base=spec.decay_base, rules_version=season)
        ft_values = {
            k: round(spec.v2 * mult, 4)
            for k, mult in DIMINISHING_RATIOS.items()
            if int(k) <= rules.free_transfer_cap
        }
        options = {
            **base_opts,
            "ft_objective_mode": "legacy_diff",
            "ft_overflow_penalty": 0.4,
            "ft_value_list": ft_values,
            "spare_ft_hold_weight": effective_hold_weight(spec, eff_horizon),
            "ft_use_penalty": float(spec.ft_use_penalty),
            "chip_calendar": calendar,
            "target_gap": 0.0,
            "time_limit_seconds": DEFAULT_CERTIFIED_TIME_LIMIT_SECONDS,
        }
        decision, cert = _native_solve_with_study_ft(
            state,
            eff_horizon,
            forecast_df,
            options,
            hold_cap=spec.spare_ft_hold_cap_state,
            overflow_pen=spec.ft_overflow_penalty,
        )
        validate_decision_legality(state, decision)
        tr = transition(state, decision, outcomes_by_gw[gw])
        chip = chip_by_gw.get(gw)
        n_transfers = len(decision.transfers)
        wasted = compute_wasted_ft(season, gw, state.free_transfers, n_transfers, chip)
        transfers_by_gw.append((gw, chip, decision.transfers))
        gw_rows.append(
            {
                "gw": gw,
                "net": int(tr.net),
                "gross": int(tr.gross + tr.captain_increment),
                "hit": int(tr.hit),
                "paid_hits": int(tr.hit // 4),
                "pre_ft": int(state.free_transfers),
                "transfers": int(n_transfers),
                "wasted_ft": int(wasted),
                "chip": chip or "",
                "gap": float(cert.relative_gap),
                "optimal": cert.termination_status == "OPTIMAL",
            }
        )
        state = tr.state

    wall_elapsed = round(time.perf_counter() - wall_t0, 2)
    gws_df = pd.DataFrame(gw_rows)
    non_chip = gws_df[(gws_df["gw"] >= 2) & (~gws_df["chip"].isin(["wildcard", "free_hit"]))]
    total_hit_points = int(gws_df["hit"].sum())
    gain_stats = compute_realized_4gw_transfer_gain(transfers_by_gw, actual_points, total_hit_points)
    hurdles_h6 = compute_study_hurdles(spec, DEFAULT_HORIZON)
    hurdles_h10 = compute_study_hurdles(spec, LIVE_HORIZON)

    return {
        "season": season,
        "champion": str(meta.get("champion") or ""),
        "config_id": spec.config_id,
        "family": spec.family,
        "v2": spec.v2,
        "spare_ft_hold_weight_ref6": spec.spare_ft_hold_weight,
        "horizon_normalize_hold": spec.horizon_normalize_hold,
        "spare_ft_hold_cap_state": spec.spare_ft_hold_cap_state if spec.spare_ft_hold_cap_state is not None else "",
        "ft_use_penalty": spec.ft_use_penalty,
        "ft_overflow_penalty": spec.ft_overflow_penalty,
        "perm_2to1_h6": hurdles_h6["perm_2to1"],
        "perm_2to1_h10": hurdles_h10["perm_2to1"],
        "total_net_points": int(gws_df["net"].sum()),
        "total_gross_points": int(gws_df["gross"].sum()),
        "total_hit_points": total_hit_points,
        "early_gw2_12_net": int(gws_df[(gws_df["gw"] >= 2) & (gws_df["gw"] <= 12)]["net"].sum()),
        "mid_late_gw13_38_net": int(gws_df[gws_df["gw"] >= 13]["net"].sum()),
        "avg_ft_bank": round(float(non_chip["pre_ft"].mean()), 4),
        "non_chip_transfers_per_gw": round(float(non_chip["transfers"].mean()), 4),
        "total_non_chip_transfers": int(non_chip["transfers"].sum()),
        "total_paid_hits": int(gws_df["paid_hits"].sum()),
        "wasted_fts": int(gws_df["wasted_ft"].sum()),
        "mean_4gw_transfer_gain": gain_stats["mean_4gw_transfer_gain"],
        "all_optimal": bool(gws_df["optimal"].all()),
        "max_relative_gap": float(gws_df["gap"].max()),
        "wall_seconds": wall_elapsed,
    }


def run_h6_phase(
    *,
    config_ids: list[str] | None = None,
    workers: int | None = None,
    cache_root: Path = DEFAULT_CACHE_ROOT,
) -> pd.DataFrame:
    """Run Phase B (certified H=6 S-1/S-2 check for b2_current + top 2 H=10 winners)."""
    t0 = time.perf_counter()
    if config_ids is None:
        sweep_path = OUTPUT_DIR / "h10_gw15_24_sweep.csv"
        if not sweep_path.is_file():
            raise FileNotFoundError(f"Run --stage h10 first to generate {sweep_path}")
        config_ids = select_h6_winners(pd.read_csv(sweep_path))
    by_id = {c.config_id: c for c in build_study_configs()}
    selected_specs = [by_id[cid] for cid in config_ids]
    print(f"Phase B H=6 certified check configs: {[s.config_id for s in selected_specs]}", flush=True)

    print("Preparing cached inputs for 2025-26 and 2024-25...", flush=True)
    prepare_season_cache("2025-26", cache_root=cache_root)
    prepare_season_cache("2024-25", cache_root=cache_root)

    tasks = [
        (spec, season, cache_root)
        for season in ("2025-26", "2024-25")
        for spec in selected_specs
    ]
    n_workers = min(len(tasks), workers if workers is not None else min(6, recommended_backtest_workers()))
    rows: list[dict[str, Any]] = []
    print(f"Running {len(tasks)} certified 38-GW replays on {n_workers} workers (gap=0.0, cap=600s)...", flush=True)
    with ProcessPoolExecutor(max_workers=n_workers) as pool:
        futs = {pool.submit(_run_h6_trajectory, t): (t[1], t[0].config_id) for t in tasks}
        for fut in as_completed(futs):
            row = fut.result()
            rows.append(row)
            print(
                f"  [{row['season']}] {row['config_id']}: net={row['total_net_points']} "
                f"early={row['early_gw2_12_net']} midlate={row['mid_late_gw13_38_net']} "
                f"bank={row['avg_ft_bank']:.2f} waste={row['wasted_fts']} optimal={row['all_optimal']} "
                f"({row['wall_seconds']}s)",
                flush=True,
            )

    df = pd.DataFrame(rows)
    b2_net = df[df["config_id"] == "b2_current"].set_index("season")["total_net_points"].to_dict()
    df["delta_vs_b2_net"] = df.apply(
        lambda r: int(r["total_net_points"]) - int(b2_net[r["season"]]) if r["season"] in b2_net else 0,
        axis=1,
    )
    df = df.sort_values(["season", "delta_vs_b2_net", "config_id"], ascending=[False, False, True]).reset_index(drop=True)
    out_path = OUTPUT_DIR / "h6_hoarding_winners_certified.csv"
    df.to_csv(out_path, index=False)
    print(f"Wrote {out_path} ({len(df)} rows) in {time.perf_counter() - t0:.1f}s", flush=True)
    return df


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("h10", "h6", "all"), default="h10")
    parser.add_argument("--secs", type=int, default=180)
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument("--configs", nargs="*", default=None)
    parser.add_argument("--cache-root", type=Path, default=DEFAULT_CACHE_ROOT)
    args = parser.parse_args()
    if args.stage in ("h10", "all"):
        run_h10_phase(secs=args.secs, workers=args.workers)
    if args.stage in ("h6", "all"):
        run_h6_phase(config_ids=args.configs, workers=args.workers, cache_root=args.cache_root)


if __name__ == "__main__":
    main()

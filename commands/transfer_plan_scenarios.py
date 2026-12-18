"""Parallel Transfer Plan Scenarios with progressive disk payload."""

from __future__ import annotations

import json
import threading
import pandas as pd
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable, Mapping

from commands.export_dashboard import load_owned_picks, load_user_chips, load_user_state
from commands.solve import execute_transfer_plan, transfer_plan_options_for_dashboard
from models import get_active_transfer_plan_model_name, get_default_model_name
from models.planner_selection import strip_external_xmins_suffix
from projections.expected_gw_score import _POS_ID, PlayerGw, appearance_probability, player_gw_from_dashboard
from solver.parallelism import recommended_live_solver_threads
from solver.paths import DATA_DIR
from solver.planning import available_chips, clamp_planning_horizon, planning_gameweeks
from solver.live_ft_policy import apply_live_scenario_arm, compute_live_scenarios_digest
from solver.scenarios import (
    ARM_NAMES,
    annotate_plan_with_egs,
    feasible_scenario_arms,
    rank_scenarios,
)
from solver.transfer_plan import LIVE_SOLVER_REL_GAP

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCENARIOS_PATH = PROJECT_ROOT / "data" / "transfer_plan_scenarios.json"
SOLUTION_PATH = PROJECT_ROOT / "data" / "solution.json"

ExecutePlan = Callable[..., dict]
ProgressCallback = Callable[[dict[str, Any]], None]


class UserSquadRequired(ValueError):
    """Transfer Plan Scenarios need a live User Squad."""


def serial_arm_options(options: dict[str, Any]) -> dict[str, Any]:
    """Each concurrent arm uses serial HiGHS (no nested parallel thrash)."""
    out = dict(options)
    out["parallel"] = "off"
    out["threads"] = 1
    return out


def adaptive_arm_options(options: dict[str, Any], *, num_arms: int) -> dict[str, Any]:
    """Size per-arm HiGHS threads for isolated-process concurrent scenario solves."""
    out = dict(options)
    threads = recommended_live_solver_threads(concurrent_arms=num_arms)
    out["threads"] = threads
    out["parallel"] = "on" if threads > 1 else "off"
    return out


def _run_arm_plan(
    execute_plan: ExecutePlan,
    options: dict[str, Any],
    processed_dir: Path,
    target_gw: int,
    arm_path: Path,
) -> dict[str, Any]:
    try:
        return execute_plan(
            options,
            processed_dir=processed_dir,
            target_gw=target_gw,
            solution_path=arm_path,
        )
    finally:
        if arm_path.exists():
            arm_path.unlink()


def _solve_arm_worker(
    arm: str,
    options: dict[str, Any],
    processed_dir: Path,
    target_gw: int,
    arm_path: Path,
) -> tuple[str, dict[str, Any]]:
    plan = _run_arm_plan(execute_transfer_plan, options, processed_dir, target_gw, arm_path)
    return arm, plan


def write_scenarios_payload(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def load_scenarios_payload(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def mark_scenarios_stale(path: Path) -> dict[str, Any] | None:
    """Keep last scenarios after Dashboard Refresh; flag for re-solve."""
    payload = load_scenarios_payload(path)
    if payload is None:
        return None
    meta = dict(payload.get("meta") or {})
    meta["stale"] = True
    if meta.get("status") == "running":
        meta["status"] = "ok"
    payload = {**payload, "meta": meta}
    write_scenarios_payload(path, payload)
    return payload


def build_scenarios_payload(
    *,
    rows: list[dict[str, Any]],
    arms: tuple[str, ...],
    target_gw: int,
    horizon: int,
    free_transfers: int,
    status: str,
    stale: bool = False,
    data_digest: str | None = None,
    datasource: str | None = None,
    preflight: Any | None = None,
) -> dict[str, Any]:
    completed = [str(row["id"]) for row in rows]
    pending = [arm for arm in arms if arm not in set(completed)]
    ranked = rank_scenarios(rows) if rows else []
    active_model = datasource or get_active_transfer_plan_model_name()
    meta: dict[str, Any] = {
        "champion": active_model,
        "active_model": active_model,
        "confirmed_champion": get_default_model_name(),
        "target_gw": int(target_gw),
        "horizon": int(horizon),
        "free_transfers": int(free_transfers),
        "arms": list(arms),
        "status": status,
        "stale": bool(stale),
        "completed_arms": completed,
        "pending_arms": pending,
        "data_digest": data_digest,
    }
    if preflight is not None:
        p_dict: dict[str, Any] = (
            dict(preflight.to_dict())
            if hasattr(preflight, "to_dict")
            else (dict(preflight) if isinstance(preflight, Mapping) else {})
        )
        clean_base = strip_external_xmins_suffix(str(p_dict.get("effective_model") or active_model))
        meta.update(
            {
                "reviewed_base_model": clean_base,
                "base_model": clean_base,
                "model_override": bool(p_dict.get("override_applied", False)),
                "pinned_for_rerun": bool(p_dict.get("pinned_for_rerun", False)),
                "selection_reason": p_dict.get("selection_reason"),
                "freshness_status": p_dict.get("freshness_status"),
                "comparable_scores": dict(p_dict.get("comparable_scores") or {}),
                "latest_settled_gw": p_dict.get("latest_settled_gw"),
                "verified_prefix_end_gw": p_dict.get("verified_prefix_end_gw"),
                "scorecard_hash": p_dict.get("scorecard_hash"),
                "fallback_reason": p_dict.get("fallback_reason"),
            }
        )
    return {
        "meta": meta,
        "scenarios": ranked,
    }


def execute_transfer_plan_scenarios(
    *,
    processed_dir: Path,
    target_gw: int,
    horizon: int,
    dataset: dict[str, Any] | None = None,
    booked_chips: dict[str, list[int]] | None = None,
    enabled_chips: list[dict[str, object]] | None = None,
    available: list[dict[str, object]] | None = None,
    force_keep: list[dict[str, object]] | None = None,
    execute_plan: ExecutePlan = execute_transfer_plan,
    scenarios_path: Path = SCENARIOS_PATH,
    solution_path: Path = SOLUTION_PATH,
    on_progress: ProgressCallback | None = None,
    force: bool = False,
    gap: float = LIVE_SOLVER_REL_GAP,
    datasource: str | None = None,
    xmins_override: Path | str | None = None,
    strategic_options: Mapping[str, Any] | None = None,
    ft_options: Mapping[str, Any] | None = None,
    preflight: Any | None = None,
    expected_fpl_scoring: bool = False,
    bench_swap_proxy: bool | None = None,
) -> dict[str, Any]:
    if bench_swap_proxy is None:
        bench_swap_proxy = not expected_fpl_scoring
    if expected_fpl_scoring:
        if scenarios_path == SCENARIOS_PATH:
            scenarios_path = SCENARIOS_PATH.with_stem("transfer_plan_scenarios_expected_fpl")
        if solution_path == SOLUTION_PATH:
            solution_path = SOLUTION_PATH.with_stem("solution_expected_fpl")
    owned_ids, _c, _v, _meta = load_owned_picks(processed_dir)
    if not owned_ids:
        raise UserSquadRequired(
            "Transfer Plan Scenarios need a User Squad. Refresh with FPL_EMAIL and FPL_PASSWORD."
        )
    _itb, free_transfers = load_user_state(processed_dir)
    horizon = clamp_planning_horizon(horizon)

    active_model = datasource or get_active_transfer_plan_model_name()
    digest = compute_live_scenarios_digest(
        processed_dir=processed_dir,
        target_gw=target_gw,
        horizon=horizon,
        champion=active_model,
        booked_chips=booked_chips,
        enabled_chips=enabled_chips,
        force_keep=force_keep,
        gap=gap,
        strategic_options=strategic_options,
        ft_options=ft_options,
        xmins_override=xmins_override,
        expected_fpl_scoring=expected_fpl_scoring,
        bench_swap_proxy=bench_swap_proxy,
    )
    if not force:
        cached = load_scenarios_payload(scenarios_path)
        if (
            cached is not None
            and isinstance(cached.get("meta"), dict)
            and cached["meta"].get("data_digest") == digest
            and cached["meta"].get("status") == "ok"
            and cached.get("scenarios")
            and not cached["meta"].get("stale", False)
        ):
            if on_progress is not None:
                on_progress(cached)
            if cached.get("scenarios"):
                solution_path.parent.mkdir(parents=True, exist_ok=True)
                solution_path.write_text(
                    json.dumps(cached["scenarios"][0]["plan"], indent=2),
                    encoding="utf-8",
                )
            result = dict(cached)
            result["from_cache"] = True
            return result

    if dataset is None:
        dashboard_json = PROJECT_ROOT / "dashboard" / "dashboard_data.json"
        if dashboard_json.exists():
            try:
                loaded = json.loads(dashboard_json.read_text(encoding="utf-8"))
                dataset = loaded if isinstance(loaded, dict) else {"players": []}
            except Exception:
                dataset = {"players": []}
        else:
            dataset = {"players": []}

    gws = planning_gameweeks(target_gw, horizon)
    chips = booked_chips or {"use_wc": [], "use_bb": [], "use_fh": [], "use_tc": []}
    user_chips = load_user_chips(processed_dir)
    base = transfer_plan_options_for_dashboard(
        chips,
        horizon,
        enabled_chips=enabled_chips or [],
        available=available if available is not None else available_chips(gws, user_chips),
        target_gw=target_gw,
        force_keep=force_keep or [],
    )
    base["expected_fpl_scoring"] = expected_fpl_scoring
    base["bench_swap_proxy"] = bench_swap_proxy
    if datasource:
        base["datasource"] = datasource
    if preflight is not None:
        base["planner_preflight"] = preflight
    if strategic_options:
        base["strategic_options"] = dict(strategic_options)

    lookup = player_gw_from_dashboard(dataset, model=active_model)
    if active_model and (xmins_override is not None or not lookup):
        csv_path = DATA_DIR / f"{active_model}.csv"
        if csv_path.exists():
            csv_df = pd.read_csv(csv_path)
            id_col = "ID" if "ID" in csv_df.columns else "id"
            pos_col = "Pos" if "Pos" in csv_df.columns else "pos"
            for _, r in csv_df.iterrows():
                pid = int(r[id_col])
                pos_id = _POS_ID.get(str(r.get(pos_col)), 3)
                for gw in gws:
                    pts = float(r.get(f"{gw}_Pts") or 0.0)
                    xmins = float(r.get(f"{gw}_xMins") or 0.0)
                    dnp = r.get(f"{gw}_p_dnp")
                    p_app = appearance_probability(pts, xmins, float(dnp) if pd.notna(dnp) else None)
                    lookup[(pid, gw)] = PlayerGw(player_id=pid, position_id=pos_id, xp=pts, p_appear=p_app)
    arms = feasible_scenario_arms(free_transfers)
    completed: dict[str, dict[str, Any]] = {}
    publish_lock = threading.Lock()

    def publish(status: str) -> dict[str, Any]:
        with publish_lock:
            payload = build_scenarios_payload(
                rows=list(completed.values()),
                arms=arms,
                target_gw=target_gw,
                horizon=horizon,
                free_transfers=free_transfers,
                status=status,
                stale=False,
                data_digest=digest,
                datasource=active_model,
                preflight=preflight,
            )
            write_scenarios_payload(scenarios_path, payload)
            if status == "ok" and payload["scenarios"]:
                solution_path.parent.mkdir(parents=True, exist_ok=True)
                solution_path.write_text(
                    json.dumps(payload["scenarios"][0]["plan"], indent=2),
                    encoding="utf-8",
                )
            if on_progress is not None:
                on_progress(payload)
            return payload

    def _annotate_row(arm: str, plan: dict[str, Any]) -> dict[str, Any]:
        annotated = annotate_plan_with_egs(plan, lookup)
        return {
            "id": arm,
            "name": ARM_NAMES[arm],
            "horizon_egs": annotated["horizon_egs"],
            "solver_objective": (annotated.get("meta") or {}).get("solver_objective"),
            "plan": annotated,
        }

    per_arm_threads = recommended_live_solver_threads(concurrent_arms=len(arms))
    use_processes = execute_plan is execute_transfer_plan and per_arm_threads > 1

    def _build_arm_opts(arm: str) -> dict[str, Any]:
        armed = apply_live_scenario_arm(
            base,
            arm,
            start_gw=target_gw,
            free_transfer_bank=free_transfers,
            strategic_options=strategic_options,
            ft_options=ft_options,
        )
        opts = adaptive_arm_options(armed, num_arms=len(arms)) if use_processes else serial_arm_options(armed)
        if "gap" not in opts:
            opts["gap"] = gap
        return opts

    def _record_arm_plan(arm: str, plan: dict[str, Any]) -> None:
        row = _annotate_row(arm, plan)
        with publish_lock:
            completed[str(row["id"])] = row
        publish("running")

    arm_file_prefix = ".arm_expected_fpl" if expected_fpl_scoring else ".arm"

    def solve_one(arm: str) -> tuple[str, dict[str, Any]]:
        plan = _run_arm_plan(
            execute_plan,
            _build_arm_opts(arm),
            processed_dir,
            target_gw,
            scenarios_path.parent / f"{arm_file_prefix}_{arm}.json",
        )
        return arm, plan

    publish("running")
    pool_cls = ProcessPoolExecutor if use_processes else ThreadPoolExecutor
    with pool_cls(max_workers=max(1, len(arms))) as pool:
        if use_processes:
            futures = {
                pool.submit(
                    _solve_arm_worker,
                    arm,
                    _build_arm_opts(arm),
                    processed_dir,
                    target_gw,
                    scenarios_path.parent / f"{arm_file_prefix}_{arm}.json",
                ): arm
                for arm in arms
            }
        else:
            futures = {pool.submit(solve_one, arm): arm for arm in arms}
        for fut in as_completed(futures):
            arm, plan = fut.result()
            _record_arm_plan(arm, plan)
    return publish("ok")

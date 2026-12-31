"""Transfer Plan Scenario arms: Strategic, Unconstrained, No Hit (ADR 0042, ADR 0061)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from projections.expected_gw_score import PlayerGw, auto_captain_alternatives, expected_gw_score
from solver.ft_policy import DEFAULT_FT_OPTIONS
from solver.paths import DATA_DIR
from solver.utils import DEFAULT_PLANNING_HORIZON
from solver.xmins_risk import DEFAULT_STARTER_DNP_PENALTY, DEFAULT_XMINS_RAMP_WIDTH

ARM_STRATEGIC = "strategic"
ARM_UNCONSTRAINED = "unconstrained"
ARM_NO_HIT = "no_hit"
LIVE_OBJECTIVE_REVISION = "bench_swap_proxy_exact_lineup_v1"

# Legacy backward-compatibility aliases
ARM_OPTIMAL = ARM_UNCONSTRAINED
ARM_CONSERVATIVE = ARM_STRATEGIC

ARM_NAMES: dict[str, str] = {
    ARM_STRATEGIC: "Strategic",
    ARM_UNCONSTRAINED: "Unconstrained",
    ARM_NO_HIT: "No Hit",
}
ARM_TIEBREAK: dict[str, int] = {
    ARM_STRATEGIC: 0,
    ARM_UNCONSTRAINED: 1,
    ARM_NO_HIT: 2,
}
LEGACY_ARM_MAP: dict[str, str] = {
    "optimal": ARM_UNCONSTRAINED,
    "conservative": ARM_STRATEGIC,
}

STRATEGIC_WEEKLY_HIT_LIMIT = 2
LIVE_WEEKLY_HIT_LIMIT = 1
LIVE_HIT_COST = 4.0
NO_HIT_WEEKLY_HIT_LIMIT = 0
DEFAULT_FT_USE_PENALTY = DEFAULT_FT_OPTIONS["ft_use_penalty"]
DEFAULT_STRATEGIC_FT_USE_PENALTY = DEFAULT_FT_USE_PENALTY
DEFAULT_STRATEGIC_SPARE_FT_HOLD_WEIGHT = DEFAULT_FT_OPTIONS["spare_ft_hold_weight"]
DEFAULT_STRATEGIC_FT_OVERFLOW_PENALTY = DEFAULT_FT_OPTIONS["ft_overflow_penalty"]

BENCH_COVER_MODES: tuple[str, ...] = ("outfield_unified", "outfield_only", "legacy_15", "off")
FH_BENCH_COVER_MODES: tuple[str, ...] = ("light_outfield", "same", "off")
OUTFIELD_POS_COVER_MIN: dict[int, int] = {2: 4, 3: 3, 4: 2}

DEFAULT_STRATEGIC_OPTIONS: dict[str, Any] = {
    "hit_friction": 1.8,
    "starter_xmins_floor": 65.0,
    "starter_xmins_penalty": 4.0,
    "starter_dnp_penalty": DEFAULT_STARTER_DNP_PENALTY,
    "xmins_ramp_width": DEFAULT_XMINS_RAMP_WIDTH,
    "include_gk_starter_risk": True,
    "bench_cover_mode": "outfield_unified",
    "bench_cover_min": 11,
    "bench_cover_xmins": 65.0,
    "bench_cover_penalty": 1.5,
    "def_stack_cap": 2,
    "def_stack_penalty": 1.2,
    "gk_transfer_friction": 0.0,
    "gk_waive_if_injured": True,
    "bb_waive_bench_cover": True,
    "fh_bench_cover_mode": "light_outfield",
    "fh_bench_cover_penalty": 0.5,
    "fh_waive_def_stack": True,
    "spare_ft_hold_weight": DEFAULT_STRATEGIC_SPARE_FT_HOLD_WEIGHT,
    "ft_overflow_penalty": DEFAULT_STRATEGIC_FT_OVERFLOW_PENALTY,
}

DEFAULT_STRATEGIC_FT_SCHEDULE: dict[str, float] = DEFAULT_FT_OPTIONS["ft_value_list"]

BASE_STRATEGIC_HORIZON = 5


def effective_horizon_scale(
    horizon: int,
    decay_base: float = 0.85,
    base_horizon: int = BASE_STRATEGIC_HORIZON,
) -> float:
    """Scale factor for one-off penalties based on cumulative discounted weeks (ADR 0065).

    scale(H) = sum_{k=0}^{H-1} decay_base^k / sum_{k=0}^{base_horizon-1} decay_base^k
    """
    h = max(1, int(horizon))
    base_h = max(1, int(base_horizon))
    d = float(decay_base)
    if abs(d - 1.0) < 1e-9:
        return float(h) / float(base_h)
    eff_h = sum(d**k for k in range(h))
    eff_base = sum(d**k for k in range(base_h))
    return eff_h / eff_base


_STRATEGIC_KEY_ALIASES: dict[str, str] = {
    "hit_buffer": "hit_friction",
    "strategic_hit_buffer": "hit_friction",
    "strategic_hit_friction": "hit_friction",
    "starter_min_xmins": "starter_xmins_floor",
    "strategic_starter_min_xmins": "starter_xmins_floor",
    "strategic_starter_xmins_floor": "starter_xmins_floor",
    "strategic_starter_xmins_penalty": "starter_xmins_penalty",
    "strategic_starter_dnp_penalty": "starter_dnp_penalty",
    "starter_start_risk_penalty": "starter_dnp_penalty",
    "strategic_start_risk_penalty": "starter_dnp_penalty",
    "strategic_xmins_ramp_width": "xmins_ramp_width",
    "strategic_bench_cover_min": "bench_cover_min",
    "strategic_bench_cover_xmins": "bench_cover_xmins",
    "strategic_bench_cover_penalty": "bench_cover_penalty",
    "defensive_stack_cap": "def_stack_cap",
    "strategic_defensive_stack_cap": "def_stack_cap",
    "strategic_def_stack_cap": "def_stack_cap",
    "strategic_def_stack_penalty": "def_stack_penalty",
    "gk_friction_penalty": "gk_transfer_friction",
    "strategic_gk_friction_penalty": "gk_transfer_friction",
    "strategic_gk_transfer_friction": "gk_transfer_friction",
    "strategic_bench_cover_mode": "bench_cover_mode",
    "strategic_include_gk_starter_risk": "include_gk_starter_risk",
    "strategic_gk_waive_if_injured": "gk_waive_if_injured",
    "strategic_bb_waive_bench_cover": "bb_waive_bench_cover",
    "strategic_fh_bench_cover_mode": "fh_bench_cover_mode",
    "strategic_fh_bench_cover_penalty": "fh_bench_cover_penalty",
    "strategic_fh_waive_def_stack": "fh_waive_def_stack",
}

F3_STRATEGIC_ONLY_KEYS: frozenset[str] = frozenset({
    "include_gk_starter_risk",
    "bench_cover_mode",
    "gk_waive_if_injured",
    "bb_waive_bench_cover",
    "fh_bench_cover_mode",
    "fh_bench_cover_penalty",
    "fh_waive_def_stack",
})


def coerce_strategic_bool(value: Any, *, key: str = "") -> bool:
    """Coerce bool/int/string values cleanly without mistaking bools for ints."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(int(value))
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    label = f" for {key}" if key else ""
    raise ValueError(f"Invalid boolean value{label}: {value!r}")


def normalize_strategic_options(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    out = dict(DEFAULT_STRATEGIC_OPTIONS)
    if not raw:
        return out
    for key, val in raw.items():
        if val is None:
            continue
        canon = _STRATEGIC_KEY_ALIASES.get(str(key), str(key))
        if canon not in out:
            continue
        default_val = out[canon]
        if isinstance(default_val, bool):
            out[canon] = coerce_strategic_bool(val, key=canon)
        elif isinstance(default_val, str):
            norm_str = str(val).strip().lower()
            if canon == "bench_cover_mode" and norm_str not in BENCH_COVER_MODES:
                raise ValueError(f"Invalid bench_cover_mode {val!r}; expected one of {BENCH_COVER_MODES}")
            if canon == "fh_bench_cover_mode" and norm_str not in FH_BENCH_COVER_MODES:
                raise ValueError(f"Invalid fh_bench_cover_mode {val!r}; expected one of {FH_BENCH_COVER_MODES}")
            out[canon] = norm_str
        elif isinstance(default_val, int):
            out[canon] = int(val)
        else:
            out[canon] = float(val)
    out["gk_transfer_friction"] = max(0.0, float(out["gk_transfer_friction"]))
    out["starter_dnp_penalty"] = max(0.0, float(out["starter_dnp_penalty"]))
    out["xmins_ramp_width"] = max(0.0, float(out["xmins_ramp_width"]))
    out["fh_bench_cover_penalty"] = max(0.0, float(out["fh_bench_cover_penalty"]))
    out["bench_cover_min"] = max(0, int(out["bench_cover_min"]))
    return out


def upgrade_legacy_strategic_options(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    """Upgrade persisted pre-ADR-0081 strategic_options to F3 defaults while keeping custom overrides."""
    if not raw:
        return dict(DEFAULT_STRATEGIC_OPTIONS)
    canonical: dict[str, Any] = {}
    for key, val in raw.items():
        if val is None:
            continue
        canon = _STRATEGIC_KEY_ALIASES.get(str(key), str(key))
        if canon in DEFAULT_STRATEGIC_OPTIONS:
            canonical[canon] = val
    if not any(k in F3_STRATEGIC_ONLY_KEYS for k in canonical):
        if "starter_xmins_penalty" in canonical and abs(float(canonical["starter_xmins_penalty"]) - 10.0) <= 1e-9:
            canonical.pop("starter_xmins_penalty")
        if "bench_cover_min" in canonical and int(canonical["bench_cover_min"]) == 12:
            canonical.pop("bench_cover_min")
        if "gk_transfer_friction" in canonical and abs(float(canonical["gk_transfer_friction"]) - 1.5) <= 1e-9:
            canonical.pop("gk_transfer_friction")
    return normalize_strategic_options(canonical)


def normalize_arm_key(arm: str | None) -> str:
    if arm is None:
        return ARM_STRATEGIC
    raw = str(arm).strip().lower().replace("-", "_")
    return LEGACY_ARM_MAP.get(raw, raw)


def feasible_scenario_arms(free_transfer_bank: int = 1) -> tuple[str, ...]:
    """Must arms are Strategic + Unconstrained + No Hit (ADR 0042, ADR 0061)."""
    _ = int(free_transfer_bank)
    return (ARM_STRATEGIC, ARM_UNCONSTRAINED, ARM_NO_HIT)


def scenario_arm_overrides(
    arm: str,
    *,
    start_gw: int = 1,
    free_transfer_bank: int = 1,
    horizon: int = BASE_STRATEGIC_HORIZON,
    decay_base: float = 0.85,
    strategic_options: Mapping[str, Any] | None = None,
    strategic_ft_schedule: Mapping[str, Any] | None = None,
    spare_ft_hold_weight: float | None = None,
) -> dict[str, Any]:
    norm_arm = normalize_arm_key(arm)
    if norm_arm not in ARM_NAMES:
        raise ValueError(f"unknown Transfer Plan Scenario arm {arm!r}")
    _ = int(start_gw)
    _ = int(free_transfer_bank)
    if norm_arm != ARM_STRATEGIC:
        return {
            **DEFAULT_FT_OPTIONS,
            "ft_value_list": dict(DEFAULT_STRATEGIC_FT_SCHEDULE),
            "weekly_hit_limit": NO_HIT_WEEKLY_HIT_LIMIT if norm_arm == ARM_NO_HIT else LIVE_WEEKLY_HIT_LIMIT,
            "hit_cost": LIVE_HIT_COST,
            "strategic_mode": False,
            "strategic_options": None,
        }
    strat = normalize_strategic_options(strategic_options)
    scale = effective_horizon_scale(horizon, decay_base=decay_base)

    scaled_hit_friction = round(float(strat.get("hit_friction", 1.8)) * scale, 4)

    raw_ft = strategic_ft_schedule or DEFAULT_STRATEGIC_FT_SCHEDULE
    ft_schedule = {str(k): round(float(v), 4) for k, v in raw_ft.items()}
    raw_hold_w = strat.get("spare_ft_hold_weight") if spare_ft_hold_weight is None else spare_ft_hold_weight
    resolved_hold_weight = round(
        float(DEFAULT_STRATEGIC_SPARE_FT_HOLD_WEIGHT if raw_hold_w is None else raw_hold_w),
        4,
    )
    resolved_overflow_pen = round(
        max(0.0, float(strat.get("ft_overflow_penalty", DEFAULT_STRATEGIC_FT_OVERFLOW_PENALTY))),
        4,
    )

    strat_scaled = dict(strat)
    strat_scaled["hit_friction"] = scaled_hit_friction
    strat_scaled["gk_transfer_friction"] = round(max(0.0, float(strat.get("gk_transfer_friction", 0.0))), 4)
    strat_scaled["spare_ft_hold_weight"] = resolved_hold_weight
    strat_scaled["ft_overflow_penalty"] = resolved_overflow_pen

    return {
        "weekly_hit_limit": STRATEGIC_WEEKLY_HIT_LIMIT,
        "hit_cost": LIVE_HIT_COST,
        **DEFAULT_FT_OPTIONS,
        "ft_overflow_penalty": resolved_overflow_pen,
        "strategic_mode": True,
        "strategic_options": strat_scaled,
        "ft_value_list": ft_schedule,
        "horizon_scale": round(scale, 4),
        **strat_scaled,
    }


def apply_scenario_arm(
    base_options: Mapping[str, Any],
    arm: str,
    *,
    start_gw: int = 1,
    free_transfer_bank: int = 1,
    horizon: int | None = None,
    decay_base: float | None = None,
    strategic_options: Mapping[str, Any] | None = None,
    strategic_ft_schedule: Mapping[str, Any] | None = None,
    spare_ft_hold_weight: float | None = None,
) -> dict[str, Any]:
    norm_arm = normalize_arm_key(arm)
    options = dict(base_options)
    options.setdefault("itb_value", 0.0)
    options.pop("num_transfers", None)
    options.pop("no_transfer_gws", None)
    if norm_arm != ARM_STRATEGIC:
        options["itb_value"] = 0.0
        if options.get("no_opposing_play") == "penalty":
            options.pop("no_opposing_play")
        options.pop("ft_value_list", None)
        options.pop("horizon_scale", None)
        options.pop("spare_ft_hold_weight", None)
        options.pop("ft_overflow_penalty", None)
        for key in DEFAULT_STRATEGIC_OPTIONS:
            options.pop(key, None)
    active_strategic = dict(base_options.get("strategic_options") or {})
    old_scale = float(base_options.get("horizon_scale") or 1.0)
    if old_scale > 0 and abs(old_scale - 1.0) > 1e-4 and not strategic_options:
        if "hit_friction" in active_strategic:
            active_strategic["hit_friction"] = float(active_strategic["hit_friction"]) / old_scale
    if strategic_options:
        active_strategic.update(dict(strategic_options))
    if (
        (not strategic_options or "ft_overflow_penalty" not in strategic_options)
        and base_options.get("ft_overflow_penalty") is not None
    ):
        active_strategic["ft_overflow_penalty"] = float(base_options["ft_overflow_penalty"])
    if spare_ft_hold_weight is None and base_options.get("spare_ft_hold_weight") is not None:
        spare_ft_hold_weight = float(base_options["spare_ft_hold_weight"])
    h = int(options.get("horizon", DEFAULT_PLANNING_HORIZON)) if horizon is None else int(horizon)
    d = float(options.get("decay_base", 0.85)) if decay_base is None else float(decay_base)
    overrides = scenario_arm_overrides(
        arm,
        start_gw=start_gw,
        free_transfer_bank=free_transfer_bank,
        horizon=h,
        decay_base=d,
        strategic_options=active_strategic,
        strategic_ft_schedule=strategic_ft_schedule,
        spare_ft_hold_weight=spare_ft_hold_weight,
    )
    options.update(overrides)
    if norm_arm == ARM_STRATEGIC and base_options.get("ft_use_penalty") is not None:
        options["ft_use_penalty"] = base_options["ft_use_penalty"]
    return options


def rank_scenarios(scenarios: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted(
        scenarios,
        key=lambda row: (
            -float(row.get("horizon_egs") or 0.0),
            ARM_TIEBREAK.get(normalize_arm_key(str(row.get("id"))), 99),
            str(row.get("id")),
        ),
    )
    ranked: list[dict[str, Any]] = []
    for index, row in enumerate(ordered, start=1):
        item = dict(row)
        item["rank"] = index
        ranked.append(item)
    return ranked


def annotate_plan_with_egs(
    plan: Mapping[str, Any],
    players: Mapping[tuple[int, int], PlayerGw],
    *,
    hit_cost: float = LIVE_HIT_COST,
) -> dict[str, Any]:
    annotated = dict(plan)
    weeks_out: list[dict[str, Any]] = []
    horizon = 0.0
    meta = plan.get("meta") or {}
    start_gw = int(meta.get("next_gw") or 0)
    start_auto: dict[str, object] | None = None
    for week in plan.get("weeks") or []:
        row = dict(week)
        gw = int(row.get("gw") or 0)
        lineup = [int(pid) for pid in row.get("lineup_ids") or []]
        bench = [int(pid) for pid in row.get("bench_ids") or []]
        gw_players = {pid: players[pid, gw] for pid in lineup + bench if (pid, gw) in players}
        hits = float(row.get("hits") or 0)
        if meta.get("lineup_selection") == "exact_fixed_squad" and row.get("expected_gw_score") is not None:
            egs = float(row["expected_gw_score"])
        elif meta.get("scoring_objective") == "expected_fpl":
            egs = round(float(row["xp"]) - hits * hit_cost, 4)
        else:
            egs = expected_gw_score(
                lineup_ids=lineup,
                bench_ids=bench,
                captain_id=row.get("captain_id"),
                vice_id=row.get("vice_id"),
                players=gw_players,
                hits=hits,
                hit_cost=hit_cost,
                chip=row.get("chip"),
            )
        row["expected_gw_score"] = egs
        horizon += egs
        weeks_out.append(row)
        if gw == start_gw or start_auto is None:
            start_auto = auto_captain_alternatives(lineup, gw_players)
    annotated["weeks"] = weeks_out
    annotated["horizon_egs"] = round(horizon, 4)
    annotated["auto_captain"] = start_auto or {
        "auto_captain_id": None,
        "auto_vice_id": None,
        "next_best": [],
    }
    return annotated


def compute_scenarios_digest(
    *,
    processed_dir: Path,
    target_gw: int,
    horizon: int,
    champion: str,
    booked_chips: Mapping[str, Sequence[int]] | None = None,
    enabled_chips: Sequence[Mapping[str, object]] | None = None,
    force_keep: Sequence[Mapping[str, object]] | None = None,
    gap: float = 0.0,
    strategic_options: Mapping[str, Any] | None = None,
    xmins_override: Path | str | None = None,
    expected_fpl_scoring: bool = False,
    bench_swap_proxy: bool = True,
) -> str:
    """Deterministic SHA-256 fingerprint of inputs for cache avoidance (ADR 0057, ADR 0061)."""
    hasher = hashlib.sha256()
    for filename in ("user_picks.parquet", "user_state.parquet", "players.parquet"):
        p = processed_dir / filename
        if p.exists():
            hasher.update(p.read_bytes())
        else:
            hasher.update(b"missing")
    if xmins_override is not None:
        xp = Path(xmins_override)
        if xp.exists():
            hasher.update(xp.read_bytes())
        else:
            hasher.update(str(xmins_override).encode("utf-8"))
    params = {
        "target_gw": int(target_gw),
        "horizon": int(horizon),
        "champion": str(champion),
        "booked_chips": {k: sorted(v) for k, v in (booked_chips or {}).items()},
        "enabled_chips": sorted(
            [dict(x) for x in (enabled_chips or [])],
            key=lambda d: (str(d.get("chip")), int(d.get("chip_set") or 0)),
        ),
        "force_keep": sorted(
            [dict(x) for x in (force_keep or [])],
            key=lambda d: (int(d.get("player_id") or 0), int(d.get("gw") or 0)),
        ),
        "gap": float(gap),
        "ft_policy": DEFAULT_FT_OPTIONS,
        "objective_revision": LIVE_OBJECTIVE_REVISION,
        "strategic_weekly_hit_limit": STRATEGIC_WEEKLY_HIT_LIMIT,
        "strategic_options": normalize_strategic_options(strategic_options),
    }
    if expected_fpl_scoring or bench_swap_proxy:
        projections = DATA_DIR / f"{champion}.csv"
        hasher.update(projections.read_bytes() if projections.exists() else b"missing")
    if expected_fpl_scoring:
        params["objective_revision"] = "expected_fpl_v1"
    elif not bench_swap_proxy:
        params["objective_revision"] = "captain_dnp"
    hasher.update(json.dumps(params, sort_keys=True).encode("utf-8"))
    return hasher.hexdigest()

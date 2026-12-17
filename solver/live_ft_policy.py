"""Live planner policy overrides and explicit historical comparator."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

from solver.ft_policy import DEFAULT_FT_OPTIONS as DEFAULT_LIVE_FT_OPTIONS
from solver.scenarios import apply_scenario_arm, compute_scenarios_digest

LEGACY_S0: dict[str, Any] = {
    "ft_objective_mode": "legacy_diff",
    "ft_value": 1.5,
    "ft_value_list": {"2": 2.40, "3": 1.44, "4": 0.72, "5": 0.24},
    "ft_use_penalty": 0.40,
    "ft_overflow_penalty": 0.40,
    "spare_ft_hold_weight": 0.0,
}


def apply_live_scenario_arm(
    base_options: Mapping[str, Any],
    arm: str,
    *,
    ft_options: Mapping[str, Any] | None = None,
    historical_comparison: bool = False,
    **arm_options: Any,
) -> dict[str, Any]:
    """Apply one FT policy across arms while retaining arm-specific risk settings."""
    options = apply_scenario_arm(base_options, arm, **arm_options)
    ft_policy = {**DEFAULT_LIVE_FT_OPTIONS, **(ft_options or {})}
    if options["strategic_mode"]:
        for key in ("ft_use_penalty", "ft_overflow_penalty"):
            if key not in (ft_options or {}):
                ft_policy[key] = options[key]
    ft_policy["ft_value_list"] = dict(ft_policy["ft_value_list"])
    if not options["strategic_mode"]:
        if not historical_comparison and ft_policy["ft_objective_mode"] != "legacy_diff":
            for key in ("ft_use_penalty", "ft_overflow_penalty"):
                ft_policy[key] = DEFAULT_LIVE_FT_OPTIONS[key]
        for key in ("itb_value", "no_opposing_play", "opposing_play_penalty"):
            ft_policy.pop(key, None)
    options.update(ft_policy)
    if options["strategic_mode"]:
        options["strategic_options"].update(
            spare_ft_hold_weight=options["spare_ft_hold_weight"],
            ft_overflow_penalty=options["ft_overflow_penalty"],
        )
    return options


def compute_live_scenarios_digest(*, ft_options: Mapping[str, Any] | None = None, **kwargs: Any) -> str:
    """Invalidate stored scenario results when the live FT policy changes."""
    material = [compute_scenarios_digest(**kwargs), {**DEFAULT_LIVE_FT_OPTIONS, **(ft_options or {})}]
    return hashlib.sha256(json.dumps(material, sort_keys=True).encode()).hexdigest()

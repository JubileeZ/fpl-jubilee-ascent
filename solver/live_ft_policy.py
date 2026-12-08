"""Live planner FT defaults, independent of the frozen promotion replay policy."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

from solver.scenarios import (
    DEFAULT_STRATEGIC_FT_OVERFLOW_PENALTY,
    DEFAULT_STRATEGIC_FT_SCHEDULE,
    DEFAULT_STRATEGIC_FT_USE_PENALTY,
    DEFAULT_STRATEGIC_SPARE_FT_HOLD_WEIGHT,
    apply_scenario_arm,
    compute_scenarios_digest,
)

LEGACY_S0: dict[str, Any] = {
    "ft_value": 1.5,
    "ft_value_list": dict(DEFAULT_STRATEGIC_FT_SCHEDULE),
    "ft_use_penalty": DEFAULT_STRATEGIC_FT_USE_PENALTY,
    "ft_overflow_penalty": DEFAULT_STRATEGIC_FT_OVERFLOW_PENALTY,
    "spare_ft_hold_weight": DEFAULT_STRATEGIC_SPARE_FT_HOLD_WEIGHT,
}

DEFAULT_LIVE_FT_OPTIONS: dict[str, Any] = {
    "ft_value": 0.0,
    "ft_value_list": {"2": 1.60, "3": 0.70, "4": 0.20, "5": 0.00},
    "ft_use_penalty": 0.15,
    "ft_overflow_penalty": 0.50,
    "spare_ft_hold_weight": 0.0,
}


def apply_live_scenario_arm(
    base_options: Mapping[str, Any],
    arm: str,
    *,
    ft_options: Mapping[str, Any] | None = None,
    **arm_options: Any,
) -> dict[str, Any]:
    """Apply one FT policy across arms while retaining arm-specific risk settings."""
    options = apply_scenario_arm(base_options, arm, **arm_options)
    ft_policy = {**DEFAULT_LIVE_FT_OPTIONS, **(ft_options or {})}
    ft_policy["ft_value_list"] = dict(ft_policy["ft_value_list"])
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

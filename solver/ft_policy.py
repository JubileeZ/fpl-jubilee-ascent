"""Shared free transfer policy G for planning and evaluation (ADR 0065)."""

from typing import Any, Mapping

TERMINAL_FT_DISCOUNT_MODES: tuple[str, ...] = ("horizon", "cap_5", "undiscounted")
DEFAULT_TERMINAL_FT_DISCOUNT_MODE: str = "horizon"

DEFAULT_FT_OPTIONS: dict[str, Any] = {
    "ft_objective_mode": "terminal_v2",
    "terminal_ft_discount_mode": DEFAULT_TERMINAL_FT_DISCOUNT_MODE,
    "ft_value": 0.0,
    "ft_value_list": {"2": 1.60, "3": 0.70, "4": 0.20, "5": 0.00},
    "ft_use_penalty": 0.0,
    "ft_overflow_penalty": 0.0,
    "spare_ft_hold_weight": 0.0,
}


FT_OBJECTIVE_MODES: tuple[str, ...] = ("legacy_diff", "terminal_v2")


def terminal_ft_discount_weight(
    gamma: float,
    horizon: int,
    mode: str = DEFAULT_TERMINAL_FT_DISCOUNT_MODE,
    *,
    last_gw: int,
    max_gw: int = 38,
) -> float:
    """Discount weight applied to terminal_v2 FT bank value V(b_{H+1})."""
    norm_mode = str(mode or DEFAULT_TERMINAL_FT_DISCOUNT_MODE).strip().lower()
    if norm_mode not in TERMINAL_FT_DISCOUNT_MODES:
        raise ValueError(
            f"Invalid terminal_ft_discount_mode {mode!r}; expected one of {TERMINAL_FT_DISCOUNT_MODES}"
        )
    if int(last_gw) >= int(max_gw):
        return 0.0
    if norm_mode == "horizon":
        return pow(float(gamma), int(horizon))
    if norm_mode == "cap_5":
        return pow(float(gamma), min(int(horizon), 5))
    return 1.0


def cumulative_terminal_ft_values(
    ft_value_list: Mapping[str, Any],
    ft_value: float,
    ft_states: list[int],
) -> dict[int, float]:
    """Cumulative bank value V(b) anchored at V(0)=V(1)=0.0 for terminal_v2."""
    values: dict[int, float] = {0: 0.0, 1: 0.0}
    for s in ft_states:
        if s >= 2:
            marginal = float(ft_value_list.get(str(s), 0.0)) if ft_value_list else float(ft_value)
            values[s] = values[s - 1] + marginal
    return values

"""Shared free transfer policy G for planning and evaluation (ADR 0065)."""

from typing import Any, Mapping

DEFAULT_FT_OPTIONS: dict[str, Any] = {
    "ft_objective_mode": "terminal_v2",
    "ft_value": 0.0,
    "ft_value_list": {"2": 1.60, "3": 0.70, "4": 0.20, "5": 0.00},
    "ft_use_penalty": 0.0,
    "ft_overflow_penalty": 0.50,
    "spare_ft_hold_weight": 0.0,
}


FT_OBJECTIVE_MODES: tuple[str, ...] = ("legacy_diff", "terminal_v2")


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

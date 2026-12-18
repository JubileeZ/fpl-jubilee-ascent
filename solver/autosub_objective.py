"""Exact bench credit under independent whole-Gameweek participation."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from typing import TypeAlias

from highspy import Highs, HighsVarType, highs_linear_expression, highs_var

Vacancies: TypeAlias = tuple[int, int, int, int]
Linear: TypeAlias = highs_var | highs_linear_expression


def _fill(state: Vacancies, position: int) -> Vacancies:
    defenders, midfielders, forwards, flexible = state
    if position == 2 and defenders:
        return defenders - 1, midfielders, forwards, flexible
    if position == 3 and midfielders:
        return defenders, midfielders - 1, forwards, flexible
    if position == 4 and forwards:
        return defenders, midfielders, forwards - 1, flexible
    return defenders, midfielders, forwards, max(0, flexible - 1)


def _selected_mass(model: Highs, mass: Linear, selected: highs_var) -> highs_var:
    routed = model.addVariable(lb=0, ub=1)
    model.addConstr(routed <= mass)
    model.addConstr(routed <= selected)
    model.addConstr(routed >= mass + selected - 1)
    return routed


def expected_autosub_points(
    model: Highs,
    *,
    lineup: Mapping[int, highs_var],
    bench: Mapping[tuple[int, int], highs_var],
    positions: Mapping[int, int],
    position_caps: Mapping[int, int],
    points: Mapping[int, float],
    dnp: Mapping[int, float],
    bench_boost: int | highs_var,
    vacancies: Vacancies,
) -> Linear:
    """Attach a flow for the legal bench order and return its signed expected points."""
    goalkeepers = [p for p in lineup if positions[p] == 1]
    outfield = sorted((p for p in lineup if positions[p] != 1), key=positions.__getitem__)
    goalkeeper_dnp = model.qsum(dnp[p] * lineup[p] for p in goalkeepers)
    # Bench Boost scores all 15 directly. It never contributes autosub mass.
    if not isinstance(bench_boost, (int, float)):
        normal_gk_dnp = model.addVariable(lb=0, ub=1)
        model.addConstr(normal_gk_dnp <= goalkeeper_dnp)
        model.addConstr(normal_gk_dnp <= 1 - bench_boost)
        model.addConstr(normal_gk_dnp >= goalkeeper_dnp - bench_boost)
        goalkeeper_dnp = normal_gk_dnp
    goalkeeper_points = model.qsum(
        points[p] * _selected_mass(model, goalkeeper_dnp, bench[p, 0])
        for p in goalkeepers if points[p] != 0
    )
    if all(dnp[p] == 0 for p in outfield):
        return goalkeeper_points

    mass: dict[Vacancies, Linear] = {vacancies: model.expr(1 - bench_boost)}
    # Count certain starters jointly by position. This removes an entire
    # layer of the probability flow for each certain player.
    for pos in (2, 3, 4):
        certain = [p for p in outfield if positions[p] == pos and dnp[p] == 0]
        if not certain:
            continue
        counts = model.addVariables(range(min(position_caps[pos], len(certain)) + 1), ub=1,
                                    type=HighsVarType.kInteger)
        model.addConstr(model.qsum(counts.values()) == 1)
        model.addConstr(model.qsum(n * selected for n, selected in counts.items()) ==
                        model.qsum(lineup[p] for p in certain))
        mass = _route_counts(model, mass, pos, list(counts.values()))
    for p in outfield:
        appear = 1 - dnp[p]
        if not 0 < appear < 1:
            continue
        incoming: dict[Vacancies, list[Linear]] = defaultdict(list)
        routed_by_state = []
        for state, weight in mass.items():
            incoming[state].append(weight)
            destination = _fill(state, positions[p])
            routed = _selected_mass(model, weight, lineup[p])
            routed_by_state.append(routed)
            if destination != state:
                moved = appear * routed
                incoming[state].append(-moved)
                incoming[destination].append(moved)
        model.addConstr(model.qsum(routed_by_state) <= lineup[p])
        model.addConstr(model.qsum(routed_by_state) >= lineup[p] - bench_boost)
        mass = _next_mass(model, incoming)

    rewards: list[Linear] = [goalkeeper_points]
    for slot in (1, 2):
        incoming = defaultdict(list)
        for state, weight in mass.items():
            incoming[state].append(weight)
            eligible = []
            for p in outfield:
                destination = _fill(state, positions[p])
                if destination == state or dnp[p] == 1:
                    continue
                routed = _selected_mass(model, weight, bench[p, slot])
                eligible.append(routed)
                rewards.append(points[p] * routed)
                moved = (1 - dnp[p]) * routed
                incoming[state].append(-moved)
                incoming[destination].append(moved)
            if eligible:
                model.addConstr(model.qsum(eligible) <= weight)
        mass = _next_mass(model, incoming)

    # No future slot depends on the last reserve's appearance.
    eligible_mass = {
        pos: model.qsum(weight for state, weight in mass.items() if _fill(state, pos) != state)
        for pos in (2, 3, 4)
    }
    rewards.extend(
        points[p] * _selected_mass(model, eligible_mass[positions[p]], bench[p, 3])
        for p in outfield if points[p] != 0
    )
    return model.qsum(rewards)


def _next_mass(model: Highs, incoming: Mapping[Vacancies, list[Linear]]) -> dict[Vacancies, Linear]:
    updated: dict[Vacancies, Linear] = {}
    for state, flows in incoming.items():
        weight = model.addVariable(lb=0, ub=1)
        model.addConstr(weight == model.qsum(flows))
        updated[state] = weight
    return updated


def _route_counts(
    model: Highs, mass: Mapping[Vacancies, Linear], position: int, counts: list[highs_var],
) -> dict[Vacancies, Linear]:
    incoming: dict[Vacancies, list[Linear]] = defaultdict(list)
    for state, weight in mass.items():
        destination = state
        routed = []
        for selected in counts:
            flow = _selected_mass(model, weight, selected)
            incoming[destination].append(flow)
            routed.append(flow)
            destination = _fill(destination, position)
        model.addConstr(model.qsum(routed) == weight)
    return _next_mass(model, incoming)

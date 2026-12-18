"""Exact bench credit under independent whole-Gameweek participation."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from functools import cache
from itertools import combinations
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


def reference_bench_weights(
    squad: list[int], positions: Mapping[int, int], points: Mapping[int, float],
    dnp: Mapping[int, float], minima: tuple[int, int, int],
) -> dict[tuple[int, int], float]:
    """Estimate call-up probabilities from one forecast reference XI."""
    if len(squad) != 15 or any(p not in positions for p in squad):
        return {}
    keepers = sorted((p for p in squad if positions[p] == 1), key=lambda p: (-points[p], p))
    outfield = [p for p in squad if positions[p] != 1]
    if len(keepers) != 2:
        return {}
    candidates = (
        xi for xi in combinations(sorted(outfield), 10)
        if all(sum(positions[p] == pos for p in xi) >= minimum for pos, minimum in enumerate(minima, 2))
    )
    starters = max(candidates, key=lambda xi: sum(points[p] for p in xi), default=())
    if not starters:
        return {}
    reserves = sorted(set(outfield) - set(starters), key=lambda p: (-points[p], p))
    mass: dict[Vacancies, float] = {(*minima, 10 - sum(minima)): 1.0}

    def advance(player: int, distribution: Mapping[Vacancies, float]) -> dict[Vacancies, float]:
        after: dict[Vacancies, float] = defaultdict(float)
        for state, weight in distribution.items():
            after[state] += weight * dnp[player]
            after[_fill(state, positions[player])] += weight * (1 - dnp[player])
        return after

    for player in starters:
        mass = advance(player, mass)
    weights = {(0, 1): dnp[keepers[0]]}
    for slot, player in enumerate(reserves, 1):
        for pos in (2, 3, 4):
            weights[slot, pos] = sum(weight for state, weight in mass.items() if _fill(state, pos) != state)
        mass = advance(player, mass)
    return weights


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
    if isinstance(bench_boost, int) and bench_boost == 1:
        return model.expr()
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
    # Process positions contiguously so early layers never carry vacancy states
    # created by starters from a later position. Filling vacancies commutes.
    position_order = sorted((2, 3, 4), key=lambda pos: -sum(
        positions[p] == pos and 0 < dnp[p] < 1 for p in outfield
    ))
    for pos in position_order:
        members = [p for p in outfield if positions[p] == pos]
        certain = [p for p in members if dnp[p] == 0]
        if certain:
            counts = model.addVariables(range(min(position_caps[pos], len(certain)) + 1), ub=1,
                                        type=HighsVarType.kInteger)
            model.addConstr(model.qsum(counts.values()) == 1)
            model.addConstr(model.qsum(n * selected for n, selected in counts.items()) ==
                            model.qsum(lineup[p] for p in certain))
            mass = _route_counts(model, mass, pos, list(counts.values()), bench_boost)
        for p in members:
            if 0 < dnp[p] < 1:
                mass = _route_starter(model, mass, pos, lineup[p], 1 - dnp[p])

    return goalkeeper_points + _outfield_bench_points(model, mass, bench, positions, points, dnp, outfield)


def _outfield_bench_points(
    model: Highs, mass: Mapping[Vacancies, Linear], bench: Mapping[tuple[int, int], highs_var],
    positions: Mapping[int, int], points: Mapping[int, float], dnp: Mapping[int, float],
    outfield: list[int],
) -> Linear:
    # Earlier reserves can reach states that the starters alone never reach.
    states = set(mass)
    for _ in range(2):
        states.update({_fill(s, pos) for s in states for pos in (2, 3, 4)})
    eligible = {pos: frozenset(s for s in states if _fill(s, pos) != s) for pos in (2, 3, 4)}

    @cache
    def entering_mass(slot: int, mask: frozenset[Vacancies]) -> Linear:
        if slot == 1 or not mask:
            return model.qsum(mass[s] for s in mask if s in mass)
        # Eligibility and its preimages only decrease as seats are filled.
        # Propagate their probability, without routing the entire state vector.
        previous = entering_mass(slot - 1, mask)
        spent = {}
        for pos in (2, 3, 4):
            after = frozenset(s for s in mask if _fill(s, pos) in mask)
            if after != mask:
                spent[pos] = (entering_mass(1, mask - after) if slot == 2
                              else previous - entering_mass(slot - 1, after))
        removed = model.qsum(
            (1 - dnp[p]) * _selected_mass(model, spent[positions[p]], bench[p, slot - 1])
            for p in outfield if positions[p] in spent and dnp[p] != 1
        )
        remaining = model.addVariable(lb=0, ub=1)
        model.addConstr(remaining == previous - removed)
        return remaining

    rewards = []
    for slot in (1, 2, 3):
        eligible_mass = {pos: entering_mass(slot, mask) for pos, mask in eligible.items()}
        rewards.extend(
            points[p] * _selected_mass(model, eligible_mass[positions[p]], bench[p, slot])
            for p in outfield if points[p] != 0
        )
    return model.qsum(rewards)


def _route_starter(
    model: Highs, mass: Mapping[Vacancies, Linear], position: int, selected: highs_var, appear: float,
) -> dict[Vacancies, Linear]:
    incoming: dict[Vacancies, list[Linear]] = defaultdict(list)
    weights, routed = [], []
    for state, weight in mass.items():
        incoming[state].append(weight)
        destination = _fill(state, position)
        if destination == state:
            continue
        flow = model.addVariable(lb=0, ub=1)
        model.addConstr(flow <= weight)
        weights.append(weight)
        routed.append(flow)
        incoming[state].append(-appear * flow)
        incoming[destination].append(appear * flow)
    if routed:
        # For a selected starter, the lower bound forces every eligible
        # state to route its full mass. For an unselected one, all flow is zero.
        total = model.qsum(routed)
        model.addConstr(total <= selected)
        model.addConstr(total >= model.qsum(weights) + selected - 1)
    return _next_mass(model, incoming)


def _next_mass(model: Highs, incoming: Mapping[Vacancies, list[Linear]]) -> dict[Vacancies, Linear]:
    updated: dict[Vacancies, Linear] = {}
    for state, flows in incoming.items():
        if len(flows) == 1:
            updated[state] = flows[0]
            continue
        weight = model.addVariable(lb=0, ub=1)
        model.addConstr(weight == model.qsum(flows))
        updated[state] = weight
    return updated


def _route_counts(
    model: Highs, mass: Mapping[Vacancies, Linear], position: int, counts: list[highs_var],
    bench_boost: int | highs_var,
) -> dict[Vacancies, Linear]:
    incoming: dict[Vacancies, list[Linear]] = defaultdict(list)
    by_count: dict[int, list[highs_var]] = defaultdict(list)
    for state, weight in mass.items():
        destination = state
        routed = []
        for count in range(len(counts)):
            flow = model.addVariable(lb=0, ub=1)
            incoming[destination].append(flow)
            routed.append(flow)
            by_count[count].append(flow)
            destination = _fill(destination, position)
        model.addConstr(model.qsum(routed) == weight)
    for count, selected in enumerate(counts):
        total = model.qsum(by_count[count])
        model.addConstr(total <= selected)
        model.addConstr(total >= selected - bench_boost)
    return _next_mass(model, incoming)

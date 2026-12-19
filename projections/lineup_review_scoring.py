"""Compare fixed-squad lineup decisions on one frozen Gameweek forecast."""

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from functools import cache
from itertools import combinations, permutations
from math import isfinite
from numbers import Integral
from typing import Any, TypedDict

import pandas as pd

from projections.expected_gw_score import (
    _BB_CHIPS,
    _TC_CHIPS,
    PlayerGw,
    _norm_chip,
    expected_gw_score,
)
from solver.lineup_selection import polish_transfer_plan
from solver.solver import _gameweek_dnp_probabilities

_NEAR_TIE_THRESHOLD = 0.10
_SQUAD_POSITIONS = {1: 2, 2: 5, 3: 5, 4: 3}


class _Assignment(TypedDict):
    lineup_ids: list[int]
    bench_ids: list[int]
    captain_id: int
    vice_id: int


class _Change(TypedDict):
    kind: str
    from_ids: list[int]
    to_ids: list[int]


def _player_ids(values: Sequence[int], label: str) -> list[int]:
    if any(isinstance(value, bool) or not isinstance(value, Integral) or value <= 0 for value in values):
        raise ValueError(f"{label} requires positive integer player IDs")
    return [int(value) for value in values]


def _legal(assignment: _Assignment, positions: dict[int, int]) -> bool:
    lineup = assignment["lineup_ids"]
    bench = assignment["bench_ids"]
    captain = assignment["captain_id"]
    vice = assignment["vice_id"]
    if len(lineup) != 11 or len(bench) != 4 or set(lineup + bench) != positions.keys():
        return False
    counts = Counter(positions[pid] for pid in lineup)
    return (counts[1] == 1 and positions[bench[0]] == 1 and counts[2] >= 3 and counts[3] >= 2
            and counts[4] >= 1 and captain != vice and captain in lineup and vice in lineup)


def _assignment(raw: dict[str, Any], positions: dict[int, int], label: str) -> _Assignment:
    try:
        result: _Assignment = {
            "lineup_ids": _player_ids(raw["lineup_ids"], label),
            "bench_ids": _player_ids(raw["bench_ids"], label),
            "captain_id": _player_ids([raw["captain_id"]], label)[0],
            "vice_id": _player_ids([raw["vice_id"]], label)[0],
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"{label} requires starting XI, ordered bench, captain and vice IDs") from exc
    if not _legal(result, positions):
        raise ValueError(f"{label} must be a legal assignment of all 15 squad players")
    return result


def _forecast_inputs(
    projections: pd.DataFrame, squad: list[int], gw: int,
) -> tuple[pd.DataFrame, dict[int, PlayerGw], list[dict[str, Any]]]:
    required = ["element_type", f"{gw}_Pts", f"{gw}_xMins"]
    missing_columns = [column for column in required if column not in projections.columns]
    if missing_columns:
        raise ValueError(f"Missing GW{gw} forecast columns: {', '.join(missing_columns)}")
    if not projections.index.is_unique or not projections.columns.is_unique:
        raise ValueError("Forecast must have unique player IDs and columns")
    missing = set(squad).difference(projections.index)
    if missing:
        raise ValueError(f"Missing GW{gw} forecast for squad players: {sorted(missing)}")
    forecasts = projections.loc[squad].copy()
    minutes_column = f"{gw}_xMins"
    dnp_column = f"{gw}_p_dnp"
    points_column = f"{gw}_Pts"
    for column in [*required, *([dnp_column] if dnp_column in forecasts else [])]:
        forecasts[column] = pd.to_numeric(forecasts[column], errors="raise")
        forecasts[column] = forecasts[column].astype(float)
    if any(pos not in _SQUAD_POSITIONS for pos in forecasts["element_type"]):
        raise ValueError("Squad projections require valid player positions")
    if Counter(forecasts["element_type"]) != _SQUAD_POSITIONS:
        raise ValueError("Squad must contain two goalkeepers, five defenders, five midfielders and three forwards")
    if any(not isfinite(xmins) or xmins < 0 for xmins in forecasts[minutes_column]):
        raise ValueError(f"Invalid Gameweek minutes in GW{gw}")
    absent = _gameweek_dnp_probabilities(forecasts, squad, [gw], validate=True)
    if "web_name" not in forecasts:
        forecasts["web_name"] = [str(pid) for pid in squad]
    players = {
        pid: PlayerGw(pid, int(forecasts.at[pid, "element_type"]), float(forecasts.at[pid, points_column]),
                      1.0 - absent[pid, gw])
        for pid in squad
    }
    inputs = [
        {"player_id": pid, "position_id": player.position_id, "web_name": str(forecasts.at[pid, "web_name"]),
         "xp": player.xp, "xmins": float(forecasts.at[pid, minutes_column]),
         "p_dnp": absent[pid, gw], "p_appear": player.p_appear,
         "forecast_p_dnp": float(forecasts.at[pid, dnp_column])
         if dnp_column in forecasts and pd.notna(forecasts.at[pid, dnp_column]) else None,
         "dnp_source": "forecast" if dnp_column in forecasts and pd.notna(forecasts.at[pid, dnp_column]) else "xmins"}
        for pid, player in players.items()
    ]
    return forecasts, players, inputs


def _optimizer_assignment(
    forecasts: pd.DataFrame, squad: list[int], gw: int, chip: str | None,
) -> tuple[dict[str, Any], float]:
    week: dict[str, Any] = dict(gw=gw, squad_ids=squad, chip=chip, hits=0, buy=[], sell=[], ft=0, ft_after=0, itb=0)
    polish_transfer_plan({"meta": {}, "weeks": [week]}, {"merged_data": forecasts}, {})
    return week, float(week["xp"])


def _swaps(saved: _Assignment, target: _Assignment, positions: dict[int, int]) -> list[tuple[int, int]]:
    outgoing = [pid for pid in saved["lineup_ids"] if pid not in target["lineup_ids"]]
    incoming = [pid for pid in saved["bench_ids"] if pid in target["lineup_ids"]]
    same_position = []
    for out_id in outgoing:
        in_id = next((pid for pid in incoming if positions[pid] == positions[out_id]), None)
        if in_id is not None:
            same_position.append((out_id, in_id))
            incoming.remove(in_id)
    paired = {out_id for out_id, _ in same_position}
    return same_position + list(zip((pid for pid in outgoing if pid not in paired), incoming, strict=True))


def _isolated_scenarios(
    saved: _Assignment, target: _Assignment, positions: dict[int, int],
    scored: Callable[[_Assignment], dict[str, Any]],
) -> list[dict[str, Any]]:
    swaps = _swaps(saved, target, positions)
    replacements = {in_id: out_id for out_id, in_id in swaps}
    swapped_bench = [replacements.get(pid, pid) for pid in saved["bench_ids"]]
    bench_slots = [swapped_bench.index(pid) for pid in target["bench_ids"]]
    changes: list[_Change] = [
        {"kind": "starter_swap", "from_ids": [out_id], "to_ids": [in_id]} for out_id, in_id in swaps
    ]
    if swapped_bench != target["bench_ids"]:
        changes.append({"kind": "bench_order", "from_ids": swapped_bench, "to_ids": target["bench_ids"]})
    for kind, key in (("captain", "captain_id"), ("vice", "vice_id")):
        if saved[key] != target[key]:
            changes.append({"kind": kind, "from_ids": [saved[key]], "to_ids": [target[key]]})

    def apply(indices: tuple[int, ...]) -> tuple[_Assignment, list[_Change]]:
        assignment = saved.copy()
        lineup, bench = saved["lineup_ids"].copy(), saved["bench_ids"].copy()
        applied = []
        for index in indices:
            change = changes[index]
            kind = change["kind"]
            out_id, in_id = change["from_ids"][0], change["to_ids"][0]
            if kind == "starter_swap":
                lineup[lineup.index(out_id)] = in_id
                bench[bench.index(in_id)] = out_id
            elif kind == "bench_order":
                reordered = [bench[slot] for slot in bench_slots]
                change = {"kind": kind, "from_ids": bench, "to_ids": reordered}
                bench = reordered
            elif kind == "captain":
                assignment["captain_id"] = in_id
            else:
                assignment["vice_id"] = in_id
            applied.append(change)
        assignment["lineup_ids"], assignment["bench_ids"] = lineup, bench
        return assignment, applied

    # Consider smaller groups first. A change stays isolated whenever it is legal on its own.
    found: set[int] = set()
    scenarios = []
    for size in range(1, len(changes) + 1):
        for indices in combinations(range(len(changes)), size):
            if found.issuperset(indices):
                continue
            assignment, applied = apply(indices)
            if _legal(assignment, positions):
                scenarios.append({**scored(assignment), "changes": applied})
                found.update(indices)
        if len(found) == len(changes):
            break
    return scenarios


def _nearby_assignments(
    optimum: _Assignment, players: dict[int, PlayerGw], positions: dict[int, int], chip: str | None,
) -> list[tuple[str, _Assignment]]:
    lineup, bench = optimum["lineup_ids"], optimum["bench_ids"]
    captain, vice = optimum["captain_id"], optimum["vice_id"]

    def captain_score(pair: tuple[int, int]) -> tuple[float, int, int]:
        c, v = pair
        return players[c].xp + (1.0 - players[c].p_appear) * players[v].xp, c, v

    challenger, deputy = max((pair for pair in permutations(lineup, 2) if pair[0] != captain), key=captain_score)
    alternate_vice = max((pid for pid in lineup if pid not in (captain, vice)), key=lambda pid: (players[pid].xp, pid))
    alternatives: list[tuple[str, _Assignment]] = [
        ("alternate_captain", {**optimum, "captain_id": challenger, "vice_id": deputy}),
        ("alternate_vice", {**optimum, "vice_id": alternate_vice}),
    ]
    # Probe the nearest legal change in unconditional points for goalkeeper and outfield.
    for reserve_ids in (bench[:1], bench[1:]):
        candidates = []
        for in_id in reserve_ids:
            for out_id in lineup:
                assignment: _Assignment = {**optimum,
                    "lineup_ids": [in_id if pid == out_id else pid for pid in lineup],
                    "bench_ids": [out_id if pid == in_id else pid for pid in bench],
                }
                if _legal(assignment, positions):
                    candidates.append((players[in_id].xp - players[out_id].xp, in_id, out_id, assignment))
        if candidates:
            alternatives.append(("alternate_starter", max(candidates, key=lambda option: option[:3])[3]))
    if chip != "BB":
        for slot in (1, 2):
            order = bench.copy()
            order[slot], order[slot + 1] = order[slot + 1], order[slot]
            alternatives.append(("alternate_bench_order", {**optimum, "bench_ids": order}))
    return alternatives


def _submission_key(assignment: Mapping[str, Any]) -> tuple[tuple[int, ...], tuple[int, ...], int, int]:
    return (tuple(sorted(assignment["lineup_ids"])), tuple(assignment["bench_ids"]),
            assignment["captain_id"], assignment["vice_id"])


def score_review(
    projections: pd.DataFrame,
    squad_ids: Sequence[int],
    target_gw: int,
    baseline: dict[str, Any] | None,
    chip: str | None,
    recommendation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Score legal submissions against the same forecast and active chip, before hits."""
    squad = sorted(_player_ids(squad_ids, "Squad"))
    if len(squad) != 15 or len(set(squad)) != 15:
        raise ValueError("Squad must contain 15 distinct player IDs")
    gw = _player_ids([target_gw], "Gameweek")[0]
    forecasts, players, inputs = _forecast_inputs(projections, squad, gw)
    positions = {pid: player.position_id for pid, player in players.items()}
    saved = _assignment(baseline, positions, "Baseline") if baseline is not None else None
    recommended = _assignment(recommendation, positions, "Recommendation") if recommendation is not None else None
    chip_key = _norm_chip(chip)
    active_chip = "BB" if chip_key in _BB_CHIPS else "TC" if chip_key in _TC_CHIPS else chip

    @cache
    def points(lineup: tuple[int, ...], bench: tuple[int, ...], captain: int, vice: int) -> float:
        return expected_gw_score(lineup_ids=lineup, bench_ids=bench, captain_id=captain, vice_id=vice,
                                 players=players, chip=active_chip)

    baseline_score = points(*_submission_key(saved)) if saved is not None else None

    def scored(assignment: _Assignment) -> dict[str, Any]:
        score = points(*_submission_key(assignment))
        delta = round(score - baseline_score, 4) if baseline_score is not None else None
        return {**assignment, "expected_gw_score": score, "delta_from_baseline": delta,
                "near_tie": delta is not None and abs(delta) < _NEAR_TIE_THRESHOLD}

    week, optimizer_score = _optimizer_assignment(forecasts, squad, gw, active_chip)
    optimal = _assignment(week, positions, "Optimizer result")
    optimum = scored(optimal)
    if round(abs(optimum["expected_gw_score"] - optimizer_score), 4) > 0.0001:
        raise ValueError("Fixed-squad optimizer and Expected GW Score disagree")
    baseline_result = scored(saved) if saved is not None else None
    combined = scored(recommended) if recommended is not None else optimum
    scenarios = _isolated_scenarios(saved, recommended or optimal, positions, scored) if saved is not None else []
    comparisons = [("combined", combined), *(("isolated", scenario) for scenario in scenarios)]
    if baseline_result is not None:
        comparisons.append(("baseline", baseline_result))
    alternatives = [
        {"kind": kind, **scored(assignment)}
        for kind, assignment in _nearby_assignments(optimal, players, positions, active_chip)
    ]
    comparisons.extend((alternative["kind"], alternative) for alternative in alternatives)
    near_ties = []
    seen = {_submission_key(optimum)}
    for kind, comparison in comparisons:
        key = _submission_key(comparison)
        delta = round(comparison["expected_gw_score"] - optimizer_score, 4)
        if key not in seen and abs(delta) < _NEAR_TIE_THRESHOLD:
            near_ties.append({**comparison, "kind": kind, "delta_from_optimum": delta})
            seen.add(key)
    near_ties.sort(key=lambda row: -row["expected_gw_score"])
    return {"target_gw": gw, "chip": active_chip, "player_inputs": inputs, "optimum": optimum,
            "baseline": baseline_result, "combined": combined, "scenarios": scenarios,
            "near_ties": near_ties, "alternatives": alternatives, "near_tie_threshold": _NEAR_TIE_THRESHOLD}

"""Exact scoring of submitted lineups on fixed Transfer Plan squads."""

from collections import defaultdict
from functools import cache
from itertools import combinations, permutations
from typing import Any

from solver.autosub_objective import Vacancies, _fill
from solver.solver import _gameweek_dnp_probabilities


def polish_transfer_plan(plan: dict[str, Any], data: dict[str, Any], options: dict[str, Any]) -> None:
    """Reselect legal weekly lineups without changing transfer decisions or MILP certificates."""
    if (options.get("no_opposing_play") is True or options.get("double_defense_pick")
            or options.get("no_gk_rotation_after")):
        plan["meta"]["lineup_selection"] = "solver_hard_lineup_constraints"
        return
    weeks = plan["weeks"]
    if not weeks:
        return
    forecasts = data["merged_data"]
    dnp = _gameweek_dnp_probabilities(forecasts, forecasts.index.to_list(), [w["gw"] for w in weeks])
    summary = []
    for week in weeks:
        gw = week["gw"]
        squad = sorted(week["squad_ids"])
        position = {p: int(forecasts.at[p, "element_type"]) for p in squad}
        absent = {p: dnp[p, gw] for p in squad}
        points = {p: float(forecasts.at[p, f"{gw}_Pts"]) if absent[p] < 1 else 0.0 for p in squad}
        keepers = [p for p in squad if position[p] == 1]
        outfield = [p for p in squad if position[p] != 1]
        reserves_required = {p for p, w in options.get("force_bench_gws") or () if w == gw}
        captain_required = {p for p, w in options.get("force_captain_gws") or () if w == gw}
        vice_required = {p for p, w in options.get("force_vice_gws") or () if w == gw}
        boost = week["chip"] == "BB"
        multiplier = 2 if week["chip"] == "TC" else 1
        boost_points = sum(points.values()) if boost else 0.0

        @cache
        def reserve_points(state: Vacancies, order: tuple[int, ...]) -> float:
            if not order:
                return 0.0
            player = order[0]
            rest = order[1:]
            successor = _fill(state, position[player])
            if successor == state:
                return reserve_points(state, rest)
            q = absent[player]
            return points[player] + q * reserve_points(state, rest) + (1 - q) * reserve_points(successor, rest)

        best = None
        for starters in combinations(outfield, 10):
            if reserves_required.intersection(starters) or any(
                sum(position[p] == pos for p in starters) < minimum
                for pos, minimum in ((2, 3), (3, 2), (4, 1))
            ):
                continue
            outfield_bench = tuple(p for p in outfield if p not in starters)
            base = boost_points
            if not boost:
                mass: dict[Vacancies, float] = {(3, 2, 1, 4): 1.0}
                for p in starters:
                    updated: dict[Vacancies, float] = defaultdict(float)
                    for state, weight in mass.items():
                        if absent[p]:
                            updated[state] += weight * absent[p]
                        if absent[p] != 1:
                            updated[_fill(state, position[p])] += weight * (1 - absent[p])
                    mass = updated
                bench_score, outfield_bench = max(
                    (sum(weight * reserve_points(state, order) for state, weight in mass.items()), order)
                    for order in permutations(outfield_bench)
                )
                base = sum(points[p] for p in starters) + bench_score
            for goalkeeper, backup in permutations(keepers, 2):
                if goalkeeper in reserves_required:
                    continue
                xi = (goalkeeper, *starters)
                armbands = (
                    (points[c] + absent[c] * points[v], c, v) for c, v in permutations(xi, 2)
                    if (not captain_required or captain_required == {c})
                    and (not vice_required or vice_required == {v})
                )
                selected = max(armbands, default=None)
                if selected is None:
                    continue
                bonus, captain, vice = selected
                keeper_points = 0.0 if boost else points[goalkeeper] + absent[goalkeeper] * points[backup]
                candidate = (base + keeper_points + multiplier * bonus, xi, (backup, *outfield_bench), captain, vice)
                if best is None or candidate > best:
                    best = candidate
        reserve_points.cache_clear()
        if best is None:
            raise ValueError(f"No legal submitted XI satisfies lineup overrides in GW{gw}")
        gross, lineup, bench, captain, vice = best
        net = round(gross - float(options.get("hit_cost", 4)) * float(week["hits"]), 4)
        week.update(lineup_ids=list(lineup), bench_ids=list(bench), captain_id=captain, vice_id=vice,
                    xp=round(gross, 4), expected_gw_score=net)
        names = ", ".join(str(forecasts.at[p, "web_name"]) for p in lineup)
        bench_names = ", ".join(str(forecasts.at[p, "web_name"]) for p in bench)
        buys = ", ".join(p["name"] for p in week["buy"]) or "—"
        sells = ", ".join(p["name"] for p in week["sell"]) or "—"
        summary.append(f"GW{gw} {week['chip'] or ''} · {net:.2f} expected points\n"
                       f"Buy: {buys} | Sell: {sells}\n"
                       f"Free transfers: {week['ft']} → {week['ft_after']} | Bank: {week['itb']}\n"
                       f"XI: {names}\nBench: {bench_names}\n"
                       f"C: {forecasts.at[captain, 'web_name']} | VC: {forecasts.at[vice, 'web_name']}")
    plan["summary"] = "\n\n".join(summary)
    plan["horizon_egs"] = round(sum(w["expected_gw_score"] for w in weeks), 4)
    plan["meta"]["lineup_selection"] = "exact_fixed_squad"
    plan["meta"]["solver_projected_xp"] = plan["meta"].get("total_xp")
    plan["meta"]["total_xp"] = round(sum(w["xp"] for w in weeks), 4)
    if "strategic_audit" in plan["meta"]:
        plan["meta"]["strategic_audit_lineup"] = "milp_before_lineup_selection"

"""Find the best legal FPL squad on the snapshot's actual season points."""

from typing import Any, Literal

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from clients.fpl_api import is_purchase_eligible

DREAM_TEAM_BUDGET_CAPS: dict[str, float | None] = {
    "100": 100.0,
    "102": 102.0,
    "104": 104.0,
    "106": 106.0,
    "uncapped": None,
}
DREAM_TEAM_BUDGET_KEYS: tuple[str, ...] = tuple(DREAM_TEAM_BUDGET_CAPS)


def _has_season_activity(players: list[dict[str, Any]]) -> bool:
    return any(player.get("total_points") or player.get("minutes") for player in players)


def actual_dream_team(
    players: list[dict[str, Any]],
    *,
    budget_m: float | None = 100.0,
    price_field: Literal["price", "start_price"] = "price",
) -> dict[str, Any] | None:
    if not _has_season_activity(players):
        return None

    positions = {"G": (2, 1, 1), "D": (5, 3, 5), "M": (5, 2, 5), "F": (3, 1, 3)}
    candidates: list[tuple[dict[str, Any], int, int]] = []
    for player in sorted(players, key=lambda item: item["id"]):
        if player["pos"] not in positions or player["team_id"] is None or player["total_points"] is None:
            continue
        eligible = is_purchase_eligible(
            {"can_select": player.get("purchase_eligible"), "status": player.get("status")}
        )
        played_or_scored = (player.get("minutes") or 0) > 0 or (player.get("total_points") or 0) != 0
        if not eligible and not played_or_scored:
            continue
        current_price = player.get("price")
        effective_price = player.get(price_field)
        if price_field == "start_price" and effective_price is None:
            effective_price = current_price
        if current_price is None or effective_price is None:
            continue
        candidates.append((player, round(effective_price * 10), round(current_price * 10)))

    pool = [item[0] for item in candidates]
    points = np.array([player["total_points"] for player in pool], dtype=int)
    prices = np.array([item[1] for item in candidates], dtype=int)
    current_prices = np.array([item[2] for item in candidates], dtype=int)
    size = len(pool)
    if size < 15:
        raise RuntimeError("Too few eligible players for the Season So Far Dream Team.")
    # Three binary variables per player: squad, starting XI, captain.
    squad, lineup, captain = np.split(np.eye(3 * size), 3)
    squad_score = points @ squad
    xi_score = points @ (lineup + captain)
    cost = prices @ squad
    constraints = [
        LinearConstraint(lineup - squad, -np.inf, 0),
        LinearConstraint(captain - lineup, -np.inf, 0),
        LinearConstraint(lineup.sum(axis=0), 11, 11),
        LinearConstraint(captain.sum(axis=0), 1, 1),
    ]
    cap_tenths = round(budget_m * 10) if budget_m is not None else None
    if cap_tenths is not None:
        constraints.append(LinearConstraint(cost, 0, cap_tenths))
    clubs = np.array([player["team_id"] for player in pool])
    for club in sorted(set(clubs)):
        constraints.append(LinearConstraint(squad[clubs == club].sum(axis=0), 0, 3))
    for pos, (count, minimum, maximum) in positions.items():
        mask = np.array([player["pos"] == pos for player in pool], dtype=bool)
        constraints.append(LinearConstraint(squad[mask].sum(axis=0), count, count))
        constraints.append(LinearConstraint(lineup[mask].sum(axis=0), minimum, maximum))

    for objective in (-xi_score, -squad_score, cost):
        result = milp(
            objective, integrality=np.ones(3 * size), bounds=Bounds(0, 1),
            constraints=constraints, options={"mip_rel_gap": 0},
        )
        if not result.success:
            raise RuntimeError(f"Could not solve the Season So Far Dream Team: {result.message}")
        selected = np.rint(result.x).astype(int)
        optimum = objective @ selected
        constraints.append(LinearConstraint(objective, optimum, optimum))

    squad_mask, lineup_mask, _ = np.split(selected.astype(bool), 3)
    starters = sorted(np.flatnonzero(lineup_mask), key=lambda i: (-points[i], pool[i]["id"]))
    bench = sorted(
        np.flatnonzero(squad_mask & ~lineup_mask),
        key=lambda i: (pool[i]["pos"] != "G", -points[i], pool[i]["id"]),
    )
    spent_tenths = int(prices[squad_mask].sum())
    current_value_tenths = int(current_prices[squad_mask].sum())
    return {
        "player_ids": [pool[i]["id"] for i in (*starters, *bench)],
        "lineup_ids": [pool[i]["id"] for i in starters],
        "bench_ids": [pool[i]["id"] for i in bench],
        "captain_id": pool[starters[0]]["id"],
        "vice_captain_id": pool[starters[1]]["id"],
        "xi_points": int(points[lineup_mask].sum() + points[starters[0]]),
        "squad_points": int(points[squad_mask].sum()),
        "spent": round(spent_tenths / 10, 1),
        "current_value": round(current_value_tenths / 10, 1),
        "leftover": round((cap_tenths - spent_tenths) / 10, 1) if cap_tenths is not None else None,
        "budget": round(float(budget_m), 1) if budget_m is not None else None,
        "price_basis": "start" if price_field == "start_price" else "current",
    }


def actual_dream_teams(
    players: list[dict[str, Any]],
    budgets: tuple[str, ...] = DREAM_TEAM_BUDGET_KEYS,
) -> dict[str, Any] | None:
    if not _has_season_activity(players):
        return None
    has_start_prices = any(player.get("start_price") is not None for player in players)
    return {
        "start": (
            actual_dream_team(players, budget_m=100.0, price_field="start_price")
            if has_start_prices
            else None
        ),
        "current": {
            key: actual_dream_team(players, budget_m=DREAM_TEAM_BUDGET_CAPS[key], price_field="price")
            for key in budgets
        },
    }

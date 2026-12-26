"""Find the best legal FPL squad on the snapshot's actual season points."""

from typing import Any

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from clients.fpl_api import is_purchase_eligible


def actual_dream_team(players: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not any(player.get("total_points") or player.get("minutes") for player in players):
        return None

    positions = {"G": (2, 1, 1), "D": (5, 3, 5), "M": (5, 2, 5), "F": (3, 1, 3)}
    pool = sorted(
        (player for player in players if player["pos"] in positions
         and player["team_id"] is not None and player["price"] is not None
         and player["total_points"] is not None
         and is_purchase_eligible({"can_select": player.get("purchase_eligible"), "status": player.get("status")})),
        key=lambda player: player["id"],
    )
    points = np.array([player["total_points"] for player in pool], dtype=int)
    prices = np.array([round(player["price"] * 10) for player in pool], dtype=int)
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
        LinearConstraint(cost, 0, 1000),
    ]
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
    return {
        "player_ids": [pool[i]["id"] for i in (*starters, *bench)],
        "lineup_ids": [pool[i]["id"] for i in starters],
        "bench_ids": [pool[i]["id"] for i in bench],
        "captain_id": pool[starters[0]]["id"],
        "vice_captain_id": pool[starters[1]]["id"],
        "xi_points": int(points[lineup_mask].sum() + points[starters[0]]),
        "squad_points": int(points[squad_mask].sum()),
        "leftover": (1000 - int(prices[squad_mask].sum())) / 10,
    }

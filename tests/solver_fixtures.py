"""Shared solver test fixtures replacing retired dashboard.planner test helpers."""

from __future__ import annotations

from typing import Any

from commands.solve import transfer_plan_options_for_dashboard
from models import get_active_transfer_plan_model_name


def dataset() -> dict[str, Any]:
    positions = [1, 1] + [2] * 5 + [3] * 5 + [4] * 3 + [2]
    players = [{
        "id": index, "name": f"Player {index}", "pos_id": position,
        "pos": {1: "G", 2: "D", 3: "M", 4: "F"}[position],
        "team_id": (7 if index == 16 else index) % 5, "price": 5.0, "selling_price": 4.5,
        "projections": {f"gw{gw}": {"total_xp": float(index), "xmins": 90.0,
                                    "p_appear": 1.0} for gw in range(6, 12)},
    } for index, position in enumerate(positions, 1)]
    return {"players": players, "meta": {"owned_squad_ids": list(range(1, 16)),
            "itb": 2.0, "free_transfers": 1, "transfer_plan_start": 6}}


def make_live_solver_options(
    data: dict[str, Any],
    *,
    start_gw: int | None = None,
    end_gw: int | None = None,
    chips: dict[int, str] | None = None,
    strategic_options: dict[str, Any] | None = None,
    available_chip_rows: list[dict[str, Any]] | None = None,
    datasource: str | None = None,
) -> dict[str, Any]:
    """Build live solver options directly from dataset meta without retired dashboard.planner."""
    meta = data.get("meta") or {}
    start = int(start_gw if start_gw is not None else meta.get("transfer_plan_start", 1))
    end = int(end_gw if end_gw is not None else start)
    booked = {f"use_{chip}": [int(gw) for gw, value in (chips or {}).items() if value == chip]
              for chip in ("wc", "bb", "fh", "tc")}
    options = transfer_plan_options_for_dashboard(
        booked,
        end - start + 1,
        target_gw=start,
        available=available_chip_rows if available_chip_rows is not None else meta.get("transfer_plan_available_chips", []),
        datasource=datasource or get_active_transfer_plan_model_name(),
    )
    base_ids = list(meta.get("owned_squad_ids") or [])
    base_ft = int(meta.get("free_transfers", 1))
    options.update(
        gap=0.0,
        secs=1200,
        parallel="off",
        threads=1,
        parent_state={
            "lineup": {"slots": {str(index): pid for index, pid in enumerate(base_ids, 1)}},
            "evaluation": {
                "bankRemaining": float(meta.get("itb", 0.0)),
                "freeTransfersNext": base_ft,
                "freeTransfersLimit": int(meta.get("free_transfers_limit", base_ft)),
                "transfersMade": int(meta.get("transfers_made", 0)),
            },
        },
        strategic_options=dict(strategic_options or {}),
        booked_transfers=[],
        force_bench_gws=[],
        force_captain_gws=[],
        force_vice_gws=[],
        force_keep_gws=[],
        keep=[],
    )
    return options

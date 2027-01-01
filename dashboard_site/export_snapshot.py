"""Build the private Site's data files from existing dashboard inputs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from dashboard_site.actual_dream_team import DREAM_TEAM_BUDGET_KEYS, actual_dream_teams
from features.expected_role_prior import LIVE_SEASON
from projections.club_matchups import summarize_club_horizon
from projections.explorer_slice import COMPONENT_KEYS

PROJECT_ROOT = Path(__file__).resolve().parents[1]

PLAYER_FIELDS = (
    "id", "name", "full_name", "pos", "pos_name", "team", "team_full", "team_id", "price", "start_price",
    "news", "status", "chance", "ownership_pct", "total_points", "minutes", "starts", "apps",
    "actual_starts", "pts_per_90", "bonus", "actual_goals", "actual_assists",
    "actual_xg", "actual_xa", "actual_minutes", "actual_clean_sheets",
    "actual_goals_conceded", "actual_xgc", "defcon_hits", "defcon_hit_rate",
    "actual_saves", "defcon_per_app", "actuals_scope", "recent_history", "fixture_history", "club_fixtures", "event_point_factors",
    "pts_per_start", "ict_per_90", "inf_per_90", "cre_per_90", "thr_per_90",
    "actual_gi", "actual_xgi", "goals_per_90", "assists_per_90", "gi_per_90",
    "xg_per_90", "xa_per_90", "xgi_per_90", "goals_per_app", "assists_per_app", "gi_per_app",
    "xg_per_app", "xa_per_app", "xgi_per_app", "cs_rate", "gc_per_90", "xgc_per_90",
    "saves_per_90", "saves_per_app",
)
META_FIELDS = (
    "default_model", "target_gw", "unfinished_gameweeks", "live_gameweeks", "finished_gameweeks", "planning_gw_ids", "max_horizon",
    "projection_generated_at", "inputs_updated_at", "global_gameweeks", "transfer_plan_deadline",
)
CELL_FIELDS = ("total_xp", "xmins", *COMPONENT_KEYS)
SITE_GAMEWEEK_LIMIT = 10


def dream_team_horizons(weeks: list[int]) -> list[list[int]]:
    if len(weeks) < 2:
        return [[week, week] for week in weeks]
    start = end = weeks[0]
    for week in weeks[1:]:
        if week != end + 1:
            break
        end = week
    full = [[start, end]] if end > start else []
    return full + [[week, week] for week in weeks]


def projection_snapshot(dataset: dict[str, Any]) -> dict[str, Any]:
    meta = {key: dataset["meta"].get(key) for key in META_FIELDS}
    raw_unfinished = list(meta["unfinished_gameweeks"] or [])
    target_gw = meta.get("target_gw")
    if raw_unfinished and target_gw is not None:
        open_gws = [gw for gw in raw_unfinished if gw >= int(target_gw)]
        if not open_gws:
            open_gws = raw_unfinished
    else:
        open_gws = raw_unfinished
    meta["unfinished_gameweeks"] = open_gws[:SITE_GAMEWEEK_LIMIT]
    meta["live_gameweeks"] = sorted({
        int(gw) for gw in (meta.get("live_gameweeks") or [])
        if int(gw) not in meta["unfinished_gameweeks"]
    })
    meta["planning_gw_ids"] = [gw for gw in meta["planning_gw_ids"] if gw in meta["unfinished_gameweeks"]]
    meta["max_horizon"] = min(meta["max_horizon"], SITE_GAMEWEEK_LIMIT)
    meta["dream_team_horizons"] = dream_team_horizons(meta["unfinished_gameweeks"])
    meta["dream_team_budgets"] = list(DREAM_TEAM_BUDGET_KEYS)
    players = []
    for player in dataset["players"]:
        row = {key: player.get(key) for key in PLAYER_FIELDS}
        if row["actuals_scope"] == "season_bootstrap" and (row["minutes"] or 0) > 0:
            for field in ("apps", "cs_rate", "goals_per_app", "assists_per_app", "gi_per_app", "xg_per_app", "xa_per_app", "xgi_per_app", "saves_per_app"):
                row[field] = None
        projections = player.get("models", {}).get(meta["default_model"], player)["projections"]
        row["weeks"] = {}
        for gw in meta["unfinished_gameweeks"]:
            cell = projections.get(f"gw{gw}")
            if cell is None:
                continue
            missing = set(cell.get("missing_projection_fields", ()))
            available = cell.get("projection_available", True)
            row["weeks"][str(gw)] = {
                **{field: cell.get(field) if available and field not in missing else None for field in CELL_FIELDS},
                "fixture_label": cell.get("fixture_label"),
                "difficulty": cell.get("difficulty"),
                "fixture_count": cell.get("fixture_count"),
            }
        live_projections = player.get("live_projections") or {}
        row["live_weeks"] = {}
        for gw in meta["live_gameweeks"]:
            cell = live_projections.get(f"gw{gw}")
            if cell is None:
                continue
            missing = set(cell.get("missing_projection_fields", ()))
            available = cell.get("projection_available", True)
            row["live_weeks"][str(gw)] = {
                **{field: cell.get(field) if available and field not in missing else None for field in CELL_FIELDS},
                "fixture_label": cell.get("fixture_label"),
                "difficulty": cell.get("difficulty"),
                "fixture_count": cell.get("fixture_count"),
            }
        players.append(row)
    result: dict[str, Any] = {"meta": meta, "players": players}
    raw_matchups = dataset.get("club_matchups")
    if isinstance(raw_matchups, dict):
        has_xg = bool(raw_matchups.get("has_xg_history"))
        gws = meta["unfinished_gameweeks"]
        gw_keys = {str(gw) for gw in gws}
        trimmed_clubs: list[dict[str, Any]] = []
        for club in raw_matchups.get("clubs") or ():
            weeks = {k: v for k, v in (club.get("weeks") or {}).items() if k in gw_keys}
            trimmed_clubs.append({
                **club,
                "weeks": weeks,
                "summary": summarize_club_horizon(weeks, gws, has_xg),
            })
        result["club_matchups"] = {
            "has_xg_history": has_xg,
            "league_xg": raw_matchups.get("league_xg"),
            "league_xgc": raw_matchups.get("league_xgc"),
            "clubs": trimmed_clubs,
        }
    return result


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--projection-only", action="store_true")
    parser.add_argument("--source-sha")
    parser.add_argument("--source-run", type=int)
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    args.destination.mkdir(parents=True, exist_ok=True)
    snapshot = projection_snapshot(dataset)
    actual_variants = actual_dream_teams(dataset["players"])
    snapshot["dream_team_actual"] = actual_variants["start"] if actual_variants else None
    snapshot["dream_team_actual_variants"] = actual_variants
    if args.source_sha:
        snapshot["meta"]["source_sha"] = args.source_sha
        snapshot["meta"]["source_run"] = args.source_run
        raw = PROJECT_ROOT / "data" / "archive" / LIVE_SEASON / "raw"
        model = snapshot["meta"]["default_model"]
        write_json(args.destination / "dream-inputs.json", {
            "model": model,
            "unfinished_gameweeks": snapshot["meta"]["unfinished_gameweeks"],
            "max_horizon": snapshot["meta"]["max_horizon"],
            "dream_team_horizons": snapshot["meta"]["dream_team_horizons"],
            "dream_team_budgets": snapshot["meta"]["dream_team_budgets"],
            "bootstrap": json.loads((raw / "bootstrap_static.json").read_text(encoding="utf-8")),
            "fixtures": json.loads((raw / "fixtures_all.json").read_text(encoding="utf-8")),
            "projections_csv": (PROJECT_ROOT / "data" / f"{model}.csv").read_text(encoding="utf-8"),
        })
    write_json(args.destination / "projections.json", snapshot)


if __name__ == "__main__":
    main()

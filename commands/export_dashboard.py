import argparse
import json
import logging
import math
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from clients.env_loader import configure_utf8_stdio, load_env

load_env()
configure_utf8_stdio()

from features.builder import (
    _archive_processed_dir,
    _attach_fixture_clubs,
    attach_external_xmins,
    build_features,
    completed_performance_rows,
    load_fit_history,
    load_xmins_override,
    resolve_operational_processed_dir,
)
from features.internal_xmins import (
    SOFT_CURVE_MAX_STEP,
    build_internal_minutes_baseline,
)
from features.expected_role_prior import LIVE_SEASON
from models import get_default_model_name, get_model, list_model_names, resolve_model_or_champion
from models.scoring_matrix import EventComponent, Position, event_points
from models.planner_selection import (
    PlannerSelectionPreflight,
    check_remote_main_freshness,
    resolve_weekly_planner_model,
)
from models.selection import default_model_name as selection_default_model_name
from models.selection import load_model_selection, projection_model_names
from projections.exporter import write_solver_projection_csvs
from projections.explorer_slice import (
    COMPONENT_KEYS,
    GameweekScore,
    planning_horizon_slice,
)
from features.fdr import modified_fdr, official_fdr
from projections.club_matchups import build_club_matchup_ratings
from projections.expected_gw_score import appearance_probability
from models.champion_trust import load_champion_trust
from commands.price_report import build_price_change_report
from solver.planning import (
    MAX_PLANNING_HORIZON,
    SEASON_END_GW,
    clamp_planning_horizon,
    planning_window,
    resolve_default_target_gw,
)
from solver.utils import DEFAULT_PLANNING_HORIZON

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SEASON_START_GW = 1


def _price_change_by_player(processed_dir: Path) -> dict[int, float]:
    history_path = processed_dir / "price_history.parquet"
    if not history_path.exists():
        return {}
    try:
        report = build_price_change_report(pd.read_parquet(history_path))
    except (OSError, ValueError):
        return {}
    if report.empty or "change_since_refresh" not in report.columns:
        return {}
    out: dict[int, float] = {}
    for _, row in report.iterrows():
        change = row.get("change_since_refresh")
        if pd.isna(change):
            continue
        out[int(row["player_id"])] = round(float(change), 1)
    return out


_POS_MAP = {1: "G", 2: "D", 3: "M", 4: "F"}
_POS_NAME_MAP = {1: "Goalkeeper", 2: "Defender", 3: "Midfielder", 4: "Forward"}

_GOAL_POINTS = {1: 10.0, 2: 6.0, 3: 5.0, 4: 4.0}
_ASSIST_POINTS = 3.0
_CLEAN_SHEET_POINTS = {1: 4.0, 2: 4.0, 3: 1.0, 4: 0.0}
_DEFCON_POINTS = {1: 0.0, 2: 2.0, 3: 2.0, 4: 0.0}
_DEFCON_THRESHOLDS: dict[int, int] = {2: 10, 3: 12, 4: 12}


def _safe_float(val: Any, default: float = 0.0) -> float:
    if val is None or pd.isna(val):
        return default
    try:
        res = float(val)
        return default if math.isnan(res) or math.isinf(res) else res
    except (ValueError, TypeError):
        return default


def _rate(val: float | int | None, denom: float | int | None, ndigits: int = 2) -> float | None:
    return round(val / denom, ndigits) if val is not None and denom and denom > 0 else None


def _clean_json_obj(obj: Any) -> Any:
    """Recursively replaces NaN and Infinity with None/null for valid JSON output."""
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    elif isinstance(obj, dict):
        return {k: _clean_json_obj(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [_clean_json_obj(v) for v in obj]
    return obj


def _finished_gameweeks(processed_dir: Path) -> set[int]:
    path = processed_dir / "gameweeks.parquet"
    if not path.exists():
        return set()
    df_gw = pd.read_parquet(path)
    if "finished" not in df_gw.columns:
        return set()
    return {int(gid) for gid in df_gw.loc[df_gw["finished"], "id"]}


def _live_gameweeks(processed_dir: Path, target_gw: int) -> list[int]:
    """Unfinished Gameweek IDs strictly before target_gw that actually exist in gameweeks.parquet."""
    path = processed_dir / "gameweeks.parquet"
    if not path.exists():
        return []
    df_gw = pd.read_parquet(path)
    if not {"id", "finished"}.issubset(df_gw.columns):
        return []
    mask = (~df_gw["finished"].fillna(False).astype(bool)) & (df_gw["id"].astype(int) < int(target_gw))
    return sorted({int(gid) for gid in df_gw.loc[mask, "id"]})


def unfinished_gameweeks(processed_dir: Path) -> list[int]:
    finished = _finished_gameweeks(processed_dir)
    return [gw for gw in range(1, SEASON_END_GW + 1) if gw not in finished]


def _groupby_predictions(df_pred: pd.DataFrame) -> pd.DataFrame:
    keys = ["player_id", "gameweek_id"]
    fields = ["projected_points", "projected_minutes", *(key for key in COMPONENT_KEYS if key in df_pred)]
    grouped = df_pred.groupby(keys)
    sums = grouped[fields].sum()
    missing = grouped[fields].count().lt(grouped.size(), axis=0)
    sums["missing_projection_sources"] = [
        tuple(field for field, absent in zip(fields, row, strict=True) if absent)
        for row in missing.itertuples(index=False, name=None)
    ]
    if "p_dnp" in df_pred.columns:
        sums["p_dnp"] = grouped["p_dnp"].prod()
    return sums.reset_index()


def load_club_gw_fixtures(processed_dir: Path, club_map: dict[Any, str]) -> dict[tuple[int, int], list[dict[str, Any]]]:
    path = processed_dir / "fixtures.parquet"
    out: dict[tuple[int, int], list[dict[str, Any]]] = {}
    if not path.exists():
        return out
    df = pd.read_parquet(path)
    if df.empty or "gameweek_id" not in df.columns:
        return out
    for _, row in df.iterrows():
        gw = int(row["gameweek_id"])
        home_id = int(row["home_club_id"])
        away_id = int(row["away_club_id"])
        home_diff = modified_fdr(official_fdr(row.get("team_h_difficulty")), True)
        away_diff = modified_fdr(official_fdr(row.get("team_a_difficulty")), False)
        out.setdefault((home_id, gw), []).append(
            {
                "opponent": str(club_map.get(away_id, "UNK")),
                "opponent_id": away_id,
                "is_home": True,
                "difficulty": round(home_diff, 2),
            }
        )
        out.setdefault((away_id, gw), []).append(
            {
                "opponent": str(club_map.get(home_id, "UNK")),
                "opponent_id": home_id,
                "is_home": False,
                "difficulty": round(away_diff, 2),
            }
        )
    return out


def _fixture_fields(cells: list[dict[str, Any]]) -> dict[str, Any]:
    if not cells:
        return {"opponent": None, "is_home": None, "difficulty": None, "fixture_label": "", "fixture_count": 0}
    homes = [bool(c["is_home"]) for c in cells]
    is_home: bool | None
    if all(homes):
        is_home = True
    elif not any(homes):
        is_home = False
    else:
        is_home = None
    label = ", ".join(
        f"{c['opponent']} ({'H' if c['is_home'] else 'A'}) {c['difficulty']:.2f}" for c in cells
    )
    return {
        "opponent": ", ".join(str(c["opponent"]) for c in cells),
        "is_home": is_home,
        "difficulty": round(sum(float(c["difficulty"]) for c in cells) / len(cells), 2),
        "fixture_label": label,
        "fixture_count": len(cells),
    }


def _score_from_pred_row(row: pd.Series) -> GameweekScore:
    return GameweekScore(
        points=_safe_float(row["projected_points"]),
        minutes=_safe_float(row["projected_minutes"]),
        xp_minutes=_safe_float(row.get("xp_minutes")),
        xp_goals=_safe_float(row.get("xp_goals")),
        xp_assists=_safe_float(row.get("xp_assists")),
        xp_clean_sheet=_safe_float(row.get("xp_clean_sheet")),
        xp_conceded=_safe_float(row.get("xp_conceded")),
        xp_defcon=_safe_float(row.get("xp_defcon")),
        xp_saves=_safe_float(row.get("xp_saves")),
        xp_bonus=_safe_float(row.get("xp_bonus")),
    )


def load_user_transfer_state(processed_dir: Path) -> tuple[float, int, int, int]:
    """Return ITB in £m, Free Transfer Bank, pre-transfer FT limit, and open-GW transfers made."""
    path = processed_dir / "user_state.parquet"
    if not path.exists():
        return 0.0, 0, 0, 0
    df = pd.read_parquet(path)
    if df.empty:
        return 0.0, 0, 0, 0
    row = df.iloc[0]
    itb = round(_safe_float(row.get("bank")) / 10.0, 1)
    free_transfers = int(_safe_float(row.get("free_transfers")))
    raw_limit = row.get("free_transfers_limit")
    ft_limit = int(_safe_float(raw_limit)) if raw_limit is not None and not bool(pd.isna(raw_limit)) else free_transfers
    raw_made = row.get("transfers_made")
    transfers_made = int(_safe_float(raw_made)) if raw_made is not None and not bool(pd.isna(raw_made)) else 0
    return itb, free_transfers, ft_limit, transfers_made


def load_user_state(processed_dir: Path) -> tuple[float, int]:
    """Return ITB in £m and Free Transfer Bank size."""
    itb, free_transfers, _, _ = load_user_transfer_state(processed_dir)
    return itb, free_transfers


def load_owned_picks(
    processed_dir: Path,
) -> tuple[List[int], Optional[int], Optional[int], Dict[int, Dict[str, Any]]]:
    """User Squad IDs in Lineup Index order, Official Captain / VC, and per-player pick meta."""
    path = processed_dir / "user_picks.parquet"
    if not path.exists():
        return [], None, None, {}
    df = pd.read_parquet(path)
    if df.empty or "player_id" not in df.columns:
        return [], None, None, {}
    ordered = df.sort_values("lineup_index") if "lineup_index" in df.columns else df
    ids = [int(pid) for pid in ordered["player_id"].tolist()]
    captain_id: Optional[int] = None
    vice_id: Optional[int] = None
    if "is_captain" in ordered.columns:
        caps = ordered.loc[ordered["is_captain"].fillna(False).astype(bool)]
        if not caps.empty:
            captain_id = int(caps.iloc[0]["player_id"])
    if "is_vice_captain" in ordered.columns:
        vices = ordered.loc[ordered["is_vice_captain"].fillna(False).astype(bool)]
        if not vices.empty:
            vice_id = int(vices.iloc[0]["player_id"])
    pick_meta: Dict[int, Dict[str, Any]] = {}
    for _, row in ordered.iterrows():
        pid = int(row["player_id"])
        selling = None
        if "selling_price" in ordered.columns and pd.notna(row.get("selling_price")):
            selling = round(_safe_float(row.get("selling_price")) / 10.0, 1)
        pick_meta[pid] = {
            "lineup_index": int(row["lineup_index"]) if "lineup_index" in ordered.columns else None,
            "selling_price": selling,
        }
    return ids, captain_id, vice_id, pick_meta


def load_user_chips(processed_dir: Path) -> list[dict[str, Any]]:
    path = processed_dir / "user_chips.parquet"
    if not path.exists():
        return []
    df = pd.read_parquet(path)
    if df.empty:
        return []
    return df.to_dict(orient="records")


_HISTORY_EVENTS: tuple[tuple[str, EventComponent, str], ...] = (
    ("xp_minutes", "minutes", "minutes"),
    ("xp_goals", "goals", "goals_scored"),
    ("xp_assists", "assists", "assists"),
    ("xp_clean_sheet", "clean_sheets", "clean_sheets"),
    ("xp_conceded", "goals_conceded", "goals_conceded"),
    ("xp_defcon", "defensive_contributions", "defensive_contribution"),
    ("xp_saves", "saves", "saves"),
    ("xp_bonus", "bonus", "bonus"),
)
_HISTORY_POSITIONS: dict[int, Position] = {1: "GK", 2: "D", 3: "M", 4: "F"}


def _fixture_component_points(row: dict[str, Any], position: Position) -> dict[str, float | None]:
    points: dict[str, float | None] = {}
    for key, event, field in _HISTORY_EVENTS:
        value = _safe_float(row.get(field), math.nan)
        if not math.isfinite(value):
            points[key] = None
            continue
        if event == "defensive_contributions":
            value = float(value >= (10 if position == "D" else 12))
        points[key] = event_points(event, position, value, rules_version=LIVE_SEASON)
    total = _safe_float(row.get("total_points"), math.nan)
    known = [value for value in points.values() if value is not None]
    points["other_points"] = total - sum(known) if len(known) == len(points) and math.isfinite(total) else None
    return points


def _load_player_actuals(
    processed_dir: Path,
    finished_gws: set[int] | None = None,
    player_clubs: dict[int, int] | None = None,
    player_positions: dict[int, int] | None = None,
) -> dict[int, dict[str, Any]]:
    perf_path = processed_dir / "player_performances.parquet"
    if not perf_path.exists():
        return {}
    try:
        perf_df = pd.read_parquet(perf_path)
    except Exception:
        return {}
    if perf_df.empty or "player_id" not in perf_df.columns:
        return {}

    fixtures_path = processed_dir / "fixtures.parquet"
    finished_fixtures: set[int] = set()
    if "fixture_id" in perf_df.columns and fixtures_path.exists():
        try:
            df_fix = pd.read_parquet(fixtures_path)
            perf_df = completed_performance_rows(perf_df, df_fix)
            if {"id", "finished"} <= set(df_fix.columns):
                finished_fixtures = set(
                    df_fix.loc[df_fix["finished"].fillna(False).astype(bool), "id"].dropna()
                )
            if player_clubs:
                perf_df = _attach_fixture_clubs(perf_df, df_fix)
        except Exception:
            pass
    elif finished_gws and "gameweek_id" in perf_df.columns:
        perf_df = perf_df[perf_df["gameweek_id"].isin(finished_gws)]

    if perf_df.empty:
        return {}

    actuals: dict[int, dict[str, Any]] = {}
    for pid, group in perf_df.groupby("player_id"):
        history_fields = (
            "fixture_id", "gameweek_id", "opponent_club_id", "was_home", "total_points", "minutes",
            "goals_scored", "assists", "expected_goals", "expected_assists", "bonus",
        )
        order = [key for key in ("gameweek_id", "kickoff_time", "fixture_id") if key in group]
        history = group.sort_values(order, ascending=False) if order else group
        if "fixture_id" in history:
            history = history.drop_duplicates("fixture_id")
        recent = history.loc[:, [key for key in history_fields if key in history]].copy()
        for key in ("expected_goals", "expected_assists"):
            if key in recent:
                recent[key] = pd.to_numeric(recent[key], errors="coerce")
        verified = recent.get("fixture_id", pd.Series(index=recent.index, dtype=float)).isin(finished_fixtures)
        verified |= recent.get("gameweek_id", pd.Series(index=recent.index, dtype=float)).isin(finished_gws or ())
        recent = recent.loc[verified]
        recent_records = recent.iloc[:6].astype(object).where(recent.iloc[:6].notna(), None).to_dict("records")
        history_records = recent.astype(object).where(recent.notna(), None).to_dict("records")
        position = _HISTORY_POSITIONS.get((player_positions or {}).get(pid, 0))
        if position is not None:
            for record, stats in zip(history_records, history.loc[verified].to_dict("records"), strict=True):
                record.update(_fixture_component_points(stats, position))
        histories = {"recent_history": recent_records, "fixture_history": history_records}
        if player_clubs and pid in player_clubs and "club_id_at_fixture" in group.columns:
            target_club = player_clubs[pid]
            known_clubs = group["club_id_at_fixture"].notna()
            if known_clubs.any():
                group = group[~known_clubs | (group["club_id_at_fixture"] == target_club)]
            if group.empty:
                actuals[int(pid)] = histories
                continue
        mins = float(group["minutes"].sum()) if "minutes" in group.columns else 0.0
        played = group[group["minutes"] > 0] if "minutes" in group.columns else group
        apps = len(played) if "minutes" in group.columns else 0
        starts = int((group["starts"] > 0).sum()) if "starts" in group.columns else 0
        club_fixtures = len(group)
        goals = int(group["goals_scored"].sum()) if "goals_scored" in group.columns else 0
        assists = int(group["assists"].sum()) if "assists" in group.columns else 0
        cs = int(group["clean_sheets"].sum()) if "clean_sheets" in group.columns else 0
        gc = int(group["goals_conceded"].sum()) if "goals_conceded" in group.columns else 0
        saves = int(group["saves"].sum()) if "saves" in group.columns else 0
        xg = round(float(group["expected_goals"].astype(float).sum()), 2) if "expected_goals" in group.columns else 0.0
        xa = round(float(group["expected_assists"].astype(float).sum()), 2) if "expected_assists" in group.columns else 0.0
        xgc = round(float(group["expected_goals_conceded"].astype(float).sum()), 2) if "expected_goals_conceded" in group.columns else 0.0
        defcons = (
            played["defensive_contribution"].tolist()
            if "defensive_contribution" in played.columns
            else None
        )

        actuals[int(pid)] = {
            "minutes": mins,
            "apps": apps,
            "starts": starts,
            "club_fixtures": club_fixtures,
            "goals": goals,
            "assists": assists,
            "cs": cs,
            "gc": gc,
            "saves": saves,
            "xg": xg,
            "xa": xa,
            "xgc": xgc,
            "defcons": defcons,
            **histories,
        }
    return actuals


def _load_bootstrap_cost_change_start(processed_dir: Path) -> Dict[int, int]:
    """Fallback map of player_id -> cost_change_start from sibling raw bootstrap_static.json."""
    bs_path = processed_dir.parent / "raw" / "bootstrap_static.json"
    if not bs_path.is_file():
        return {}
    try:
        elements = json.loads(bs_path.read_text(encoding="utf-8")).get("elements") or []
    except (OSError, json.JSONDecodeError, ValueError, TypeError):
        return {}
    mapping: Dict[int, int] = {}
    for el in elements:
        pid = el.get("id")
        delta = el.get("cost_change_start")
        if pid is not None and delta is not None:
            mapping[int(pid)] = int(delta)
    return mapping


def _build_projection_cell(
    r: dict[str, Any] | None,
    fixture: dict[str, Any],
    *,
    g_pts_factor: float,
    cs_pts_factor: float,
    defcon_pts_factor: float,
) -> tuple[dict[str, Any], float, float]:
    if r is not None:
        xp_pts = round(_safe_float(r["projected_points"]), 2)
        xmins = round(_safe_float(r["projected_minutes"]), 1)
        xp_g = _safe_float(r.get("xp_goals"))
        xp_a = _safe_float(r.get("xp_assists"))
        xp_cs = _safe_float(r.get("xp_clean_sheet"))
        xp_def = _safe_float(r.get("xp_defcon"))
        xp_b = _safe_float(r.get("xp_bonus"))
        xp_min = _safe_float(r.get("xp_minutes"))
        xp_conc = _safe_float(r.get("xp_conceded"))
        xp_saves = _safe_float(r.get("xp_saves"))
        raw_dnp = r.get("p_dnp")
        p_dnp = raw_dnp if raw_dnp is not None and not pd.isna(raw_dnp) else None
    else:
        xp_pts = xmins = xp_g = xp_a = xp_cs = xp_def = xp_b = xp_min = xp_conc = xp_saves = 0.0
        p_dnp = None
    missing_sources = r.get("missing_projection_sources", ()) if r is not None else ()
    p_appear = round(
        appearance_probability(xp_pts, xmins, None if p_dnp is None else float(p_dnp)),
        4,
    )
    cell = {
        "total_xp": xp_pts,
        "xmins": xmins,
        "xg_pts": round(xp_g * g_pts_factor, 2),
        "xa_pts": round(xp_a * _ASSIST_POINTS, 2),
        "xcs_pts": round(xp_cs * cs_pts_factor, 2),
        "xdefcon_pts": round(xp_def * defcon_pts_factor, 2),
        "xb_pts": round(xp_b, 2),
        "xp_minutes": round(xp_min, 2),
        "xp_goals": round(xp_g, 2),
        "xp_assists": round(xp_a, 2),
        "xp_clean_sheet": round(xp_cs, 2),
        "xp_conceded": round(xp_conc, 2),
        "xp_defcon": round(xp_def, 2),
        "xp_saves": round(xp_saves, 2),
        "xp_bonus": round(xp_b, 2),
        "p_appear": p_appear,
        "projection_available": r is not None or not fixture["fixture_label"],
        "missing_projection_fields": [
            dst for src, dst in (("projected_points", "total_xp"), ("projected_minutes", "xmins"),
                                 *((key, key) for key in COMPONENT_KEYS))
            if r is not None and (src in missing_sources or not math.isfinite(_safe_float(r.get(src), math.nan)))
        ],
        **fixture,
    }
    return cell, xp_pts, xmins


def build_dashboard_dataset(
    processed_dir: Path,
    predictions_df: pd.DataFrame | Dict[str, pd.DataFrame],
    target_gw: int,
    horizon: int,
    default_model_name: Optional[str] = None,
    selection_path: Optional[Path] = None,
    *,
    preflight_override: PlannerSelectionPreflight | None = None,
    minutes_cascade_meta: dict[str, Any] | None = None,
    live_predictions_df: pd.DataFrame | Dict[str, pd.DataFrame] | None = None,
) -> Dict[str, Any]:
    """Compiles player metadata, historical rates, and per-GW projections across models into JSON format."""
    horizon = clamp_planning_horizon(horizon)
    players_df = pd.read_parquet(processed_dir / "players.parquet")
    clubs_df = pd.read_parquet(processed_dir / "clubs.parquet")
    price_deltas = _price_change_by_player(processed_dir)
    bootstrap_cost_deltas = (
        {} if "cost_change_start" in players_df.columns else _load_bootstrap_cost_change_start(processed_dir)
    )

    club_map = dict(zip(clubs_df["id"], clubs_df["short_name"]))
    club_name_map = dict(zip(clubs_df["id"], clubs_df["name"]))

    if isinstance(predictions_df, pd.DataFrame):
        def_name = default_model_name or get_default_model_name()
        model_preds_map = {def_name: predictions_df}
    else:
        model_preds_map = predictions_df

    model_names = list(model_preds_map.keys())
    primary_model_name = default_model_name if default_model_name in model_preds_map else model_names[0]

    raw_unfinished = unfinished_gameweeks(processed_dir)
    live_gws = _live_gameweeks(processed_dir, int(target_gw))
    if raw_unfinished:
        open_unfinished = [gw for gw in raw_unfinished if gw >= int(target_gw)]
        if open_unfinished:
            horizon_start = open_unfinished[0]
        else:
            open_unfinished = raw_unfinished
            horizon_start = raw_unfinished[0]
        horizon_end = min(horizon_start + horizon - 1, SEASON_END_GW)
        planning_gw_ids = planning_window(horizon_start, horizon_end)
    else:
        open_unfinished = []
        horizon_start = int(target_gw)
        horizon_end = min(horizon_start + horizon - 1, SEASON_END_GW)
        planning_gw_ids = []
    planning_gw_set = set(planning_gw_ids)
    finished_gws = _finished_gameweeks(processed_dir)

    grouped_models: Dict[str, dict[tuple[int, int], dict[str, Any]]] = {}
    all_gw_ids: set[int] = set(planning_gw_ids)

    for m_name, df_pred in model_preds_map.items():
        gw_grp = _groupby_predictions(df_pred)
        indexed: dict[tuple[int, int], dict[str, Any]] = {}
        for rec in gw_grp.to_dict(orient="records"):
            gw_val = int(rec["gameweek_id"])
            all_gw_ids.add(gw_val)
            indexed[(int(rec["player_id"]), gw_val)] = rec
        grouped_models[m_name] = indexed

    grouped_live: dict[tuple[int, int], dict[str, Any]] = {}
    if live_predictions_df is not None and live_gws:
        live_df = (
            live_predictions_df
            if isinstance(live_predictions_df, pd.DataFrame)
            else live_predictions_df.get(primary_model_name)
        )
        if live_df is not None and not live_df.empty:
            for rec in _groupby_predictions(live_df).to_dict(orient="records"):
                grouped_live[(int(rec["player_id"]), int(rec["gameweek_id"]))] = rec

    gw_ids = sorted(all_gw_ids) if all_gw_ids else planning_gw_ids
    club_fixtures = load_club_gw_fixtures(processed_dir, club_map)
    fixtures_path = processed_dir / "fixtures.parquet"
    perf_path = processed_dir / "player_performances.parquet"
    df_fixtures_raw = pd.read_parquet(fixtures_path) if fixtures_path.exists() else pd.DataFrame()
    df_perf_raw = pd.read_parquet(perf_path) if perf_path.exists() else pd.DataFrame()
    club_matchups = build_club_matchup_ratings(
        clubs_df, df_fixtures_raw, df_perf_raw, open_unfinished, df_players=players_df
    )
    player_clubs = (
        players_df.set_index("id")["club_id"].dropna().astype(int).to_dict()
        if "id" in players_df.columns and "club_id" in players_df.columns
        else None
    )
    player_positions = players_df.set_index("id")["position_id"].dropna().to_dict() if "position_id" in players_df else {}
    player_actuals = _load_player_actuals(
        processed_dir, finished_gws, player_clubs=player_clubs, player_positions=player_positions,
    )

    players_data: List[Dict[str, Any]] = []

    for _, p in players_df.iterrows():
        pid = int(p["id"])
        pos_id = int(p["position_id"])
        pos_code = _POS_MAP.get(pos_id, "M")
        pos_name = _POS_NAME_MAP.get(pos_id, "Midfielder")
        club_id = int(p["club_id"])
        team_short = club_map.get(club_id, "UNK")
        team_full = club_name_map.get(club_id, "Unknown")

        total_pts = _safe_float(p.get("total_points"))
        mins = _safe_float(p.get("minutes"))
        starts = _safe_float(p.get("starts"))
        ict = _safe_float(p.get("ict_index"))
        inf = _safe_float(p.get("influence"))
        cre = _safe_float(p.get("creativity"))
        thr = _safe_float(p.get("threat"))
        xg = _safe_float(p.get("expected_goals"))
        xa = _safe_float(p.get("expected_assists"))

        pts_per_start = round(total_pts / starts, 2) if starts > 0 else 0.0
        pts_per_90 = round((total_pts / mins) * 90.0, 2) if mins > 0 else 0.0
        ict_per_90 = round((ict / mins) * 90.0, 2) if mins > 0 else 0.0
        inf_per_90 = round((inf / mins) * 90.0, 2) if mins > 0 else 0.0
        cre_per_90 = round((cre / mins) * 90.0, 2) if mins > 0 else 0.0
        thr_per_90 = round((thr / mins) * 90.0, 2) if mins > 0 else 0.0

        act = player_actuals.get(pid, {})
        has_club_actuals = "minutes" in act
        if has_club_actuals:
            act_mins = int(act["minutes"])
            apps = int(act["apps"])
            act_starts = int(act["starts"])
            act_club_fixtures = int(act.get("club_fixtures", apps))
            act_goals = int(act["goals"])
            act_assists = int(act["assists"])
            act_cs = int(act["cs"])
            act_gc = int(act["gc"])
            act_saves = int(act["saves"]) if pos_id == 1 else None
            act_xg = float(act["xg"])
            act_xa = float(act["xa"])
            act_xgc = float(act["xgc"])
            defcons = act["defcons"]
        else:
            act_mins = int(mins)
            apps = int(starts) if starts > 0 else (1 if mins > 0 else 0)
            act_starts = int(starts)
            act_club_fixtures = apps
            act_goals = int(_safe_float(p.get("goals_scored")))
            act_assists = int(_safe_float(p.get("assists")))
            act_cs = int(_safe_float(p.get("clean_sheets")))
            act_gc = int(_safe_float(p.get("goals_conceded")))
            act_saves = int(_safe_float(p.get("saves"))) if pos_id == 1 else None
            act_xg = round(xg, 2)
            act_xa = round(xa, 2)
            act_xgc = round(_safe_float(p.get("expected_goals_conceded")), 2)
            defcons = None

        act_gi = act_goals + act_assists
        act_xgi = round(act_xg + act_xa, 2)

        thresh = _DEFCON_THRESHOLDS.get(pos_id)
        actions = [_safe_float(value, math.nan) for value in defcons or ()]
        if thresh is not None and actions and all(math.isfinite(value) for value in actions):
            defcon_hits = sum(1 for value in actions if value >= thresh)
            defcon_hit_rate = _rate(defcon_hits * 100.0, apps, 1)
            defcon_per_app = _rate(sum(actions), apps)
        else:
            defcon_hits = None
            defcon_hit_rate = None
            defcon_per_app = None

        nineties = (act_mins / 90.0) if act_mins > 0 else None
        goals_per_90 = _rate(act_goals, nineties)
        assists_per_90 = _rate(act_assists, nineties)
        gi_per_90 = _rate(act_gi, nineties)
        xg_per_90 = _rate(act_xg, nineties)
        xa_per_90 = _rate(act_xa, nineties)
        xgi_per_90 = _rate(act_xgi, nineties)
        gc_per_90 = _rate(act_gc, nineties)
        xgc_per_90 = _rate(act_xgc, nineties)
        saves_per_90 = _rate(act_saves, nineties)

        goals_per_app = _rate(act_goals, apps)
        assists_per_app = _rate(act_assists, apps)
        gi_per_app = _rate(act_gi, apps)
        xg_per_app = _rate(act_xg, apps)
        xa_per_app = _rate(act_xa, apps)
        xgi_per_app = _rate(act_xgi, apps)
        cs_rate = _rate(act_cs * 100.0, apps, 1)
        saves_per_app = _rate(act_saves, apps)

        g_pts_factor = _GOAL_POINTS.get(pos_id, 5.0)
        cs_pts_factor = _CLEAN_SHEET_POINTS.get(pos_id, 1.0)
        defcon_pts_factor = _DEFCON_POINTS.get(pos_id, 0.0)

        player_models_dict: Dict[str, Any] = {}

        for m_name, indexed_preds in grouped_models.items():
            projections: Dict[str, Dict[str, Any]] = {}
            total_xp_horizon = 0.0
            total_xmins_horizon = 0.0
            projection_by_gw: dict[int, GameweekScore] = {}

            for gw in gw_ids:
                r = indexed_preds.get((pid, gw))
                if r is not None:
                    projection_by_gw[gw] = _score_from_pred_row(r)
                cell, xp_pts, xmins = _build_projection_cell(
                    r,
                    _fixture_fields(club_fixtures.get((club_id, gw), [])),
                    g_pts_factor=g_pts_factor,
                    cs_pts_factor=cs_pts_factor,
                    defcon_pts_factor=defcon_pts_factor,
                )
                projections[f"gw{gw}"] = cell
                if gw in planning_gw_set:
                    total_xp_horizon += xp_pts
                    total_xmins_horizon += xmins

            explorer = {"planning_horizon": planning_horizon_slice(projection_by_gw, planning_gw_ids)}
            player_models_dict[m_name] = {
                "projections": projections,
                "total_xp_horizon": round(total_xp_horizon, 2),
                "total_xmins_horizon": round(total_xmins_horizon, 1),
                "explorer": explorer,
            }

        primary_model_data = player_models_dict.get(primary_model_name) or list(player_models_dict.values())[0]

        web_name = str(p.get("web_name", f"Player {pid}"))
        first_name = str(p.get("first_name", ""))
        second_name = str(p.get("second_name", ""))

        raw_chance = p.get("chance_of_playing_next_round")
        chance_val = None if pd.isna(raw_chance) or raw_chance is None else int(raw_chance)
        purchase_eligible = p.get("purchase_eligible")

        raw_now_cost = _safe_float(p.get("now_cost"), math.nan)
        raw_cost_delta = p.get("cost_change_start")
        if raw_cost_delta is None or pd.isna(raw_cost_delta):
            raw_cost_delta = bootstrap_cost_deltas.get(pid)
        start_price = (
            _clean_json_obj(_rate(raw_now_cost - float(raw_cost_delta), 10.0, 1))
            if raw_cost_delta is not None and math.isfinite(raw_now_cost)
            else None
        )

        has_live_model_preds = bool(grouped_live)
        primary_live_projections: Dict[str, Dict[str, Any]] = {}
        for gw in live_gws:
            live_row = grouped_live.get((pid, gw))
            gw_fixtures = club_fixtures.get((club_id, gw), [])
            if live_row is None and (not has_live_model_preds or gw_fixtures):
                continue
            live_cell, _, _ = _build_projection_cell(
                live_row,
                _fixture_fields(gw_fixtures),
                g_pts_factor=g_pts_factor,
                cs_pts_factor=cs_pts_factor,
                defcon_pts_factor=defcon_pts_factor,
            )
            primary_live_projections[f"gw{gw}"] = live_cell

        player_dict = {
            "id": pid,
            "code": int(p.get("code", pid)),
            "name": web_name,
            "full_name": f"{first_name} {second_name}".strip(),
            "pos": pos_code,
            "pos_name": pos_name,
            "pos_id": pos_id,
            "team": team_short,
            "team_full": team_full,
            "team_id": club_id,
            "price": _clean_json_obj(_rate(raw_now_cost, 10.0, 1)),
            "start_price": start_price,
            "purchase_eligible": None if pd.isna(purchase_eligible) else bool(purchase_eligible),
            "status": str(p.get("status", "a")),
            "chance": chance_val,
            "news": str(p.get("news", "") or ""),
            "ownership_pct": _clean_json_obj(round(_safe_float(p.get("selected_by_percent"), math.nan), 2)),
            "change_since_refresh": price_deltas.get(pid),
            "pts_per_start": pts_per_start,
            "pts_per_90": pts_per_90,
            "ict_per_90": ict_per_90,
            "inf_per_90": inf_per_90,
            "cre_per_90": cre_per_90,
            "thr_per_90": thr_per_90,
            "total_points": int(total_pts),
            "minutes": int(mins),
            "starts": int(starts),
            "clean_sheets": int(_safe_float(p.get("clean_sheets"))),
            "bonus": int(_safe_float(p.get("bonus"))),
            "goals_scored": int(_safe_float(p.get("goals_scored"))),
            "assists": int(_safe_float(p.get("assists"))),
            "apps": apps,
            "club_fixtures": act_club_fixtures,
            "actual_starts": act_starts,
            "actuals_scope": "current_club" if has_club_actuals else "season_bootstrap",
            "event_point_factors": {"goals": g_pts_factor, "assists": _ASSIST_POINTS, "clean_sheets": cs_pts_factor},
            "actual_minutes": act_mins,
            "actual_goals": act_goals,
            "actual_assists": act_assists,
            "actual_gi": act_gi,
            "actual_xg": act_xg,
            "actual_xa": act_xa,
            "actual_xgi": act_xgi,
            "goals_per_90": goals_per_90,
            "assists_per_90": assists_per_90,
            "gi_per_90": gi_per_90,
            "xg_per_90": xg_per_90,
            "xa_per_90": xa_per_90,
            "xgi_per_90": xgi_per_90,
            "goals_per_app": goals_per_app,
            "assists_per_app": assists_per_app,
            "gi_per_app": gi_per_app,
            "xg_per_app": xg_per_app,
            "xa_per_app": xa_per_app,
            "xgi_per_app": xgi_per_app,
            "actual_clean_sheets": act_cs,
            "cs_rate": cs_rate,
            "actual_goals_conceded": act_gc,
            "gc_per_90": gc_per_90,
            "actual_xgc": act_xgc,
            "xgc_per_90": xgc_per_90,
            "defcon_hits": defcon_hits,
            "defcon_hit_rate": defcon_hit_rate,
            "defcon_per_app": defcon_per_app,
            "recent_history": act.get("recent_history", []),
            "fixture_history": act.get("fixture_history", []),
            "actual_saves": act_saves,
            "saves_per_90": saves_per_90,
            "saves_per_app": saves_per_app,
            "models": player_models_dict,
            "projections": primary_model_data["projections"],
            "live_projections": primary_live_projections,
            "total_xp_horizon": primary_model_data["total_xp_horizon"],
            "total_xmins_horizon": primary_model_data["total_xmins_horizon"],
            "explorer": primary_model_data["explorer"],
        }
        players_data.append(player_dict)

    plan_start = resolve_default_target_gw(processed_dir)
    gameweeks_path = processed_dir / "gameweeks.parquet"
    gameweeks = pd.read_parquet(gameweeks_path) if gameweeks_path.exists() else pd.DataFrame()
    deadline = gameweeks.loc[gameweeks["id"] == plan_start, "deadline_time"] if {"id", "deadline_time"}.issubset(gameweeks.columns) else pd.Series(dtype=object)
    input_files = [processed_dir / "players.parquet", gameweeks_path]
    inputs_updated_at = datetime.fromtimestamp(min(path.stat().st_mtime for path in input_files), timezone.utc).isoformat() if all(path.exists() for path in input_files) else None

    global_gw_benchmarks: dict[int, dict[str, Any]] = {}
    if not gameweeks.empty and "id" in gameweeks.columns:
        for _, grow in gameweeks.iterrows():
            gid = int(grow["id"])
            chip_plays_raw = grow.get("chip_plays")
            if isinstance(chip_plays_raw, str):
                try:
                    chips_parsed = json.loads(chip_plays_raw)
                except Exception:
                    chips_parsed = []
            elif isinstance(chip_plays_raw, list):
                chips_parsed = chip_plays_raw
            else:
                chips_parsed = []
            global_gw_benchmarks[gid] = {
                "id": gid,
                "average_entry_score": None if pd.isna(grow.get("average_entry_score")) else int(grow["average_entry_score"]),
                "highest_score": None if pd.isna(grow.get("highest_score")) else int(grow["highest_score"]),
                "ranked_count": None if pd.isna(grow.get("ranked_count")) else int(grow["ranked_count"]),
                "chip_plays": chips_parsed,
            }

    trust = load_champion_trust(selection_path=selection_path)
    preflight = preflight_override if preflight_override is not None else _resolve_export_preflight(selection_path, processed_dir)
    active_tp_model = (
        preflight.effective_model
        if preflight.effective_model in model_names
        else trust["confirmed_champion"]
    )
    dataset = {
        "meta": {
            "target_gw": horizon_start,
            "horizon": horizon,
            "horizon_start": horizon_start,
            "horizon_end": horizon_end,
            "max_horizon": MAX_PLANNING_HORIZON,
            "gw_ids": gw_ids,
            "planning_gw_ids": planning_gw_ids,
            "unfinished_gameweeks": open_unfinished,
            "live_gameweeks": live_gws,
            "finished_gameweeks": sorted(finished_gws),
            "models": model_names,
            "default_model": primary_model_name,
            "confirmed_champion": trust["confirmed_champion"],
            "provisional_active": trust["provisional_active"],
            "dual_tier_active": trust["dual_tier_active"],
            "active_transfer_plan_model": active_tp_model,
            "planner_preflight": preflight.to_dict(),
            "minutes_cascade": minutes_cascade_meta or {"mode": "off", "profile": "layer1_native"},
            "catalog_models": list_model_names(),
            "transfer_plan_start": plan_start,
            "transfer_plan_deadline": str(deadline.iloc[0]) if len(deadline) and pd.notna(deadline.iloc[0]) else None,
            "projection_generated_at": datetime.now(timezone.utc).isoformat(),
            "inputs_updated_at": inputs_updated_at,
            "champion_trust": trust,
            "global_gameweeks": global_gw_benchmarks,
        },
        "players": players_data,
        "club_matchups": club_matchups,
    }
    return dataset



def _resolve_export_preflight(
    selection_path: Path | None,
    processed_dir: Path,
) -> PlannerSelectionPreflight:
    freshness = check_remote_main_freshness(selection_path, raise_on_stale=False)
    if freshness.status == "stale_remote_changed":
        sel = load_model_selection(selection_path)
        return PlannerSelectionPreflight(
            effective_model=sel.champion,
            selection_reason="stale_checkout_blocked",
            freshness_status="stale_remote_changed",
            comparable_scores={},
            eligible_models=(sel.champion,),
            excluded_models=(),
            latest_settled_gw=0,
            verified_prefix_end_gw=0,
            fallback_reason="stale_remote_changed",
            confirmed_champion=sel.champion,
        )
    return resolve_weekly_planner_model(
        selection_path,
        processed_dir=processed_dir,
        remote_freshness=freshness,
        sync_evidence=True,
    )


def run_dashboard_export(
    model_name: str | None = None,
    horizon: int = DEFAULT_PLANNING_HORIZON,
    target_gw: int | None = None,
    model_names: list[str] | None = None,
    output_path: Path | None = None,
    config_path: Path | None = None,
    minutes_cascade: bool = True,
    xmins_override: Path | str | None = None,
) -> Path:
    processed_dir = resolve_operational_processed_dir(PROJECT_ROOT)
    if not (processed_dir / "players.parquet").exists():
        raise FileNotFoundError("No processed data found. Run Dashboard Refresh or commands.refresh_data first.")

    preflight = _resolve_export_preflight(config_path, processed_dir)
    names = projection_model_names(model_name, model_names, config_path=config_path)
    if not model_names and preflight.excluded_models:
        excluded_set = set(preflight.excluded_models)
        names = [
            m for m in names if m == preflight.confirmed_champion or m not in excluded_set
        ] or [preflight.confirmed_champion]
    requested_model = (model_name or "").strip()
    explicit_primary = requested_model.lower() not in ("", "default")
    if not explicit_primary:
        if model_names:
            default_model = names[0]
        elif preflight.effective_model in names:
            default_model = preflight.effective_model
        elif preflight.confirmed_champion in names:
            default_model = preflight.confirmed_champion
        else:
            default_model = names[0]
    elif requested_model.lower() == "champion":
        default_model = selection_default_model_name(config_path)
    else:
        default_model = resolve_model_or_champion(requested_model)
    horizon = clamp_planning_horizon(horizon)
    target_start = target_gw if target_gw is not None else resolve_default_target_gw(processed_dir)
    feature_start = target_start

    remaining_horizon = SEASON_END_GW - feature_start + 1
    logger.info(
        f"Generating projections GW{feature_start}–{SEASON_END_GW}; "
        f"Planning Horizon {horizon} from GW{target_start}"
    )
    df_feat = build_features(
        processed_dir,
        feature_start,
        horizon=remaining_horizon,
        history_before_gw=SEASON_END_GW + 1,
        immediate_next_gw=target_start,
    )

    model_preds: Dict[str, pd.DataFrame] = {}
    fit_history = load_fit_history(processed_dir, feature_start)

    df_feat_override: pd.DataFrame | None = None
    seed_dir: Path | None = None
    shield_start = target_start
    shield_horizon = max(1, SEASON_END_GW - shield_start + 1)

    if xmins_override is not None:
        override_path = Path(xmins_override)
        if not override_path.is_absolute():
            override_path = PROJECT_ROOT / override_path
        override_map = load_xmins_override(override_path, list(range(feature_start, SEASON_END_GW + 1)))
        df_feat_override = attach_external_xmins(df_feat, override_map)
        minutes_cascade_meta: dict[str, Any] = {
            "mode": "external_override",
            "profile": "custom_override",
            "source": override_path.name,
        }
    elif minutes_cascade:
        seed_dir = _archive_processed_dir(processed_dir, None)
        minutes_cascade_meta = {
            "mode": "internal_baseline",
            "profile": "SP_Soft_Shield_M1",
            "soft_curve_max_step": SOFT_CURVE_MAX_STEP,
        }
    else:
        minutes_cascade_meta = {
            "mode": "off",
            "profile": "layer1_native",
        }

    for m_name in names:
        logger.info(f"Generating projections using model '{m_name}'...")
        model = get_model(m_name)
        if hasattr(model, "fit") and fit_history is not None:
            model.fit(fit_history)
        if df_feat_override is not None:
            model_preds[m_name] = model.predict(df_feat_override, remaining_horizon)
            continue
        native_preds = model.predict(df_feat, remaining_horizon)
        if not minutes_cascade:
            model_preds[m_name] = native_preds
            continue
        native_mins_map: dict[tuple[int, int], float] = {}
        if not native_preds.empty and {"player_id", "gameweek_id", "projected_minutes"}.issubset(native_preds.columns):
            grouped_native = native_preds.groupby(["player_id", "gameweek_id"], as_index=False)["projected_minutes"].sum()
            native_mins_map = {
                (int(r["player_id"]), int(r["gameweek_id"])): float(r["projected_minutes"])
                for _, r in grouped_native.iterrows()
            }
        cascade_map = build_internal_minutes_baseline(
            processed_dir,
            target_gw=shield_start,
            horizon=shield_horizon,
            native_mins_map=native_mins_map,
            seed_processed_dir=seed_dir,
        )
        model_preds[m_name] = (
            model.predict(attach_external_xmins(df_feat, cascade_map), remaining_horizon)
            if cascade_map
            else native_preds
        )

    live_gws = _live_gameweeks(processed_dir, target_start)
    live_model_preds: Dict[str, pd.DataFrame] = {}
    if live_gws and xmins_override is None:
        live_frames: Dict[str, list[pd.DataFrame]] = {m_name: [] for m_name in names}
        for live_gw in live_gws:
            logger.info(f"Generating causal live-GW projections for GW{live_gw}...")
            df_live_feat = build_features(
                processed_dir,
                live_gw,
                horizon=1,
                history_before_gw=live_gw,
                immediate_next_gw=live_gw,
            )
            live_fit = load_fit_history(processed_dir, live_gw)
            if live_fit is not None and "gameweek_id" in live_fit.columns:
                live_fit = live_fit[live_fit["gameweek_id"] < live_gw]
            for m_name in names:
                live_model = get_model(m_name)
                if hasattr(live_model, "fit") and live_fit is not None:
                    live_model.fit(live_fit)
                live_native = live_model.predict(df_live_feat, 1)
                if not minutes_cascade:
                    live_frames[m_name].append(live_native)
                    continue
                live_mins_map: dict[tuple[int, int], float] = {}
                if not live_native.empty and {"player_id", "gameweek_id", "projected_minutes"}.issubset(live_native.columns):
                    grouped_live_native = live_native.groupby(["player_id", "gameweek_id"], as_index=False)["projected_minutes"].sum()
                    live_mins_map = {
                        (int(r["player_id"]), int(r["gameweek_id"])): float(r["projected_minutes"])
                        for _, r in grouped_live_native.iterrows()
                    }
                live_cascade = build_internal_minutes_baseline(
                    processed_dir,
                    target_gw=live_gw,
                    horizon=1,
                    native_mins_map=live_mins_map,
                    seed_processed_dir=seed_dir,
                )
                live_frames[m_name].append(
                    live_model.predict(attach_external_xmins(df_live_feat, live_cascade), 1)
                    if live_cascade
                    else live_native
                )
        live_model_preds = {
            m_name: pd.concat(frames, ignore_index=True)
            for m_name, frames in live_frames.items()
            if frames
        }

    dataset = build_dashboard_dataset(
        processed_dir,
        model_preds,
        target_start,
        horizon,
        default_model_name=default_model,
        selection_path=config_path,
        preflight_override=preflight,
        minutes_cascade_meta=minutes_cascade_meta,
        live_predictions_df=live_model_preds or None,
    )
    dataset["meta"]["primary_model_explicit"] = explicit_primary or bool(model_names)
    df_players = pd.read_parquet(processed_dir / "players.parquet")
    df_clubs = pd.read_parquet(processed_dir / "clubs.parquet")
    write_solver_projection_csvs(model_preds, df_players, df_clubs, PROJECT_ROOT / "data")

    payload_text = json.dumps(_clean_json_obj(dataset), indent=2)

    def _write_json_text(dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(payload_text, encoding="utf-8")
        logger.info(f"Dashboard data exported successfully to {dest}")

    data_json_path = PROJECT_ROOT / "data" / "dashboard_data.json"
    _write_json_text(data_json_path)

    if output_path is not None:
        if not output_path.is_absolute():
            output_path = PROJECT_ROOT / output_path
        if output_path != data_json_path:
            _write_json_text(output_path)

    return data_json_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Export player projections and stats for dashboard.")
    parser.add_argument("--model", type=str, default=None, help="Primary model name")
    parser.add_argument("--models", type=str, nargs="+", default=None, help="Comparison Slate override (export all named models)")
    parser.add_argument(
        "--horizon",
        type=int,
        default=DEFAULT_PLANNING_HORIZON,
        help="Planning Horizon length (1-10, default 6)",
    )
    parser.add_argument("--target_gw", type=int, help="Target starting gameweek")
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "data" / "dashboard_data.json",
        help="JSON output path",
    )
    parser.add_argument(
        "--xmins_override",
        "--xmins-override",
        type=Path,
        default=None,
        dest="xmins_override",
        help="Optional explicit external xMins CSV override path (disabled by default)",
    )
    parser.add_argument(
        "--no-minutes-cascade",
        action="store_true",
        default=False,
        help="Disable default SP_Soft_Shield_M1 Minutes Cascade and export pure Layer 1 projections",
    )
    args = parser.parse_args()

    run_dashboard_export(
        model_name=args.model,
        horizon=args.horizon,
        target_gw=args.target_gw,
        model_names=args.models,
        output_path=args.output,
        minutes_cascade=not args.no_minutes_cascade,
        xmins_override=args.xmins_override,
    )


if __name__ == "__main__":
    main()



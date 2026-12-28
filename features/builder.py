from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, TypedDict

import pandas as pd

from features.availability_snapshots import resolve_latest_snapshot
from features.contracts import assert_feature_contract
from features.expected_role_prior import (
    BLEND_FULL_APPEARANCES,
    BLEND_START_APPEARANCES,
    LIVE_SEASON,
    minutes_if_appearance,
)
from features.fdr import modified_fdr, official_fdr
from features.matchup_share import apply_matchup_share_overlay
from features.season_archive import heal_operational_official_from_pin

EVENT_RATE_MAP = [
    ("goals_scored", "per90_goals"),
    ("assists", "per90_assists"),
    ("clean_sheets", "per90_clean_sheets"),
    ("goals_conceded", "per90_goals_conceded"),
    ("own_goals", "per90_own_goals"),
    ("penalties_saved", "per90_penalties_saved"),
    ("penalties_missed", "per90_penalties_missed"),
    ("yellow_cards", "per90_yellow_cards"),
    ("red_cards", "per90_red_cards"),
    ("saves", "per90_saves"),
    ("bonus", "per90_bonus"),
    ("defensive_contribution", "per90_defensive_contribution"),
    ("expected_goals", "per90_xg"),
    ("expected_assists", "per90_xa"),
    ("threat", "per90_threat"),
    ("creativity", "per90_creativity"),
    ("total_shots", "per90_shots"),
    ("shots_on_target", "per90_shots_on_target"),
    ("attempts_obox", "per90_attempts_obox"),
    ("total_headed_attempts", "per90_headed_attempts"),
    ("big_chances_scored", "per90_big_chances_scored"),
    ("big_chances_created", "per90_big_chances_created"),
    ("key_passes", "per90_key_passes"),
    ("dribbles", "per90_dribbles"),
    ("open_play_crosses", "per90_open_play_crosses"),
    ("clearances_blocks_interceptions", "per90_cbi"),
    ("tackles", "per90_tackles"),
    ("successful_tackles", "per90_successful_tackles"),
    ("interceptions", "per90_interceptions"),
    ("recoveries", "per90_recoveries"),
    ("fouls_won", "per90_fouls_won"),
    ("fouls", "per90_fouls"),
    ("attempted_passes", "per90_attempted_passes"),
    ("completed_passes", "per90_completed_passes"),
]
RATE_COLS = [rate_col for _, rate_col in EVENT_RATE_MAP]
MIN_PRIOR_MINUTES = 450
MIN_PRIOR_APPEARANCES = 8
PARTICIPATION_STATES = ("dnp", "start", "sub_in")
STATE_RECENCY_DECAY = 0.95
STATE_PRIOR_STRENGTH = 1.0
RATE_PRIOR_STRENGTH = 4.0
# Trailing Start Window (ADR 0035). Set trailing_start_k=0 to disable.
TRAILING_START_WINDOW_K = 3
TRAILING_START_WINDOW_WEIGHT = 0.90
# When Matchup Share unavailable and Club Strength attack/defence are 0:
# scale FDR raw multipliers toward 1.0. 0.0 = neutral ×1.0 (ADR 0037).
FDR_FALLBACK_MULTIPLIER_SHRINK = 0.0


class StateStats(TypedDict):
    counts: dict[str, float]
    minutes_sum: dict[str, float]
    sixty_count: dict[str, float]


def _empty_state_stats() -> StateStats:
    return {
        "counts": dict.fromkeys(PARTICIPATION_STATES, 0.0),
        "minutes_sum": dict.fromkeys(PARTICIPATION_STATES, 0.0),
        "sixty_count": dict.fromkeys(PARTICIPATION_STATES, 0.0),
    }


def _minutes_prior_from_state(stats: StateStats) -> dict[str, object]:
    counts = stats["counts"]
    total = sum(counts.values())
    if total <= 0:
        return {
            "p_start": 1.0 / 3.0,
            "p_sub_in": 1.0 / 3.0,
            "p_dnp": 1.0 / 3.0,
            "xmins_if_start": 80.0,
            "xmins_if_sub_in": 20.0,
            "draft_availability": "eligible",
            "availability_override": "",
        }
    start_n = counts["start"]
    sub_n = counts["sub_in"]
    minutes_sum = stats["minutes_sum"]
    return {
        "p_start": start_n / total,
        "p_sub_in": sub_n / total,
        "p_dnp": counts["dnp"] / total,
        "xmins_if_start": minutes_sum["start"] / start_n if start_n else 80.0,
        "xmins_if_sub_in": minutes_sum["sub_in"] / sub_n if sub_n else 20.0,
        "draft_availability": "eligible",
        "availability_override": "",
    }


def _safe_number(value: object, default: float) -> float:
    return default if value is None or pd.isna(value) else float(value)


def _price_band(now_cost: float) -> int:
    return int(float(now_cost) // 10)


def _evaluation_season_name(processed_dir: Path) -> str | None:
    if processed_dir.name != "processed":
        return None
    parent = processed_dir.parent.name
    return parent if len(parent) == 7 and parent[4:5] == "-" else None


def _archive_root(processed_dir: Path) -> Path | None:
    sibling = processed_dir.parent / "archive"
    if sibling.exists():
        return sibling
    if (processed_dir / "planner_hydration.json").is_file():
        archive = Path(__file__).resolve().parents[1] / "data" / "archive"
        return archive if archive.exists() else None
    if _evaluation_season_name(processed_dir) is not None:
        nested = processed_dir.parent.parent
        return nested if nested.exists() else None
    return None


def _archive_processed_dir(processed_dir: Path, seed_season: str | None) -> Path | None:
    archive_root = _archive_root(processed_dir)
    if archive_root is None:
        return None

    if seed_season:
        candidate = archive_root / seed_season / "processed"
        return (
            candidate
            if (candidate / "player_performances.parquet").exists()
            and (candidate / "players.parquet").exists()
            else None
        )

    excluded = {LIVE_SEASON}
    evaluation_season = _evaluation_season_name(processed_dir)
    if evaluation_season:
        excluded.add(evaluation_season)
    candidates = [
        season_dir / "processed"
        for season_dir in archive_root.iterdir()
        if season_dir.name not in excluded
        and (season_dir / "processed" / "player_performances.parquet").exists()
        and (season_dir / "processed" / "players.parquet").exists()
    ]
    return sorted(candidates)[-1] if candidates else None


def _load_players(processed_dir: Path) -> pd.DataFrame:
    """Load terminal metadata for non-point-in-time exploratory projections."""
    return pd.read_parquet(processed_dir / "players.parquet")


# players.parquet columns that hold season-end values in an archive; unknowable at a past deadline.
TERMINAL_PLAYER_COLUMNS: tuple[str, ...] = (
    "status", "news", "news_added", "chance_of_playing_next_round", "chance_of_playing_this_round",
    "selected_by_percent", "corners_and_indirect_freekicks_order", "direct_freekicks_order",
    "penalties_order", "total_points", "minutes", "goals_scored", "assists", "clean_sheets",
    "goals_conceded", "own_goals", "penalties_saved", "penalties_missed", "yellow_cards",
    "red_cards", "saves", "bonus", "bps", "influence", "creativity", "threat", "ict_index",
    "starts", "expected_goals", "expected_assists", "expected_goal_involvements",
    "expected_goals_conceded",
)


def point_in_time_players(
    df_players: pd.DataFrame, df_perf: pd.DataFrame, df_fixtures: pd.DataFrame, history_cutoff_gw: int
) -> pd.DataFrame:
    """As-of metadata without a snapshot: price/club from last pre-cutoff row, terminal columns dropped.

    Players with no pre-cutoff row fall back to their first recorded row (GW1 price/club for
    opening-day squads), then to players.parquet.
    """
    out = df_players.drop(columns=[c for c in TERMINAL_PLAYER_COLUMNS if c in df_players.columns])
    if df_perf.empty or "gameweek_id" not in df_perf.columns:
        return out
    rows = _attach_fixture_clubs(df_perf, df_fixtures).sort_values(
        [c for c in ("gameweek_id", "kickoff_time") if c in df_perf.columns], kind="stable"
    )
    before = rows[rows["gameweek_id"] < history_cutoff_gw]
    for source, target in (("price", "now_cost"), ("club_id_at_fixture", "club_id")):
        if source not in rows.columns or target not in out.columns:
            continue
        last = before.dropna(subset=[source]).groupby("player_id")[source].last()
        first = rows.dropna(subset=[source]).groupby("player_id")[source].first()
        value = out["player_id"].map(last).fillna(out["player_id"].map(first)).fillna(out[target])
        out[target] = value.astype(out[target].dtype)
    return out


def _bool_col(series: pd.Series) -> pd.Series:
    if series.dtype == object:
        return series.map(lambda value: value is True or value == 1 or value == "True")
    return series.fillna(False).astype(bool)


def _is_fixture_completed(df_fixtures: pd.DataFrame) -> pd.Series:
    """Return boolean Series indicating if each fixture in df_fixtures has reached full-time."""
    if df_fixtures.empty or "finished" not in df_fixtures.columns:
        return pd.Series(False, index=df_fixtures.index, dtype=bool)
    fin_mask = _bool_col(df_fixtures["finished"])
    if "finished_provisional" in df_fixtures.columns:
        return fin_mask | _bool_col(df_fixtures["finished_provisional"])
    return fin_mask


def completed_performance_rows(df_perf: pd.DataFrame, df_fixtures: pd.DataFrame) -> pd.DataFrame:
    """Drop rows whose Fixture is known unfinished. Unknown fixture ids stay."""
    if (
        df_perf.empty
        or "fixture_id" not in df_perf.columns
        or "id" not in df_fixtures.columns
        or "finished" not in df_fixtures.columns
    ):
        return df_perf
    dedup = df_fixtures.drop_duplicates("id")
    completed_by_id = pd.Series(_is_fixture_completed(dedup).values, index=dedup["id"])
    known_finished = df_perf["fixture_id"].map(completed_by_id)
    return df_perf[known_finished.ne(False)]


_completed_performance_rows = completed_performance_rows


def load_fit_history(processed_dir: Path, fallback_before_gw: int) -> pd.DataFrame | None:
    """Return completed performance rows if fixtures exist, else rows before fallback_before_gw."""
    perf_path = processed_dir / "player_performances.parquet"
    if not perf_path.exists():
        return None
    df_perf = pd.read_parquet(perf_path)
    fix_path = processed_dir / "fixtures.parquet"
    if fix_path.exists():
        return completed_performance_rows(df_perf, pd.read_parquet(fix_path))
    return df_perf[df_perf["gameweek_id"] < fallback_before_gw]


def history_before_target(
    df_perf: pd.DataFrame,
    target_gw: int,
    target_deadline: datetime | str | None,
    require_kickoff_time: bool,
) -> pd.DataFrame:
    """Keep completed performances known before the target deadline."""
    history = df_perf[df_perf["gameweek_id"] < target_gw]
    if target_deadline is None:
        return history
    if "kickoff_time" not in history.columns:
        if require_kickoff_time and not history.empty:
            raise ValueError("Point-in-time evaluation requires kickoff_time for historical performances")
        return history
    deadline = pd.to_datetime(target_deadline, utc=True)
    kickoff_times = pd.to_datetime(history["kickoff_time"], utc=True, errors="coerce")
    if require_kickoff_time and kickoff_times.isna().any():
        raise ValueError("Point-in-time evaluation requires valid historical kickoff_time values")
    return history[kickoff_times.lt(deadline)]


def _finished_fixture_gameweeks(df_fixtures: pd.DataFrame) -> list[int]:
    if df_fixtures.empty or "finished" not in df_fixtures.columns or "gameweek_id" not in df_fixtures.columns:
        return []
    mask = _is_fixture_completed(df_fixtures)
    gameweeks = pd.to_numeric(df_fixtures.loc[mask, "gameweek_id"], errors="coerce").dropna()
    return [int(gw) for gw in gameweeks.unique()]


def resolve_history_cutoff_gw(
    target_gw: int,
    history_before_gw: int | None,
    df_fixtures: pd.DataFrame,
    target_deadline: datetime | str | None,
) -> int:
    """Live Full-Season from GW1 still keeps finished Club Fixtures. Point-in-time stays target_gw."""
    if history_before_gw is not None:
        return history_before_gw
    if target_deadline is not None:
        return target_gw
    finished = _finished_fixture_gameweeks(df_fixtures)
    if not finished:
        return target_gw
    return max(target_gw, max(finished) + 1)


def resolve_operational_processed_dir(project_root: Path) -> Path:
    """Return Operational Dataset dir: heal Official tables from Live Season Pin when they diverge.

    User Squad under `data/processed` is never overwritten. When no pin Official tables exist,
    falls back to live `data/processed` if complete, else the pin path, else `data/processed`.
    """
    processed, _ = heal_operational_official_from_pin(project_root)
    required = ("players.parquet", "player_performances.parquet", "fixtures.parquet")
    if all((processed / name).exists() for name in required):
        return processed
    archive = project_root / "data" / "archive" / LIVE_SEASON / "processed"
    if all((archive / name).exists() for name in required):
        return archive
    return processed


def _club_strength(club_row: pd.Series, preferred: str, fallback: str) -> float:
    value = club_row.get(preferred)
    if value is None or pd.isna(value):
        value = club_row.get(fallback)
    return _safe_number(value, 0.0)


def _fixture_maps(df_fixtures: pd.DataFrame, df_clubs: pd.DataFrame, gameweeks: list[int]) -> pd.DataFrame:
    club_rows = df_clubs.set_index("id") if not df_clubs.empty else pd.DataFrame()
    fixture_maps = []
    for _, fixture in df_fixtures[df_fixtures["gameweek_id"].isin(gameweeks)].iterrows():
        home_id = int(fixture["home_club_id"])
        away_id = int(fixture["away_club_id"])
        home = club_rows.loc[home_id] if home_id in club_rows.index else pd.Series(dtype=float)
        away = club_rows.loc[away_id] if away_id in club_rows.index else pd.Series(dtype=float)
        difficulty_home = modified_fdr(official_fdr(fixture.get("team_h_difficulty")), True)
        difficulty_away = modified_fdr(official_fdr(fixture.get("team_a_difficulty")), False)
        home_attack = _club_strength(home, "strength_attack_home", "strength")
        home_defence = _club_strength(home, "strength_defence_home", "strength")
        away_attack = _club_strength(away, "strength_attack_away", "strength")
        away_defence = _club_strength(away, "strength_defence_away", "strength")

        for club_id, opponent_id, is_home, difficulty, team_attack, team_defence, opponent_attack, opponent_defence in [
            (home_id, away_id, True, difficulty_home, home_attack, home_defence, away_attack, away_defence),
            (away_id, home_id, False, difficulty_away, away_attack, away_defence, home_attack, home_defence),
        ]:
            if team_attack > 0 and opponent_defence > 0:
                attack_multiplier = min(max(team_attack / opponent_defence, 0.4), 1.8)
            else:
                raw_attack = min(max((6.0 - difficulty) / 3.0, 0.4), 1.8)
                attack_multiplier = min(
                    max(1.0 + (raw_attack - 1.0) * FDR_FALLBACK_MULTIPLIER_SHRINK, 0.4),
                    1.8,
                )
            if opponent_attack > 0 and team_defence > 0:
                defence_multiplier = min(max(opponent_attack / team_defence, 0.4), 1.8)
            else:
                raw_defence = min(max(difficulty / 3.0, 0.4), 1.8)
                defence_multiplier = min(
                    max(1.0 + (raw_defence - 1.0) * FDR_FALLBACK_MULTIPLIER_SHRINK, 0.4),
                    1.8,
                )

            fixture_maps.append({
                "club_id": club_id,
                "gameweek_id": int(fixture["gameweek_id"]),
                "fixture_id": int(fixture["id"]),
                "opponent_id": opponent_id,
                "is_home": is_home,
                "difficulty": difficulty,
                "team_attack_strength": team_attack,
                "team_defence_strength": team_defence,
                "opponent_attack_strength": opponent_attack,
                "opponent_defence_strength": opponent_defence,
                "attack_multiplier": attack_multiplier,
                "defence_multiplier": defence_multiplier,
                "kickoff_time": str(fixture.get("kickoff_time") or ""),
            })

    columns = [
        "club_id",
        "gameweek_id",
        "fixture_id",
        "opponent_id",
        "is_home",
        "difficulty",
        "team_attack_strength",
        "team_defence_strength",
        "opponent_attack_strength",
        "opponent_defence_strength",
        "attack_multiplier",
        "defence_multiplier",
        "kickoff_time",
    ]
    return pd.DataFrame(fixture_maps, columns=columns)


def _compute_player_rates(df_perf: pd.DataFrame, player_id: int) -> tuple[dict[str, float], float, float, int]:
    player_hist = df_perf[df_perf["player_id"] == player_id]
    if player_hist.empty:
        rates = {col: (1.45 if col == "per90_goals_conceded" else 0.0) for col in RATE_COLS}
        return (rates, 0.0, 0.0, 0)
    total_minutes = float(player_hist["minutes"].sum())
    appearances = int((player_hist["minutes"] > 0).sum())
    minutes_if_appearance = total_minutes / appearances if appearances else 0.0
    appearance_probability = appearances / len(player_hist)
    rates = {}
    for raw_col, rate_col in EVENT_RATE_MAP:
        if raw_col in player_hist.columns and total_minutes > 0:
            val_sum = float(pd.to_numeric(player_hist[raw_col], errors="coerce").fillna(0.0).sum())
            rates[rate_col] = val_sum / total_minutes * 90.0
        else:
            rates[rate_col] = 1.45 if rate_col == "per90_goals_conceded" else 0.0
    return rates, minutes_if_appearance, appearance_probability, appearances


def _attach_fixture_clubs(df_perf: pd.DataFrame, df_fixtures: pd.DataFrame) -> pd.DataFrame:
    """Infer a player's Club from fixture identity and home/away status."""
    required_perf = {"fixture_id", "was_home"}
    required_fixtures = {"id", "home_club_id", "away_club_id"}
    if not required_perf.issubset(df_perf.columns) or not required_fixtures.issubset(df_fixtures.columns):
        return df_perf.copy()

    fixture_clubs = df_fixtures[list(required_fixtures)].rename(columns={"id": "_fixture_id"})
    enriched = df_perf.merge(fixture_clubs, left_on="fixture_id", right_on="_fixture_id", how="left")
    was_home = enriched["was_home"].fillna(False).astype(bool)
    enriched["club_id_at_fixture"] = enriched["home_club_id"].where(was_home, enriched["away_club_id"])
    return enriched.drop(columns=["_fixture_id", "home_club_id", "away_club_id"])


def _summarize_state_rows(rows: pd.DataFrame, recency_decay: float) -> StateStats:
    """Summarize DNP/start/sub-in outcomes using recency-weighted rows."""
    stats = _empty_state_stats()
    if rows.empty or "minutes" not in rows.columns:
        return stats

    minutes = pd.to_numeric(rows["minutes"], errors="coerce").fillna(0.0)
    starts_source = rows["starts"] if "starts" in rows.columns else pd.Series(0.0, index=rows.index)
    gameweeks_source = (
        rows["gameweek_id"]
        if "gameweek_id" in rows.columns
        else pd.Series(0.0, index=rows.index)
    )
    starts = pd.to_numeric(starts_source, errors="coerce").fillna(0.0)
    gameweeks = pd.to_numeric(gameweeks_source, errors="coerce").fillna(0.0)
    latest_gameweek = float(gameweeks.max())
    weights = recency_decay ** (latest_gameweek - gameweeks)
    states = pd.Series("dnp", index=rows.index)
    states = states.mask((minutes > 0) & (starts > 0), "start")
    states = states.mask((minutes > 0) & (starts <= 0), "sub_in")

    for state in PARTICIPATION_STATES:
        mask = states == state
        state_weights = weights[mask]
        stats["counts"][state] = float(state_weights.sum())
        stats["minutes_sum"][state] = float((minutes[mask] * state_weights).sum())
        stats["sixty_count"][state] = float(weights[mask & (minutes >= 60)].sum())
    return stats


def _player_club_rows(
    df_perf: pd.DataFrame,
    player_id: int,
    club_id: int | None,
) -> pd.DataFrame:
    rows = df_perf[df_perf["player_id"] == player_id]
    if club_id is not None and "club_id_at_fixture" in rows.columns:
        known_clubs = rows["club_id_at_fixture"].notna()
        if known_clubs.any():
            rows = rows[rows["club_id_at_fixture"] == club_id]
    return rows


def _state_stats_for_player(
    df_perf: pd.DataFrame,
    player_id: int,
    club_id: int | None,
    recency_decay: float,
) -> StateStats:
    return _summarize_state_rows(_player_club_rows(df_perf, player_id, club_id), recency_decay)


def _row_participation_state(minutes: float, starts: float) -> str:
    if minutes <= 0:
        return "dnp"
    return "start" if starts > 0 else "sub_in"


def _trailing_start_count(rows: pd.DataFrame) -> int:
    """Count consecutive Starts at the end of current-club Club Fixtures."""
    if rows.empty or "minutes" not in rows.columns:
        return 0
    ordered = rows.sort_values("gameweek_id") if "gameweek_id" in rows.columns else rows
    minutes = pd.to_numeric(ordered["minutes"], errors="coerce").fillna(0.0)
    starts_source = (
        ordered["starts"] if "starts" in ordered.columns else pd.Series(0.0, index=ordered.index)
    )
    starts = pd.to_numeric(starts_source, errors="coerce").fillna(0.0)
    streak = 0
    for minute, start in zip(reversed(minutes.tolist()), reversed(starts.tolist())):
        if _row_participation_state(float(minute), float(start)) == "start":
            streak += 1
        else:
            break
    return streak


def _trailing_start_window_rows(rows: pd.DataFrame, window_k: int) -> pd.DataFrame:
    if window_k < 1 or _trailing_start_count(rows) < window_k:
        return rows.iloc[0:0].copy()
    ordered = rows.sort_values("gameweek_id") if "gameweek_id" in rows.columns else rows
    return ordered.iloc[-window_k:].copy()


def _blend_state_summaries(
    window_summary: dict[str, float],
    full_summary: dict[str, float],
    window_weight: float,
) -> dict[str, float]:
    """Blend window posterior with full-tenure posterior; renormalize state probs."""
    weight = min(1.0, max(0.0, float(window_weight)))
    blended = dict(full_summary)
    for key in ("p_dnp", "p_start", "p_sub_in"):
        blended[key] = weight * float(window_summary[key]) + (1.0 - weight) * float(full_summary[key])
    total = blended["p_dnp"] + blended["p_start"] + blended["p_sub_in"]
    if total > 0:
        for key in ("p_dnp", "p_start", "p_sub_in"):
            blended[key] /= total
    for key in ("xmins_if_start", "xmins_if_sub_in", "p_60_if_start", "p_60_if_sub_in"):
        blended[key] = (
            weight * float(window_summary[key]) + (1.0 - weight) * float(full_summary[key])
        )
    blended["trailing_start_window_active"] = 1.0
    blended["trailing_start_window_weight"] = weight
    return blended


def _apply_trailing_start_window(
    club_rows: pd.DataFrame,
    full_summary: dict[str, float],
    state_prior: StateStats,
    state_prior_strength: float,
    window_k: int,
    window_weight: float,
) -> dict[str, float]:
    """If trailing Starts >= K, blend window-only posterior with full-tenure posterior."""
    if window_k < 1 or window_weight <= 0:
        return full_summary
    window_rows = _trailing_start_window_rows(club_rows, window_k)
    if window_rows.empty:
        return full_summary
    window_state = _summarize_state_rows(window_rows, recency_decay=1.0)
    window_summary = _state_probability_summary(window_state, state_prior, state_prior_strength)
    return _blend_state_summaries(window_summary, full_summary, window_weight)


def _weighted_event_totals(
    rows: pd.DataFrame,
    recency_decay: float,
) -> tuple[float, dict[str, float]]:
    events = {rate_col: 0.0 for _, rate_col in EVENT_RATE_MAP}
    if rows.empty or "minutes" not in rows.columns:
        return 0.0, events
    minutes = pd.to_numeric(rows["minutes"], errors="coerce").fillna(0.0)
    gameweeks_source = (
        rows["gameweek_id"] if "gameweek_id" in rows.columns else pd.Series(0.0, index=rows.index)
    )
    gameweeks = pd.to_numeric(gameweeks_source, errors="coerce").fillna(0.0)
    latest_gameweek = float(gameweeks.max())
    weights = recency_decay ** (latest_gameweek - gameweeks)
    played = minutes > 0
    weighted_minutes = float((minutes[played] * weights[played]).sum())
    for raw_col, rate_col in EVENT_RATE_MAP:
        if raw_col not in rows.columns:
            continue
        values = pd.to_numeric(rows[raw_col], errors="coerce").fillna(0.0)
        events[rate_col] = float((values[played] * weights[played]).sum())
    return weighted_minutes, events


def _shrink_rates(
    prior_rates: dict[str, float],
    weighted_minutes: float,
    weighted_events: dict[str, float],
    prior_strength: float,
) -> dict[str, float]:
    pseudo_minutes = prior_strength * 90.0
    denominator = weighted_minutes + pseudo_minutes
    shrunk: dict[str, float] = {}
    for rate_col in RATE_COLS:
        prior = float(prior_rates.get(rate_col, 1.45 if rate_col == "per90_goals_conceded" else 0.0))
        if denominator <= 0:
            shrunk[rate_col] = prior
            continue
        shrunk[rate_col] = (
            (weighted_events.get(rate_col, 0.0) + prior / 90.0 * pseudo_minutes) / denominator * 90.0
        )
    return shrunk


def _aggregate_state_priors(
    df_perf: pd.DataFrame,
    df_players: pd.DataFrame,
    recency_decay: float,
) -> tuple[dict[tuple[int, int], StateStats], dict[int, StateStats]]:
    """Build Position-Price and Position participation priors."""
    if (
        df_perf.empty
        or "player_id" not in df_perf.columns
        or "position_id" not in df_players.columns
    ):
        return {}, {}

    meta_columns = [column for column in ["id", "position_id", "now_cost", "club_id"] if column in df_players.columns]
    meta = df_players[meta_columns].rename(columns={"id": "player_id"})
    rows = df_perf.merge(meta, on="player_id", how="left")
    if "club_id_at_fixture" in rows.columns and "club_id" in rows.columns:
        known_clubs = rows["club_id_at_fixture"].notna()
        rows = rows[~known_clubs | (rows["club_id_at_fixture"] == rows["club_id"])]
    price_source = (
        rows["now_cost"]
        if "now_cost" in rows.columns
        else pd.Series(0.0, index=rows.index)
    )
    rows["price_band"] = pd.to_numeric(price_source, errors="coerce").fillna(0.0).map(_price_band)

    by_band: dict[tuple[int, int], StateStats] = {}
    by_position: dict[int, StateStats] = {}
    for key, group in rows.groupby(["position_id", "price_band"], dropna=True):
        by_band[(int(key[0]), int(key[1]))] = _summarize_state_rows(group, recency_decay)
    for position_id, group in rows.groupby("position_id", dropna=True):
        by_position[int(position_id)] = _summarize_state_rows(group, recency_decay)
    return by_band, by_position


def _state_probability_summary(
    current: StateStats,
    prior: StateStats,
    prior_strength: float,
) -> dict[str, float]:
    """Combine current observations with a prior and conditional minute means."""
    current_counts = current["counts"]
    prior_counts = prior["counts"]
    prior_total = sum(prior_counts.values())
    prior_probs = (
        {state: prior_counts[state] / prior_total for state in PARTICIPATION_STATES}
        if prior_total > 0
        else dict.fromkeys(PARTICIPATION_STATES, 1.0 / len(PARTICIPATION_STATES))
    )
    posterior_counts = {
        state: current_counts[state] + prior_strength * prior_probs[state]
        for state in PARTICIPATION_STATES
    }
    posterior_total = sum(posterior_counts.values())
    summary = {
        f"p_{state}": posterior_counts[state] / posterior_total
        for state in PARTICIPATION_STATES
    }
    for state in ("start", "sub_in"):
        prior_count = prior_counts[state]
        prior_minutes = (
            prior["minutes_sum"][state] / prior_count
            if prior_count > 0
            else (78.0 if state == "start" else 18.0)
        )
        denominator = current_counts[state] + prior_strength * prior_probs[state]
        current_minutes = (
            current["minutes_sum"][state] / current_counts[state]
            if current_counts[state] > 0
            else prior_minutes
        )
        summary[f"xmins_if_{state}"] = (
            (
                current_minutes * current_counts[state]
                + prior_minutes * prior_strength * prior_probs[state]
            )
            / denominator
            if denominator > 0
            else prior_minutes
        )
        prior_sixty = (
            prior["sixty_count"][state] / prior_count
            if prior_count > 0
            else (1.0 if state == "start" else 0.0)
        )
        current_sixty = (
            current["sixty_count"][state] / current_counts[state]
            if current_counts[state] > 0
            else prior_sixty
        )
        summary[f"p_60_if_{state}"] = (
            (
                current_sixty * current_counts[state]
                + prior_sixty * prior_strength * prior_probs[state]
            )
            / denominator
            if denominator > 0
            else prior_sixty
        )
    summary["state_observation_weight"] = sum(current_counts.values())
    for state in PARTICIPATION_STATES:
        summary[f"{state}_observation_weight"] = current_counts[state]
    return summary


def _compute_position_price_priors(df_perf: pd.DataFrame, df_players: pd.DataFrame) -> tuple[dict[tuple[int, int], dict], dict[int, dict]]:
    if df_perf.empty:
        return {}, {}
    perf = df_perf.copy()
    meta = df_players[["id", "position_id", "now_cost"]].rename(columns={"id": "player_id"})
    perf = perf.merge(meta, on="player_id", how="left")
    perf = perf.dropna(subset=["position_id", "now_cost"])
    if perf.empty:
        return {}, {}
    perf["price_band"] = perf["now_cost"].map(_price_band)

    priors_by_band: dict[tuple[int, int], dict] = {}
    priors_by_position: dict[int, dict] = {}

    for (position_id, band), grp in perf.groupby(["position_id", "price_band"]):
        total_minutes = float(grp["minutes"].sum())
        appearances = int((grp["minutes"] > 0).sum())
        rates = {}
        for raw_col, rate_col in EVENT_RATE_MAP:
            if raw_col in grp.columns and total_minutes > 0:
                val_sum = float(pd.to_numeric(grp[raw_col], errors="coerce").fillna(0.0).sum())
                rates[rate_col] = val_sum / total_minutes * 90.0
            else:
                rates[rate_col] = 0.0
        priors_by_band[(int(position_id), int(band))] = {
            "minutes_if_appearance": total_minutes / appearances if appearances else 0.0,
            "appearance_probability": appearances / len(grp) if len(grp) else 0.0,
            "rates": rates,
        }

    for position_id, grp in perf.groupby("position_id"):
        total_minutes = float(grp["minutes"].sum())
        appearances = int((grp["minutes"] > 0).sum())
        rates = {}
        for raw_col, rate_col in EVENT_RATE_MAP:
            if raw_col in grp.columns and total_minutes > 0:
                val_sum = float(pd.to_numeric(grp[raw_col], errors="coerce").fillna(0.0).sum())
                rates[rate_col] = val_sum / total_minutes * 90.0
            else:
                rates[rate_col] = 0.0
        priors_by_position[int(position_id)] = {
            "minutes_if_appearance": total_minutes / appearances if appearances else 0.0,
            "appearance_probability": appearances / len(grp) if len(grp) else 0.0,
            "rates": rates,
        }
    return priors_by_band, priors_by_position


def load_xmins_override(
    csv_path: Path | str,
    planning_gws: list[int],
) -> dict[tuple[int, int], float] | dict[tuple[int, int, int], float]:
    """Parse external xMins CSV into `(player_id, gw)` or fixture-grained `(player_id, gw, fixture_id)` map."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"xMins override file not found: {path}")
    df = pd.read_csv(path)
    if {"gameweek_id", "fixture_id"}.issubset(df.columns):
        id_col = "player_id" if "player_id" in df.columns else ("ID" if "ID" in df.columns else "id")
        val_col = next((c for c in ("xmins", "external_xmins", "xMins", "minutes") if c in df.columns), None)
        if id_col not in df.columns or val_col is None:
            raise ValueError(f"Fixture-grained xMins override CSV missing player/xmins columns: {path}")
        work = df.copy()
        work[id_col] = pd.to_numeric(work[id_col], errors="coerce")
        work["gameweek_id"] = pd.to_numeric(work["gameweek_id"], errors="coerce")
        work["fixture_id"] = pd.to_numeric(work["fixture_id"], errors="coerce")
        work[val_col] = pd.to_numeric(work[val_col], errors="coerce")
        work = work.dropna(subset=[id_col, "gameweek_id", "fixture_id", val_col])
        gw_set = {int(gw) for gw in planning_gws}
        out_fix: dict[tuple[int, int, int], float] = {}
        for pid_raw, gw_raw, fid_raw, val in zip(
            work[id_col], work["gameweek_id"], work["fixture_id"], work[val_col], strict=True
        ):
            pid, gw, fid = int(pid_raw), int(gw_raw), int(fid_raw)
            if fid <= 0:
                raise ValueError(f"Fixture-grained override requires positive fixture_id, got {fid} in {path}")
            key = (pid, gw, fid)
            if key in out_fix:
                raise ValueError(f"Duplicate fixture-grained override key {key} in {path}")
            if gw in gw_set:
                out_fix[key] = float(val)
        return out_fix

    id_col = "ID" if "ID" in df.columns else ("id" if "id" in df.columns else "player_id")
    if id_col not in df.columns:
        raise ValueError(f"xMins override CSV missing 'ID' column: {path}")
    df[id_col] = pd.to_numeric(df[id_col], errors="coerce")
    valid_df = df.dropna(subset=[id_col])
    out: dict[tuple[int, int], float] = {}
    for gw in planning_gws:
        cols = [f"{gw}_xMins", f"{gw}_xmins", f"{gw}_mins", f"{gw}_Mins"]
        matching = [c for c in cols if c in valid_df.columns]
        if not matching:
            continue
        col = matching[0]
        vals = pd.to_numeric(valid_df[col], errors="coerce")
        for pid, val in zip(valid_df[id_col].astype(int), vals):
            if pd.notna(val):
                out[(pid, int(gw))] = float(val)
    return out


def attach_external_xmins(
    df_feat: pd.DataFrame,
    xmins_map: Mapping[Any, float],
) -> pd.DataFrame:
    """Attach sparse `(player_id, gw)` or `(player_id, gw, fixture_id)` overrides onto a copy of `df_feat`."""
    out = df_feat.copy()
    if out.empty or not xmins_map or not {"player_id", "gameweek_id"}.issubset(out.columns):
        return out
    fix_ids = (
        out["fixture_id"].fillna(-1).astype(int)
        if "fixture_id" in out.columns
        else pd.Series(0, index=out.index, dtype=int)
    )
    valid_fix = fix_ids >= 0
    fix_counts = pd.Series(1, index=out.index, dtype=int)
    if valid_fix.any():
        fix_counts.loc[valid_fix] = (
            out.assign(_fid=fix_ids)[valid_fix]
            .groupby(["player_id", "gameweek_id"])["_fid"]
            .transform("count")
            .astype(int)
        )
    ext_vals: list[float] = []
    for pid, gw, fid, n_fix in zip(
        out["player_id"].astype(int),
        out["gameweek_id"].astype(int),
        fix_ids,
        fix_counts,
        strict=True,
    ):
        if fid >= 0 and (pid, gw, fid) in xmins_map:
            val = xmins_map.get((pid, gw, fid))
            if val is None or pd.isna(val):
                ext_vals.append(float("nan"))
            else:
                ext_vals.append(min(90.0, max(0.0, float(val))))
            continue
        val = xmins_map.get((pid, gw))
        if val is None or pd.isna(val):
            ext_vals.append(float("nan"))
        elif fid < 0:
            ext_vals.append(0.0)
        else:
            ext_vals.append(min(90.0, max(0.0, float(val) / max(1, int(n_fix)))))
    out["external_xmins"] = ext_vals
    return out


def build_features(
    processed_dir: Path,
    target_gw: int,
    horizon: int = 1,
    seed_season: str | None = None,
    seed_processed_dir: Path | None = None,
    use_archive_seed: bool = True,
    as_of_gw: int | None = None,
    blend_start_appearances: int = BLEND_START_APPEARANCES,
    blend_full_appearances: int = BLEND_FULL_APPEARANCES,
    availability_overrides: Path | None = None,
    xmins_override: Path | str | None = None,
    availability_snapshot_root: Path | None = None,
    season: str | None = None,
    expected_role_season: str | None = None,
    expected_role_table: Path | None = None,
    minutes_prior_source: Literal["expected_role", "seed_state"] = "seed_state",
    target_deadline: datetime | str | None = None,
    history_before_gw: int | None = None,
    state_recency_decay: float = STATE_RECENCY_DECAY,
    state_prior_strength: float = STATE_PRIOR_STRENGTH,
    trailing_start_k: int = TRAILING_START_WINDOW_K,
    trailing_start_weight: float = TRAILING_START_WINDOW_WEIGHT,
    require_availability_snapshot: bool = False,
    apply_matchup_share: bool = True,
    matchup_shrink_att: float | None = None,
    matchup_shrink_def: float | None = None,
    matchup_attack_scale: str = "none",
    immediate_next_gw: int | None = None,
) -> pd.DataFrame:

    """
    Compiles a FeatureContract DataFrame for a target gameweek.
    
    Contains historical rolling stats and upcoming fixture metadata.
    """
    if horizon < 1:
        raise ValueError("horizon must be at least 1")
    if blend_start_appearances < 0:
        raise ValueError("blend_start_appearances must be non-negative")
    if blend_full_appearances <= blend_start_appearances:
        raise ValueError("blend_full_appearances must be greater than blend_start_appearances")
    if not 0 < state_recency_decay <= 1:
        raise ValueError("state_recency_decay must be greater than 0 and at most 1")
    if history_before_gw is not None and history_before_gw < 1:
        raise ValueError("history_before_gw must be at least 1")
    if state_prior_strength < 0:
        raise ValueError("state_prior_strength must be non-negative")
    if trailing_start_k < 0:
        raise ValueError("trailing_start_k must be non-negative")
    if not 0.0 <= trailing_start_weight <= 1.0:
        raise ValueError("trailing_start_weight must be between 0 and 1")
    if minutes_prior_source not in {"expected_role", "seed_state"}:
        raise ValueError("minutes_prior_source must be expected_role or seed_state")

    # 1. Load Parquet tables, preferring a complete immutable snapshot package.
    snapshot = (
        resolve_latest_snapshot(
            availability_snapshot_root,
            season,
            target_gw,
            target_deadline,
        )
        if availability_snapshot_root is not None and season and target_deadline is not None
        else None
    )
    if require_availability_snapshot and snapshot is None:
        raise ValueError(
            f"Missing immutable availability snapshot for GW{target_gw}; "
            "point-in-time evaluation cannot use terminal metadata"
        )
    if snapshot is None:
        df_players = _load_players(processed_dir)
        has_point_in_time_snapshot = False
        df_fixtures = pd.read_parquet(processed_dir / "fixtures.parquet")
        df_clubs = pd.read_parquet(processed_dir / "clubs.parquet")
        snapshot_id = None
    else:
        df_players = snapshot["players"]
        df_fixtures = snapshot["fixtures"]
        df_clubs = snapshot["clubs"]
        has_point_in_time_snapshot = True
        snapshot_id = str(snapshot["metadata"]["snapshot_id"])
    
    perf_path = processed_dir / "player_performances.parquet"
    if perf_path.exists():
        df_perf = pd.read_parquet(perf_path)
    else:
        df_perf = pd.DataFrame(columns=["player_id", "gameweek_id", "total_points", "minutes"])

    df_players = df_players.rename(columns={"id": "player_id"})
    gameweeks = list(range(target_gw, target_gw + horizon))
    
    # 2. Current-season Club Fixtures known now (not "before GW1" when Full-Season starts at 1).
    history_cutoff = resolve_history_cutoff_gw(
        target_gw, history_before_gw if history_before_gw is not None else as_of_gw, df_fixtures, target_deadline
    )
    df_hist = history_before_target(
        df_perf,
        history_cutoff,
        target_deadline,
        require_availability_snapshot,
    )
    df_hist = _completed_performance_rows(df_hist, df_fixtures)
    if as_of_gw is not None and not has_point_in_time_snapshot:
        df_players = point_in_time_players(df_players, df_perf, df_fixtures, history_cutoff)

    # Simple rolling GW averages
    rolling_stats = []
    for pid in df_players["player_id"].unique():
        p_hist = df_hist[df_hist["player_id"] == pid].sort_values("gameweek_id", ascending=False)
        if len(p_hist) > 0:
            avg_pts_3gw = p_hist.head(3)["total_points"].mean()
            avg_mins_3gw = p_hist.head(3)["minutes"].mean()
        else:
            avg_pts_3gw = 0.0
            avg_mins_3gw = 0.0
        rolling_stats.append({
            "player_id": pid,
            "avg_points_3gw": float(avg_pts_3gw),
            "avg_mins_3gw": float(avg_mins_3gw)
        })
    df_rolling = pd.DataFrame(rolling_stats)
    df_hist_context = _attach_fixture_clubs(df_hist, df_fixtures)

    # 3. Prior-season seed + Position-Price fallback + current-season blend.
    # ponytail: if archive data exists, use it as the seed source. If missing
    # (tests/sandbox), fallback to current-season pre-target history.
    archive_processed = seed_processed_dir or (
        _archive_processed_dir(processed_dir, seed_season) if use_archive_seed else None
    )
    if seed_processed_dir is not None and not (
        (seed_processed_dir / "player_performances.parquet").exists()
        and (seed_processed_dir / "players.parquet").exists()
    ):
        raise FileNotFoundError(f"Prior-season archive not found: {seed_processed_dir}")
    if seed_season and archive_processed is None:
        raise FileNotFoundError(f"Prior-season archive not found: {seed_season}")
    if archive_processed is not None:
        df_seed_perf = pd.read_parquet(archive_processed / "player_performances.parquet")
        df_seed_players = pd.read_parquet(archive_processed / "players.parquet")
        seed_fixtures_path = archive_processed / "fixtures.parquet"
        df_seed_fixtures = (
            pd.read_parquet(seed_fixtures_path)
            if seed_fixtures_path.exists()
            else df_fixtures
        )
    else:
        df_seed_perf = df_hist.copy()
        df_seed_players = df_players.rename(columns={"player_id": "id"}).copy()
        df_seed_fixtures = df_fixtures
    df_seed_perf = _completed_performance_rows(df_seed_perf, df_seed_fixtures)
    df_seed_perf_context = _attach_fixture_clubs(df_seed_perf, df_seed_fixtures)
    this_season_evidence = not df_hist.empty
    current_players_for_priors = df_players.rename(columns={"player_id": "id"})
    if this_season_evidence:
        rate_prior_perf = df_hist
        rate_prior_players = current_players_for_priors
        state_prior_perf = df_hist_context
        state_prior_players = current_players_for_priors
    else:
        rate_prior_perf = df_seed_perf
        rate_prior_players = df_seed_players
        state_prior_perf = df_seed_perf_context
        state_prior_players = df_seed_players
    priors_by_band, priors_by_position = _compute_position_price_priors(
        rate_prior_perf, rate_prior_players
    )
    state_priors_by_band, state_priors_by_position = _aggregate_state_priors(
        state_prior_perf,
        state_prior_players,
        state_recency_decay,
    )
    # Build mapping from player code / name to seed player id
    # ponytail: FPL element IDs change between seasons; permanent `code` preserves identity.
    # Name fallback omits position_id to handle players whose position changed between seasons (e.g. MID -> FWD).
    code_to_seed_id = {}
    if "code" in df_seed_players.columns:
        code_to_seed_id = df_seed_players.set_index("code")["id"].to_dict()

    name_to_seed_id = {}
    if "first_name" in df_seed_players.columns and "second_name" in df_seed_players.columns:
        dedup_players = df_seed_players.drop_duplicates(subset=["first_name", "second_name"])
        name_to_seed_id = dedup_players.set_index(["first_name", "second_name"])["id"].to_dict()
    seed_club_by_id = (
        df_seed_players.set_index("id")["club_id"].to_dict()
        if {"id", "club_id"}.issubset(df_seed_players.columns)
        else {}
    )

    seed_rows = []
    for _, player_row in df_players.iterrows():
        pid = int(player_row["player_id"])
        position_id = int(player_row["position_id"])
        band = _price_band(player_row.get("now_cost", 0))

        code = player_row.get("code")
        seed_pid = code_to_seed_id.get(code) if code is not None else None
        if seed_pid is None:
            fn = player_row.get("first_name")
            sn = player_row.get("second_name")
            if fn and sn:
                seed_pid = name_to_seed_id.get((fn, sn))
        if seed_pid is not None:
            prior_rates, prior_minutes_if_appearance, _, prior_appearances = _compute_player_rates(
                df_seed_perf,
                seed_pid,
            )
        else:
            prior_rates, prior_minutes_if_appearance, _, prior_appearances = (
                {col: 0.0 for col in RATE_COLS},
                0.0,
                0.0,
                0,
            )
        has_player_prior = (
            prior_minutes_if_appearance > 0
            and prior_appearances >= MIN_PRIOR_APPEARANCES
            and prior_minutes_if_appearance * prior_appearances >= MIN_PRIOR_MINUTES
        )

        band_prior = priors_by_band.get((position_id, band))
        pos_prior = priors_by_position.get(position_id)
        fallback_prior = band_prior or pos_prior

        if (not this_season_evidence) and has_player_prior:
            base_rates = prior_rates
            seed_source = "player_prior"
        elif fallback_prior is not None:
            base_rates = fallback_prior["rates"]
            seed_source = "position_price_prior"
        else:
            base_rates = {col: 0.0 for col in RATE_COLS}
            seed_source = "none"

        _, _, _, current_appearances = _compute_player_rates(
            df_hist,
            pid,
        )
        current_state = _state_stats_for_player(
            df_hist_context,
            pid,
            int(player_row["club_id"]) if pd.notna(player_row.get("club_id")) else None,
            state_recency_decay,
        )
        prior_club_id = int(seed_club_by_id[seed_pid]) if seed_pid in seed_club_by_id else None
        prior_state = (
            _state_stats_for_player(
                df_seed_perf_context,
                seed_pid,
                prior_club_id,
                state_recency_decay,
            )
            if seed_pid is not None
            else _empty_state_stats()
        )
        prior_state_total = sum(prior_state["counts"].values())
        prior_fixture_n = (
            0
            if seed_pid is None
            else len(_player_club_rows(df_seed_perf_context, seed_pid, prior_club_id))
        )
        state_prior = (
            prior_state
            if (not this_season_evidence) and prior_fixture_n >= MIN_PRIOR_APPEARANCES
            else state_priors_by_band.get((position_id, band))
            or state_priors_by_position.get(position_id)
            or _empty_state_stats()
        )
        state_summary = _state_probability_summary(
            current_state,
            state_prior,
            state_prior_strength,
        )
        club_rows = _player_club_rows(
            df_hist_context,
            pid,
            int(player_row["club_id"]) if pd.notna(player_row.get("club_id")) else None,
        )
        state_summary = _apply_trailing_start_window(
            club_rows,
            state_summary,
            state_prior,
            state_prior_strength,
            trailing_start_k,
            trailing_start_weight,
        )
        minutes_prior = _minutes_prior_from_state(
            prior_state if (not this_season_evidence) and prior_state_total > 0 else state_prior
        )
        p_start = state_summary["p_start"]
        p_sub_in = state_summary["p_sub_in"]
        p_dnp = state_summary["p_dnp"]
        xmins_if_start = state_summary["xmins_if_start"]
        xmins_if_sub_in = state_summary["xmins_if_sub_in"]
        weighted_minutes, weighted_events = _weighted_event_totals(club_rows, state_recency_decay)
        shrunk_rates = _shrink_rates(base_rates, weighted_minutes, weighted_events, RATE_PRIOR_STRENGTH)

        row = {
            "player_id": pid,
            "has_prior_seed": seed_source == "player_prior",
            "has_fallback_prior": seed_source == "position_price_prior",
            "has_seed": seed_source != "none",
            "seed_source": seed_source,
            "n_starts_historical": float(prior_appearances + current_appearances),
            "minutes_if_appearance": minutes_if_appearance(
                p_start, p_sub_in, xmins_if_start, xmins_if_sub_in
            ),
            "appearance_probability": 1.0 - p_dnp,
            "p_dnp": p_dnp,
            "p_start": p_start,
            "p_sub_in": p_sub_in,
            "xmins_if_start": xmins_if_start,
            "xmins_if_sub_in": xmins_if_sub_in,
            "p_60_if_start": state_summary["p_60_if_start"],
            "p_60_if_sub_in": state_summary["p_60_if_sub_in"],
            "draft_availability": "eligible",
            "availability_override": "",
        }
        row.update(
            {
                key: state_summary[key]
                for key in state_summary
                if key.startswith("state_") or key.endswith("_observation_weight")
            }
        )
        row["p_dnp_prior"] = minutes_prior["p_dnp"]
        row["p_start_prior"] = minutes_prior["p_start"]
        row["p_sub_in_prior"] = minutes_prior["p_sub_in"]
        for rate_col in RATE_COLS:
            row[rate_col] = shrunk_rates[rate_col]
        seed_rows.append(row)
    df_seed = pd.DataFrame(seed_rows)

    df_rolling = df_rolling.merge(df_seed, on="player_id", how="left")
    for rc in RATE_COLS:
        df_rolling[rc] = df_rolling[rc].fillna(1.45 if rc == "per90_goals_conceded" else 0.0)
    df_rolling["avg_mins_3gw"] = df_rolling["minutes_if_appearance"].fillna(0.0)
    df_rolling["has_prior_seed"] = df_rolling["has_prior_seed"].fillna(False)
    df_rolling["n_starts_historical"] = df_rolling["n_starts_historical"].fillna(0.0)
    df_rolling["appearance_probability"] = df_rolling["appearance_probability"].fillna(0.0)
    df_rolling["draft_availability"] = df_rolling["draft_availability"].fillna("eligible")
    df_rolling["availability_override"] = df_rolling["availability_override"].fillna("")
    for state in PARTICIPATION_STATES:
        df_rolling[f"p_{state}"] = df_rolling[f"p_{state}"].fillna(1.0 / len(PARTICIPATION_STATES))
        df_rolling[f"p_{state}_prior"] = df_rolling[f"p_{state}_prior"].fillna(
            df_rolling[f"p_{state}"]
        )
    for column, default in (
        ("xmins_if_start", 78.0),
        ("xmins_if_sub_in", 18.0),
        ("p_60_if_start", 1.0),
        ("p_60_if_sub_in", 0.0),
        ("state_observation_weight", 0.0),
        ("dnp_observation_weight", 0.0),
        ("start_observation_weight", 0.0),
        ("sub_in_observation_weight", 0.0),
    ):
        df_rolling[column] = df_rolling[column].fillna(default)

    # 4. Merge player metadata and expand to one row per player/target gameweek.
    df_players["_feature_key"] = 1
    df_gameweeks = pd.DataFrame({"gameweek_id": gameweeks, "_feature_key": 1})
    df_base = df_players.merge(df_gameweeks, on="_feature_key", how="inner").drop(columns="_feature_key")
    df_feat = df_base.merge(df_rolling, on="player_id", how="left")
    
    # 5. Map strength from clubs
    df_clubs_sub = df_clubs[["id", "strength"]].rename(columns={"id": "club_id", "strength": "team_strength"})
    df_feat = df_feat.merge(df_clubs_sub, on="club_id", how="left")

    # 6. Attach each requested game's fixture rows. Double gameweeks remain
    # separate rows; blank gameweeks receive a sentinel fixture_id.
    df_fmap = _fixture_maps(df_fixtures, df_clubs, gameweeks)
    df_feat = df_feat.merge(df_fmap, on=["club_id", "gameweek_id"], how="left")
    
    # Fill NAs
    df_feat["fixture_id"] = df_feat["fixture_id"].fillna(-1).astype(int)
    df_feat["is_home"] = df_feat["is_home"].fillna(False)
    df_feat["difficulty"] = df_feat["difficulty"].fillna(3.0)
    df_feat["opponent_id"] = df_feat["opponent_id"].fillna(0).astype(int)
    for mult_col in ("attack_multiplier", "defence_multiplier"):
        if mult_col in df_feat.columns:
            df_feat[mult_col] = df_feat[mult_col].fillna(1.0)

    # Matchup Share (this-season club xG) → else Club Strength / neutral from fmap.
    if apply_matchup_share:
        overlay_kwargs: dict[str, Any] = {"attack_scale": matchup_attack_scale}
        if matchup_shrink_att is not None:
            if not 0.0 <= matchup_shrink_att <= 1.0:
                raise ValueError("matchup_shrink_att must be within [0, 1]")
            overlay_kwargs["shrink_att"] = matchup_shrink_att
        if matchup_shrink_def is not None:
            if not 0.0 <= matchup_shrink_def <= 1.0:
                raise ValueError("matchup_shrink_def must be within [0, 1]")
            overlay_kwargs["shrink_def"] = matchup_shrink_def
        df_feat, _matchup_applied = apply_matchup_share_overlay(
            df_feat,
            df_hist_context if "club_id" in df_hist_context.columns else df_hist,
            df_fixtures,
            history_cutoff_gw=history_cutoff,
            **overlay_kwargs,
        )


    # Define chance of playing
    chance_col = "chance_of_playing_next_round"
    if as_of_gw is not None and not has_point_in_time_snapshot:
        # No historical availability snapshot means current mutable injury data
        # cannot be used without look-ahead leakage.
        df_feat["chance_of_playing"] = 100.0
    else:
        api_chance = (
            pd.to_numeric(df_feat[chance_col], errors="coerce")
            if chance_col in df_feat.columns
            else pd.Series(float("nan"), index=df_feat.index)
        )
        df_feat["chance_of_playing"] = api_chance.where(
            api_chance.notna(),
            df_feat["appearance_probability"].fillna(1.0) * 100.0,
        )

    if "status" in df_feat.columns:
        if has_point_in_time_snapshot:
            unavailable_statuses = {"u", "n"}
            df_feat["chance_of_playing"] = df_feat["chance_of_playing"].where(
                ~df_feat["status"].isin(unavailable_statuses), 0.0
            )
        elif as_of_gw is None:
            unavailable_statuses = {"u", "n", "i", "s"}
            df_feat["chance_of_playing"] = df_feat["chance_of_playing"].where(
                ~df_feat["status"].isin(unavailable_statuses), 0.0
            )

    immediate_gw = target_gw if immediate_next_gw is None else immediate_next_gw
    df_feat["is_immediate_next_gw"] = df_feat["gameweek_id"].eq(immediate_gw)
    df_feat["has_availability_snapshot"] = has_point_in_time_snapshot
    df_feat["availability_snapshot_id"] = snapshot_id
    df_feat["xmins_cap"] = float("nan")
    if xmins_override is not None:
        planning_gws = sorted(df_feat["gameweek_id"].unique().tolist())
        xmins_map = load_xmins_override(xmins_override, planning_gws)
        df_feat = attach_external_xmins(df_feat, xmins_map)
    return assert_feature_contract(df_feat)

"""Deterministic, deadline-safe form context for an FPL lineup review."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

import pandas as pd


_PLAYER_METRICS = (
    "total_points", "minutes", "starts", "goals_scored", "assists", "bonus", "saves",
    "defensive_contribution", "expected_goals", "expected_assists",
)


def _read(processed_dir: Path, name: str) -> pd.DataFrame:
    path = processed_dir / f"{name}.parquet"
    return pd.read_parquet(path) if path.exists() else pd.DataFrame()


def _rounded(value: float, digits: int = 2) -> float:
    return round(float(value), digits)


def _player_summary(rows: pd.DataFrame) -> dict[str, Any]:
    result: dict[str, Any] = {"matches": int(len(rows))}
    missing_metrics: list[str] = []
    for metric in _PLAYER_METRICS:
        values = pd.to_numeric(rows[metric], errors="coerce") if metric in rows else pd.Series(dtype=float)
        total = float(values.sum(min_count=1)) if not values.empty else None
        result["points" if metric == "total_points" else metric] = _rounded(total) if total is not None and pd.notna(total) else None
        if metric not in rows or values.empty or values.isna().all():
            missing_metrics.append(metric)
    xg, xa, minutes = result["expected_goals"], result["expected_assists"], result["minutes"]
    result["expected_goal_involvements"] = _rounded(xg + xa) if xg is not None and xa is not None else None
    result["expected_goal_involvements_per_90"] = _rounded((xg + xa) * 90 / minutes, 3) if xg is not None and xa is not None and minutes else None
    result["avg_points"] = _rounded(result["points"] / len(rows)) if len(rows) and result["points"] is not None else None
    result["avg_minutes"] = _rounded(result["minutes"] / len(rows)) if len(rows) and result["minutes"] is not None else None
    result["missing_metrics"] = missing_metrics
    return result


def _team_summary(
    rows: pd.DataFrame,
    club_id: int,
    fixture_xg: Mapping[tuple[int, int], float | None],
    fixture_xg_rows: Mapping[tuple[int, int], tuple[int, int]],
) -> dict[str, Any]:
    if rows.empty:
        return {"matches": 0, "matches_with_scores": 0, "goals_for": 0, "goals_against": 0, "goal_difference": 0, "clean_sheets": 0, "points": 0, "avg_goals_for": None, "avg_goals_against": None, "xg_for": None, "xg_against": None, "avg_xg_for": None, "avg_xg_against": None, "xg_source_matches": 0, "xga_source_matches": 0, "xg_source_players": 0, "xg_missing_player_values": 0, "xga_source_players": 0, "xga_missing_player_values": 0}
    home = rows["home_club_id"].eq(club_id)
    goals_for = rows["team_h_score"].where(home, rows["team_a_score"])
    goals_against = rows["team_a_score"].where(home, rows["team_h_score"])
    gf = pd.to_numeric(goals_for, errors="coerce")
    ga = pd.to_numeric(goals_against, errors="coerce")
    with_scores = gf.notna() & ga.notna()
    gf, ga = gf.loc[with_scores], ga.loc[with_scores]
    points = (gf.gt(ga).astype(int) * 3 + gf.eq(ga).astype(int)).sum()
    own_xg = [fixture_xg.get((int(fid), club_id)) for fid in rows["id"]]
    opp_xg = [fixture_xg.get((int(fid), int(opponent))) for fid, opponent in zip(rows["id"], rows["away_club_id"].where(home, rows["home_club_id"]))]
    known_xg = [v for v in own_xg if v is not None and pd.notna(v)]
    known_xga = [v for v in opp_xg if v is not None and pd.notna(v)]
    own_counts = [fixture_xg_rows.get((int(fid), club_id), (0, 0)) for fid in rows["id"]]
    opp_counts = [fixture_xg_rows.get((int(fid), int(opponent)), (0, 0)) for fid, opponent in zip(rows["id"], rows["away_club_id"].where(home, rows["home_club_id"]))]
    return {
        "matches": len(rows), "matches_with_scores": len(gf),
        "goals_for": int(gf.sum()), "goals_against": int(ga.sum()),
        "goal_difference": int(gf.sum() - ga.sum()),
        "clean_sheets": int(ga.eq(0).sum()), "points": int(points),
        "avg_goals_for": _rounded(float(gf.mean())) if len(gf) else None,
        "avg_goals_against": _rounded(float(ga.mean())) if len(ga) else None,
        "xg_for": _rounded(sum(known_xg)) if known_xg else None,
        "xg_against": _rounded(sum(known_xga)) if known_xga else None,
        "avg_xg_for": _rounded(sum(known_xg) / len(known_xg)) if known_xg else None,
        "avg_xg_against": _rounded(sum(known_xga) / len(known_xga)) if known_xga else None,
        "xg_source_matches": len(known_xg),
        "xga_source_matches": len(known_xga),
        "xg_source_players": sum(count[0] for count in own_counts),
        "xg_missing_player_values": sum(count[1] for count in own_counts),
        "xga_source_players": sum(count[0] for count in opp_counts),
        "xga_missing_player_values": sum(count[1] for count in opp_counts),
    }


def build_form_evidence(
    processed_dir: Path,
    squad_ids: Sequence[int],
    target_gw: int,
    deadline: str,
    current_clubs: Mapping[int, int] | None = None,
) -> dict[str, Any]:
    """Build JSON-safe player/team form from finished fixtures strictly before deadline and target GW.

    Parquet sources are local only. Historical player club membership comes from the latest
    pre-deadline performance row, avoiding terminal player metadata for old targets.
    """
    cutoff = pd.Timestamp(deadline)
    fixtures = _read(Path(processed_dir), "fixtures")
    performances = _read(Path(processed_dir), "player_performances")
    if not fixtures.empty:
        fixtures = fixtures.copy()
        fixtures["kickoff_time"] = pd.to_datetime(fixtures.get("kickoff_time"), utc=True, errors="coerce")
        finished = fixtures.get("finished", pd.Series(False, index=fixtures.index)).fillna(False).astype(bool)
        gameweek = pd.to_numeric(fixtures.get("gameweek_id"), errors="coerce")
        completion_column = next((column for column in ("completed_at", "finished_at", "finished_time") if column in fixtures), None)
        if completion_column:
            completed_by_cutoff = pd.to_datetime(fixtures[completion_column], utc=True, errors="coerce").le(cutoff)
        else:
            # FPL exports have no completion timestamp; use a conservative match-duration proxy.
            completed_by_cutoff = fixtures["kickoff_time"].add(pd.Timedelta(minutes=150)).le(cutoff)
        completed = fixtures.loc[finished & completed_by_cutoff & gameweek.lt(target_gw)].copy()
        # Retain target-GW fixtures that have since finished: review is reconstructed as of cutoff.
        upcoming_mask = gameweek.eq(target_gw) & fixtures["kickoff_time"].ge(cutoff)
        upcoming = fixtures.loc[upcoming_mask].copy()
    else:
        completed = pd.DataFrame()
        upcoming = pd.DataFrame()

    if not performances.empty:
        performances = performances.copy()
        performances["kickoff_time"] = pd.to_datetime(performances.get("kickoff_time"), utc=True, errors="coerce")
        if not fixtures.empty and "fixture_id" in performances and "id" in completed:
            eligible = set(completed["id"].dropna().astype(int))
            played = performances.loc[performances["fixture_id"].isin(eligible)].copy()
        else:
            # An unverified kickoff is not enough to establish a completed pre-deadline appearance.
            played = pd.DataFrame()
        played = played.sort_values(["gameweek_id", "kickoff_time", "fixture_id"], kind="stable")
    else:
        played = pd.DataFrame()

    team_ids: set[int] = set()
    if not completed.empty:
        team_ids.update(pd.to_numeric(completed.get("home_club_id"), errors="coerce").dropna().astype(int))
        team_ids.update(pd.to_numeric(completed.get("away_club_id"), errors="coerce").dropna().astype(int))
    if not played.empty and "club_id" in played:
        team_ids.update(pd.to_numeric(played["club_id"], errors="coerce").dropna().astype(int))

    fixture_xg: dict[tuple[int, int], float | None] = {}
    fixture_xg_rows: dict[tuple[int, int], tuple[int, int]] = {}
    if not played.empty and not completed.empty and "expected_goals" in played:
        fixture_lookup = completed.set_index("id")
        grouped: dict[tuple[int, int], list[float]] = {}
        coverage: dict[tuple[int, int], list[int]] = {}
        for _, perf in played.iterrows():
            fixture_id = perf.get("fixture_id")
            if fixture_id not in fixture_lookup.index or pd.isna(perf.get("was_home")):
                continue
            fixture = fixture_lookup.loc[fixture_id]
            own_id = int(fixture["home_club_id"] if bool(perf["was_home"]) else fixture["away_club_id"])
            # Validate team/opponent orientation against the recorded opponent club.
            expected_opponent = int(fixture["away_club_id"] if bool(perf["was_home"]) else fixture["home_club_id"])
            if pd.notna(perf.get("opponent_club_id")) and int(perf["opponent_club_id"]) != expected_opponent:
                continue
            key = (int(fixture_id), own_id)
            value = pd.to_numeric(pd.Series([perf.get("expected_goals")]), errors="coerce").iloc[0]
            if pd.notna(value):
                grouped.setdefault(key, []).append(float(value))
                coverage.setdefault(key, [0, 0])[0] += 1
            else:
                coverage.setdefault(key, [0, 0])[1] += 1
        fixture_xg = {key: sum(values) for key, values in grouped.items()}
        fixture_xg_rows = {key: (counts[0], counts[1]) for key, counts in coverage.items()}

    teams: dict[str, Any] = {}
    team_forms: dict[int, dict[str, Any]] = {}
    for club_id in sorted(team_ids):
        if completed.empty:
            club_rows = pd.DataFrame()
        else:
            club_rows = completed.loc[completed["home_club_id"].eq(club_id) | completed["away_club_id"].eq(club_id)]
        home_rows = club_rows.loc[club_rows["home_club_id"].eq(club_id)] if not club_rows.empty else club_rows
        away_rows = club_rows.loc[club_rows["away_club_id"].eq(club_id)] if not club_rows.empty else club_rows
        recent_rows = club_rows.sort_values(["gameweek_id", "kickoff_time"], kind="stable").tail(5) if not club_rows.empty else club_rows
        team_forms[club_id] = {"season": _team_summary(club_rows, club_id, fixture_xg, fixture_xg_rows), "home": _team_summary(home_rows, club_id, fixture_xg, fixture_xg_rows),
                               "away": _team_summary(away_rows, club_id, fixture_xg, fixture_xg_rows), "recent": _team_summary(recent_rows, club_id, fixture_xg, fixture_xg_rows)}
        teams[str(club_id)] = team_forms[club_id]

    league_ga = [v["season"]["avg_goals_against"] for v in team_forms.values() if v["season"]["avg_goals_against"] is not None]
    league_avg_ga = sum(league_ga) / len(league_ga) if league_ga else None
    players: dict[str, Any] = {}
    for player_id in dict.fromkeys(int(pid) for pid in squad_ids):
        rows = played.loc[pd.to_numeric(played.get("player_id", pd.Series(dtype=int)), errors="coerce").eq(player_id)] if not played.empty else pd.DataFrame()
        windows: dict[int, dict[str, Any]] = {}
        for window in (3, 5, 8):
            recent_rows = rows.loc[pd.to_numeric(rows["gameweek_id"], errors="coerce").between(max(1, target_gw - window), target_gw - 1)] if not rows.empty else rows
            opponent_rows: list[dict[str, Any]] = []
            for _, appearance in recent_rows.iterrows():
                opponent_id = int(appearance["opponent_club_id"]) if pd.notna(appearance.get("opponent_club_id")) else None
                player_home = bool(appearance["was_home"]) if pd.notna(appearance.get("was_home")) else None
                opponent_venue = ("away" if player_home else "home") if player_home is not None else None
                opp_form = team_forms.get(opponent_id, {}) if opponent_id is not None else {}
                opponent_rows.append({
                    "fixture_id": int(appearance["fixture_id"]), "gameweek_id": int(appearance["gameweek_id"]),
                    "opponent_club_id": opponent_id, "player_venue": "home" if player_home else "away" if player_home is not None else None,
                    "opponent_venue": opponent_venue,
                    "opponent_venue_form": opp_form.get(opponent_venue) if opponent_venue else None,
                })
            window_summary = _player_summary(recent_rows)
            window_summary.update({"from_gw": max(1, target_gw - window), "through_gw": target_gw - 1, "opponents": opponent_rows})
            windows[window] = window_summary
        club_id: int | None = None
        if not rows.empty and "club_id" in rows:
            values = pd.to_numeric(rows["club_id"], errors="coerce").dropna()
            if not values.empty:
                club_id = int(values.iloc[-1])
        elif not rows.empty and "was_home" in rows and "opponent_club_id" in rows:
            # Infer own club from the fixture only when the source carries both sides.
            last = rows.iloc[-1]
            fixture = completed.loc[completed["id"].eq(last.get("fixture_id"))] if not completed.empty else pd.DataFrame()
            if not fixture.empty:
                fr = fixture.iloc[0]
                club_id = int(fr["home_club_id"] if bool(last["was_home"]) else fr["away_club_id"])
        if current_clubs is not None and player_id in current_clubs:
            # Explicit current roster membership takes precedence on a live review.
            club_id = int(current_clubs[player_id])
        next_fixtures: list[dict[str, Any]] = []
        if club_id is not None and not upcoming.empty:
            for _, fixture in upcoming.iterrows():
                home = int(fixture["home_club_id"]) == club_id
                away = int(fixture["away_club_id"]) == club_id
                if not (home or away):
                    continue
                opponent_id = int(fixture["away_club_id"] if home else fixture["home_club_id"])
                opp = team_forms.get(opponent_id, {})
                season_ga = opp.get("season", {}).get("avg_goals_against")
                recent_ga = opp.get("recent", {}).get("avg_goals_against")
                opponent_venue = "away" if home else "home"
                venue_form = opp.get(opponent_venue, _team_summary(pd.DataFrame(), opponent_id, fixture_xg, fixture_xg_rows))
                venue_ga = venue_form["avg_goals_against"]
                next_fixtures.append({
                    "fixture_id": int(fixture["id"]), "opponent_club_id": opponent_id,
                    "venue": "home" if home else "away", "kickoff_time": str(fixture["kickoff_time"]),
                    "opponent_context": {
                        "opponent_season_avg_goals_against": season_ga,
                        "opponent_recent5_avg_goals_against": recent_ga,
                        "opponent_goal_difference": opp.get("season", {}).get("goal_difference"),
                        "opponent_venue": opponent_venue,
                        "venue_form": venue_form,
                        "opponent_defence_ease_index": _rounded(venue_ga / league_avg_ga) if venue_ga is not None and league_avg_ga else None,
                    },
                })
        season_summary = _player_summary(rows)
        missing_data = [] if len(rows) else ["no_completed_player_performances_before_deadline"]
        missing_data.extend(f"missing_{metric}" for metric in season_summary["missing_metrics"])
        players[str(player_id)] = {
            "team_id": club_id, "season": _player_summary(rows), "recent": windows,
            "upcoming": next_fixtures,
            "missing_data": missing_data,
        }

    return {
        "target_gw": int(target_gw), "deadline": cutoff.isoformat(),
        "completion_rule": "finished fixture with completion timestamp by deadline; otherwise kickoff plus 150-minute proxy",
        "completion_time_proxy_limitation": "Sources without a completion timestamp may misclassify abandoned or unusually delayed fixtures.",
        "players": players, "teams": teams,
        "missing_data": [name for name, frame in (("fixtures", fixtures), ("player_performances", performances)) if frame.empty],
    }

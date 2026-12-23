"""Discover selection changes for review without adjusting projected minutes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class ClubFixture:
    fixture_id: int
    gameweek_id: int
    kickoff: str | None
    was_home: bool


def _club_windows(fixtures: pd.DataFrame, gw: int) -> dict[int, list[ClubFixture]]:
    windows: dict[int, list[ClubFixture]] = {}
    if fixtures.empty:
        return windows
    past = fixtures.loc[fixtures["gameweek_id"].lt(gw) & fixtures["finished"].eq(True)].copy()
    past["kickoff"] = pd.to_datetime(past["kickoff_time"], utc=True, errors="coerce", format="mixed")
    ordered = past.sort_values(["kickoff", "id"]).drop_duplicates("id")
    columns = ["id", "gameweek_id", "kickoff", "home_club_id", "away_club_id"]
    for fixture_id, gameweek, time, home_club, away_club in ordered[columns].itertuples(index=False, name=None):
        kickoff = None if pd.isna(time) else time.isoformat()
        for club_id, was_home in ((home_club, True), (away_club, False)):
            windows.setdefault(int(club_id), []).append(
                ClubFixture(int(fixture_id), int(gameweek), kickoff, was_home)
            )
    return {club_id: window[-10:] for club_id, window in windows.items()}


def _start_observations(history: pd.DataFrame) -> dict[tuple[int, int, bool | None], set[int | None]]:
    observations: dict[tuple[int, int, bool | None], set[int | None]] = {}
    if history.empty or "starts" not in history:
        return observations
    has_side = "was_home" in history
    columns = ["player_id", "fixture_id", "starts", "was_home"]
    for player_id, fixture_id, start, home in history.reindex(columns=columns).itertuples(index=False, name=None):
        was_home = bool(home) if pd.notna(home) else None
        if has_side and was_home is None:
            continue
        starts = int(start) if pd.notna(start) and start in (0, 1) else None
        key = (int(player_id), int(fixture_id), was_home)
        observations.setdefault(key, set()).add(starts)
    return observations


def _sustained_signal(starts: list[int], reasons: list[str]) -> str | None:
    earlier_four, latest_six = sum(starts[:4]), sum(starts[4:])
    earlier_six, latest_four = sum(starts[:6]), sum(starts[6:])
    if earlier_four <= 1 and latest_six >= 4:
        reasons.append(f"Starts increased from {earlier_four}/4 to {latest_six}/6.")
        return "sustained_gain"
    if earlier_six >= 4 and latest_four <= 1:
        reasons.append(f"Starts decreased from {earlier_six}/6 to {latest_four}/4.")
        return "sustained_loss"
    reasons.append(
        f"Sustained thresholds unmet. Gain window {earlier_four}/4 to {latest_six}/6. "
        f"Loss window {earlier_six}/6 to {latest_four}/4."
    )
    return None


def _pair_counterparts(rows: list[dict[str, Any]], positions: dict[int, int]) -> None:
    gains = {"sustained_gain", "more_minutes"}
    losses = {"sustained_loss", "fewer_minutes"}
    groups: dict[tuple[int, int], dict[str, list[dict[str, Any]]]] = {}
    for row in rows:
        signal = row["signal"]
        if signal in gains or signal in losses:
            key = (row["club_id"], positions[row["player_id"]])
            group = groups.setdefault(key, {"gain": [], "loss": []})
            group["gain" if signal in gains else "loss"].append(row)

    for group in groups.values():
        for challenger in group["gain"]:
            for incumbent in group["loss"]:
                _record_selection_overlap(challenger, incumbent)

    for row in rows:
        row["counterpart_ids"].sort()
        if row["signal"] and not row["counterpart_ids"]:
            row["reasons"].append("No counterpart met the observed selection overlap criteria.")


def _record_selection_overlap(challenger: dict[str, Any], incumbent: dict[str, Any]) -> None:
    """Pair mutually exclusive selection patterns as hypotheses for review."""
    challenger_games = challenger["fixture_evidence"]
    incumbent_games = incumbent["fixture_evidence"]
    sustained = challenger["signal"] == "sustained_gain" and incumbent["signal"] == "sustained_loss"
    games = list(zip(challenger_games, incumbent_games, strict=True))
    if not sustained:
        games = games[-6:]
    if any(not gain["kickoff_time"] for gain, _ in games):
        return
    if any(gain["started"] == loss["started"] == 1 for gain, loss in games):
        return

    latest_size = 4 if sustained else 2
    earlier = [
        loss["fixture_id"]
        for gain, loss in games[:-latest_size]
        if gain["started"] == 0 and loss["started"] == 1
    ]
    latest = [
        gain["fixture_id"]
        for gain, loss in games[-latest_size:]
        if gain["started"] == 1 and loss["started"] == 0
    ]
    if len(earlier) < 2 or len(latest) < (2 if sustained else 1):
        return

    for player, rival in ((challenger, incumbent), (incumbent, challenger)):
        player["counterpart_ids"].append(rival["player_id"])
        player["assessment"] = "counterpart_fitness_unresolved"
        player["reasons"].append(
            f"Plausible counterpart {rival['player_id']}. Incumbent alone started fixtures {earlier}, "
            f"then challenger alone started fixtures {latest}. Incumbent fitness unresolved."
        )


def discover(
    history: pd.DataFrame, players: pd.DataFrame, gw: int, fixtures: pd.DataFrame, sudden: dict[int, str]
) -> list[dict[str, Any]]:
    """Return one shadow evidence row per Official player, ordered by player ID."""
    windows = _club_windows(fixtures, gw)
    observations = _start_observations(history)
    rows: list[dict[str, Any]] = []
    positions: dict[int, int] = {}
    if players.empty:
        return rows
    roster = players.sort_values("id").drop_duplicates("id")[["id", "club_id", "position_id"]]
    for pid, cid, position_id in roster.itertuples(index=False, name=None):
        player_id, club_id = int(pid), int(cid)
        positions[player_id] = int(position_id)
        window = windows.get(club_id, [])
        evidence: list[dict[str, Any]] = []
        starts: list[int] = []
        unknown: list[int] = []
        for fixture in window:
            observed = observations.get(
                (player_id, fixture.fixture_id, fixture.was_home),
                observations.get((player_id, fixture.fixture_id, None), set()),
            )
            started = next(iter(observed)) if len(observed) == 1 else None
            if started is None:
                unknown.append(fixture.fixture_id)
            else:
                starts.append(started)
            evidence.append(
                {"fixture_id": fixture.fixture_id, "gameweek_id": fixture.gameweek_id,
                 "kickoff_time": fixture.kickoff, "started": started}
            )
        reasons: list[str] = []
        sustained = None
        if len(window) < 10:
            reasons.append(f"Only {len(window)} completed club fixtures before GW{gw}. Sustained screen needs 10.")
        if unknown:
            reasons.append(f"Unknown start records for fixtures {', '.join(map(str, unknown))}.")
        if any(fixture.kickoff is None for fixture in window):
            reasons.append("Missing kickoff time prevents ordering completed club fixtures.")
        elif len(window) == 10 and not unknown:
            sustained = _sustained_signal(starts, reasons)
        alert = sudden.get(player_id)
        if alert:
            reasons.append(f"Existing sudden alert: {alert}.")
        signal = sustained or alert
        rows.append(
            {"player_id": player_id, "club_id": club_id, "signal": signal,
             "reasons": reasons, "counterpart_ids": [], "fixture_evidence": evidence,
             "assessment": "role_change_unresolved" if signal else "no_signal"}
        )
    _pair_counterparts(rows, positions)
    return rows

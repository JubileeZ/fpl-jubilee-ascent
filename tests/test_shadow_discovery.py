"""Synthetic evidence for the Phase 1 discovery thresholds."""

import pandas as pd

from features.shadow_discovery import discover


def club_fixtures() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "id": range(1, 11),
            "gameweek_id": [1, 2, 3, 4, 4, 6, 7, 8, 9, 10],
            "kickoff_time": pd.date_range("2026-08-01", periods=10, tz="UTC"),
            "home_club_id": 1,
            "away_club_id": 2,
            "finished": True,
        }
    )


def performance(player_id: int, starts: list[int]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "player_id": player_id,
            "fixture_id": range(1, len(starts) + 1),
            "starts": starts,
            "was_home": True,
        }
    )


def test_adjacent_club_fixtures_count_blanks_and_doubles() -> None:
    fixtures = club_fixtures()
    players = pd.DataFrame({"id": [7], "club_id": [1], "position_id": [3]})
    history = performance(7, [0, 0, 1, 0, 1, 1, 1, 1, 0, 1])

    row, = discover(history, players, 11, fixtures.iloc[::-1], {})

    assert row["signal"] == "sustained_gain"
    assert [item["fixture_id"] for item in row["fixture_evidence"]] == list(range(1, 11))


def test_discovery_retains_sudden_alert_when_evidence_is_incomplete() -> None:
    fixtures = club_fixtures()
    fixtures.loc[8, "finished"] = False
    fixtures.loc[9, "gameweek_id"] = 11
    players = pd.DataFrame({"id": [7], "club_id": [1], "position_id": [3]})
    history = performance(7, [0, 0, 1, 0, 1, 1, 1, 1, 0, 1]).drop(index=1)

    row, = discover(history, players, 11, fixtures, {7: "more_minutes"})

    assert row["signal"] == "more_minutes"
    assert [item["fixture_id"] for item in row["fixture_evidence"]] == list(range(1, 9))
    assert row["fixture_evidence"][1]["started"] is None
    assert any("Unknown start records for fixtures 2" in reason for reason in row["reasons"])


def test_a_missing_current_club_start_blocks_sustained_discovery() -> None:
    players = pd.DataFrame({"id": [7], "club_id": [1], "position_id": [3]})
    history = performance(7, [0, 0, 1, 0, 1, 1, 1, 1, 0, 1])
    history.loc[1, "was_home"] = False

    row, = discover(history, players, 11, club_fixtures(), {})

    assert row["signal"] is None
    assert row["fixture_evidence"][1]["started"] is None


def test_only_reciprocal_selection_patterns_link_counterparts() -> None:
    fixtures = club_fixtures()
    players = pd.DataFrame({"id": [7, 3, 9], "club_id": [1, 1, 1], "position_id": [3, 3, 3]})
    history = pd.concat(
        [
            performance(7, [0, 0, 0, 0, 0, 0, 1, 1, 1, 1]),
            performance(3, [1, 1, 1, 1, 1, 1, 0, 0, 0, 0]),
            performance(9, [1, 1, 1, 1, 1, 0, 1, 0, 0, 0]),
        ],
        ignore_index=True,
    )

    incumbent, challenger, other = discover(history, players, 11, fixtures, {})

    assert (incumbent["player_id"], incumbent["signal"]) == (3, "sustained_loss")
    assert (challenger["player_id"], challenger["signal"]) == (7, "sustained_gain")
    assert other["signal"] == "sustained_loss"
    assert incumbent["counterpart_ids"] == [7]
    assert challenger["counterpart_ids"] == [3]
    assert other["counterpart_ids"] == []
    assert challenger["assessment"] == "counterpart_fitness_unresolved"

from pathlib import Path

import pandas as pd

from projections.lineup_review_form import build_form_evidence


def test_form_evidence_uses_only_completed_matches_before_deadline(tmp_path: Path) -> None:
    pd.DataFrame(
        [
            {"id": 1, "gameweek_id": 1, "kickoff_time": "2025-08-10T12:00:00Z", "home_club_id": 10, "away_club_id": 20, "finished": True, "team_h_score": 2, "team_a_score": 0},
            {"id": 2, "gameweek_id": 2, "kickoff_time": "2025-08-17T12:00:00Z", "home_club_id": 20, "away_club_id": 10, "finished": True, "team_h_score": 1, "team_a_score": 3},
            {"id": 4, "gameweek_id": 2, "kickoff_time": "2025-08-18T12:00:00Z", "home_club_id": 40, "away_club_id": 30, "finished": True, "team_h_score": 3, "team_a_score": 1},
            # Already finished in today's archive, but still future at the supplied deadline.
            {"id": 3, "gameweek_id": 3, "kickoff_time": "2025-08-24T12:00:00Z", "home_club_id": 10, "away_club_id": 30, "finished": True, "team_h_score": 1, "team_a_score": 0},
        ]
    ).to_parquet(tmp_path / "fixtures.parquet")
    pd.DataFrame(
        [
            {"player_id": 7, "fixture_id": 1, "gameweek_id": 1, "opponent_club_id": 20, "was_home": True, "minutes": 90, "total_points": 6, "expected_goals": 0.4, "expected_assists": 0.1, "goals_scored": 1, "assists": 0, "bonus": 1, "saves": 2, "defensive_contribution": 8},
            {"player_id": 7, "fixture_id": 2, "gameweek_id": 2, "opponent_club_id": 20, "was_home": False, "minutes": 80, "total_points": 10, "expected_goals": 0.6, "expected_assists": 0.2, "goals_scored": 1, "assists": 1, "bonus": 2, "saves": 0, "defensive_contribution": 4},
            # Deliberately poisoned future row: it must not enter any window.
            {"player_id": 7, "fixture_id": 3, "gameweek_id": 3, "opponent_club_id": 30, "was_home": True, "minutes": 90, "total_points": 99, "expected_goals": 20},
        ]
    ).to_parquet(tmp_path / "player_performances.parquet")

    result = build_form_evidence(tmp_path, [7], 3, "2025-08-24T11:00:00Z")

    player = result["players"]["7"]
    assert player["season"]["matches"] == 2
    assert player["season"]["points"] == 16
    assert player["recent"][3]["avg_points"] == 8.0
    assert player["recent"][3]["from_gw"] == 1
    assert len(player["recent"][3]["opponents"]) == 2
    assert player["recent"][3]["opponents"][0]["opponent_venue_form"]["matches"] == 1
    assert player["season"]["goals_scored"] == 2
    assert player["season"]["expected_goal_involvements"] == 1.3
    assert player["season"]["expected_goal_involvements_per_90"] == 0.688
    assert result["teams"]["10"]["season"]["matches"] == 2
    assert result["teams"]["10"]["season"]["goals_for"] == 5
    assert player["upcoming"][0]["venue"] == "home"
    assert player["upcoming"][0]["opponent_context"]["venue_form"]["matches"] == 1
    assert player["upcoming"][0]["opponent_context"]["venue_form"]["goal_difference"] == -2
    assert result["teams"]["10"]["season"]["xg_for"] == 1.0
    assert player["upcoming"][0]["opponent_context"]["opponent_defence_ease_index"] is not None


def test_active_player_without_history_can_use_explicit_live_roster_club(tmp_path: Path) -> None:
    result = build_form_evidence(tmp_path, [9], 16, "2025-12-01T12:00:00Z", current_clubs={9: 10})

    assert result["players"]["9"]["team_id"] == 10
    assert result["players"]["9"]["missing_data"][0] == "no_completed_player_performances_before_deadline"

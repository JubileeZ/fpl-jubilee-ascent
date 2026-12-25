"""Tests for Club & Fixture Matchup Rating builder and snapshot trimming."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from dashboard_site.export_snapshot import projection_snapshot
from projections.club_matchups import build_club_matchup_ratings, summarize_club_horizon


def _synthetic_clubs() -> pd.DataFrame:
    return pd.DataFrame([
        {"id": 1, "name": "Arsenal", "short_name": "ARS"},
        {"id": 2, "name": "Brentford", "short_name": "BRE"},
        {"id": 3, "name": "Wolves", "short_name": "WOL"},
    ])


def _synthetic_fixtures() -> pd.DataFrame:
    return pd.DataFrame([
        # Completed GW1 matches so clubs have distinct home/away xG/xGA history
        {"id": 1, "gameweek_id": 1, "kickoff_time": "2026-08-15T14:00:00Z", "home_club_id": 1, "away_club_id": 2, "finished": True, "team_h_difficulty": 2, "team_a_difficulty": 4},
        {"id": 2, "gameweek_id": 1, "kickoff_time": "2026-08-16T14:00:00Z", "home_club_id": 3, "away_club_id": 1, "finished": True, "team_h_difficulty": 4, "team_a_difficulty": 2},
        # Unfinished GW2: ARS has DGW (vs BRE home + vs WOL away); BRE/WOL have SGW
        {"id": 3, "gameweek_id": 2, "kickoff_time": "2026-08-22T14:00:00Z", "home_club_id": 1, "away_club_id": 2, "finished": False, "team_h_difficulty": 2, "team_a_difficulty": 4},
        {"id": 4, "gameweek_id": 2, "kickoff_time": "2026-08-25T19:00:00Z", "home_club_id": 3, "away_club_id": 1, "finished": False, "team_h_difficulty": 4, "team_a_difficulty": 2},
        # Unfinished GW3: BRE vs WOL only -> ARS has BGW
        {"id": 5, "gameweek_id": 3, "kickoff_time": "2026-08-29T14:00:00Z", "home_club_id": 2, "away_club_id": 3, "finished": False, "team_h_difficulty": 2, "team_a_difficulty": 3},
    ])


def _synthetic_perf() -> pd.DataFrame:
    return pd.DataFrame([
        # Fixture 1: ARS(H) 2.2 xG / 0.8 xGC vs BRE(A) 0.8 xG / 2.2 xGC
        {"player_id": 10, "fixture_id": 1, "gameweek_id": 1, "was_home": True, "minutes": 90, "expected_goals": 2.2, "expected_assists": 1.0, "expected_goals_conceded": 0.8},
        {"player_id": 20, "fixture_id": 1, "gameweek_id": 1, "was_home": False, "minutes": 90, "expected_goals": 0.8, "expected_assists": 0.5, "expected_goals_conceded": 2.2},
        # Fixture 2: WOL(H) 1.0 xG / 1.8 xGC vs ARS(A) 1.8 xG / 1.0 xGC
        {"player_id": 30, "fixture_id": 2, "gameweek_id": 1, "was_home": True, "minutes": 90, "expected_goals": 1.0, "expected_assists": 0.4, "expected_goals_conceded": 1.8},
        {"player_id": 10, "fixture_id": 2, "gameweek_id": 1, "was_home": False, "minutes": 90, "expected_goals": 1.8, "expected_assists": 0.9, "expected_goals_conceded": 1.0},
    ])


def test_build_club_matchup_ratings_head_to_head_and_dgw_bgw() -> None:
    result = build_club_matchup_ratings(
        _synthetic_clubs(),
        _synthetic_fixtures(),
        _synthetic_perf(),
        unfinished_gws=[2, 3],
    )
    assert result["has_xg_history"] is True
    assert result["league_xg"] == pytest.approx(1.45, abs=0.01)
    assert result["league_xgc"] == pytest.approx(1.45, abs=0.01)

    by_club = {c["club"]: c for c in result["clubs"]}
    ars = by_club["ARS"]
    # Shrunk with w = 2 / 10 toward league avg 1.45: 0.2*2.0 + 0.8*1.45 = 1.56, 0.2*0.9 + 0.8*1.45 = 1.34
    assert ars["baseline_xg"] == pytest.approx(1.56, abs=0.01)
    assert ars["baseline_xga"] == pytest.approx(1.34, abs=0.01)

    # GW2 is DGW for ARS: sums exp_xg & net_xgd, averages exp_xga
    gw2 = ars["weeks"]["2"]
    assert gw2["count"] == 2
    assert len(gw2["matches"]) == 2
    m_home, m_away = gw2["matches"]
    assert m_home["label"] == "BRE (H)"
    assert m_away["label"] == "WOL (A)"
    assert gw2["exp_xg"] == pytest.approx(m_home["exp_xg"] + m_away["exp_xg"], abs=0.02)
    assert gw2["net_xgd"] == pytest.approx(m_home["net_xgd"] + m_away["net_xgd"], abs=0.02)
    assert gw2["exp_xga"] == pytest.approx((m_home["exp_xga"] + m_away["exp_xga"]) / 2.0, abs=0.02)
    assert gw2["avg_exp_xg"] == pytest.approx((m_home["exp_xg"] + m_away["exp_xg"]) / 2.0, abs=0.02)
    assert gw2["avg_net_xgd"] == pytest.approx((m_home["net_xgd"] + m_away["net_xgd"]) / 2.0, abs=0.02)

    # Head-to-head: ARS vs BRE(A) beats league avg significantly
    assert m_home["exp_xg"] > m_home["exp_xga"]
    assert m_home["net_xgd"] > 0.0

    # GW3 is BGW for ARS
    gw3 = ars["weeks"]["3"]
    assert gw3["count"] == 0
    assert gw3["matches"] == []
    assert gw3["exp_xg"] is None
    assert gw3["exp_xga"] is None
    assert gw3["net_xgd"] is None
    assert gw3["fdr"] is None

    # Horizon summary
    summary = ars["summary"]
    assert summary["matches_in_horizon"] == 2
    assert summary["bgw_gws"] == [3]
    assert summary["dgw_gws"] == [2]
    assert summary["total_exp_xg"] == pytest.approx(gw2["exp_xg"], abs=0.01)
    assert summary["total_net_xgd"] == pytest.approx(gw2["net_xgd"], abs=0.01)
    assert summary["avg_exp_xga"] == pytest.approx(gw2["exp_xga"], abs=0.01)
    assert summary["avg_fdr"] == pytest.approx(2.0, abs=0.01)


def test_build_club_matchup_ratings_cold_start_fdr_only() -> None:
    result = build_club_matchup_ratings(
        _synthetic_clubs(),
        _synthetic_fixtures(),
        pd.DataFrame(),
        unfinished_gws=[2, 3],
    )
    assert result["has_xg_history"] is False
    assert result["league_xg"] is None
    assert result["league_xgc"] is None

    by_club = {c["club"]: c for c in result["clubs"]}
    ars = by_club["ARS"]
    assert ars["baseline_xg"] is None
    assert ars["baseline_xga"] is None
    gw2 = ars["weeks"]["2"]
    assert gw2["count"] == 2
    assert gw2["exp_xg"] is None
    assert gw2["exp_xga"] is None
    assert gw2["net_xgd"] is None
    assert gw2["fdr"] == pytest.approx(2.0, abs=0.01)  # (2-0.25 + 2+0.25)/2 = 2.0
    assert ars["summary"]["total_net_xgd"] is None
    assert ars["summary"]["avg_fdr"] == pytest.approx(2.0, abs=0.01)


def test_build_club_matchup_ratings_real_2025_26_bgw_dgw() -> None:
    archive_dir = Path("data/archive/2025-26/processed")
    if not archive_dir.exists():
        pytest.skip("2025-26 archive not present")
    clubs = pd.read_parquet(archive_dir / "clubs.parquet")
    fixtures = pd.read_parquet(archive_dir / "fixtures.parquet")
    perf = pd.read_parquet(archive_dir / "player_performances.parquet")

    # GW26, GW33, GW36 have DGWs; GW31, GW34 have BGWs in 2025-26
    target_gws = [26, 31, 33, 34, 36]
    result = build_club_matchup_ratings(clubs, fixtures, perf, unfinished_gws=target_gws)
    assert result["has_xg_history"] is True
    assert len(result["clubs"]) == 20

    all_dgw_cells = [
        cell
        for club in result["clubs"]
        for cell in club["weeks"].values()
        if cell["count"] >= 2
    ]
    all_bgw_cells = [
        cell
        for club in result["clubs"]
        for cell in club["weeks"].values()
        if cell["count"] == 0
    ]
    assert len(all_dgw_cells) > 0
    assert len(all_bgw_cells) > 0
    for dgw in all_dgw_cells:
        assert len(dgw["matches"]) == dgw["count"]
        assert dgw["exp_xg"] == pytest.approx(sum(m["exp_xg"] for m in dgw["matches"]), abs=0.03)
        assert dgw["exp_xga"] == pytest.approx(sum(m["exp_xga"] for m in dgw["matches"]) / dgw["count"], abs=0.03)
        assert dgw["net_xgd"] == pytest.approx(sum(m["net_xgd"] for m in dgw["matches"]), abs=0.03)


def test_projection_snapshot_trims_club_matchups_and_recomputes_summary() -> None:
    matchups = build_club_matchup_ratings(
        _synthetic_clubs(),
        _synthetic_fixtures(),
        _synthetic_perf(),
        unfinished_gws=[2, 3],
    )
    dataset = {
        "meta": {
            "default_model": "test_model",
            "target_gw": 2,
            "unfinished_gameweeks": [2],
            "planning_gw_ids": [2],
            "max_horizon": 1,
            "projection_generated_at": "2026-08-20T00:00:00Z",
            "inputs_updated_at": "2026-08-20T00:00:00Z",
            "global_gameweeks": {},
            "transfer_plan_deadline": None,
        },
        "players": [],
        "club_matchups": matchups,
    }
    snap = projection_snapshot(dataset)
    assert "club_matchups" in snap
    ars = next(c for c in snap["club_matchups"]["clubs"] if c["club"] == "ARS")
    assert list(ars["weeks"].keys()) == ["2"]
    assert ars["summary"] == summarize_club_horizon(ars["weeks"], [2], True)
    assert ars["summary"]["bgw_gws"] == []
    assert ars["summary"]["dgw_gws"] == [2]


def test_past_fixtures_and_attacking_share_with_departed_player() -> None:
    clubs = _synthetic_clubs()
    fixtures = pd.DataFrame([
        {"id": 1, "gameweek_id": 1, "kickoff_time": "2026-08-15T14:00:00Z", "home_club_id": 1, "away_club_id": 2, "finished": True, "team_h_score": 2, "team_a_score": 1, "team_h_difficulty": 2, "team_a_difficulty": 4},
        {"id": 2, "gameweek_id": 2, "kickoff_time": "2026-08-22T14:00:00Z", "home_club_id": 3, "away_club_id": 1, "finished": True, "team_h_score": 1, "team_a_score": 1, "team_h_difficulty": 4, "team_a_difficulty": 2},
        {"id": 3, "gameweek_id": 3, "kickoff_time": "2026-08-29T14:00:00Z", "home_club_id": 1, "away_club_id": 3, "finished": True, "team_h_score": 0, "team_a_score": 1, "team_h_difficulty": 2, "team_a_difficulty": 4},
        {"id": 4, "gameweek_id": 4, "kickoff_time": "2026-09-05T14:00:00Z", "home_club_id": 2, "away_club_id": 1, "finished": True, "team_h_score": 0, "team_a_score": 2, "team_h_difficulty": 4, "team_a_difficulty": 2},
        {"id": 5, "gameweek_id": 5, "kickoff_time": "2026-09-12T14:00:00Z", "home_club_id": 1, "away_club_id": 2, "finished": True, "team_h_score": 3, "team_a_score": 0, "team_h_difficulty": 2, "team_a_difficulty": 4},
        {"id": 6, "gameweek_id": 6, "kickoff_time": "2026-09-19T14:00:00Z", "home_club_id": 3, "away_club_id": 1, "finished": True, "team_h_score": 0, "team_a_score": 1, "team_h_difficulty": 4, "team_a_difficulty": 2},
        {"id": 7, "gameweek_id": 7, "kickoff_time": "2026-09-26T14:00:00Z", "home_club_id": 1, "away_club_id": 3, "finished": True, "team_h_score": 2, "team_a_score": 0, "team_h_difficulty": 2, "team_a_difficulty": 4},
        {"id": 8, "gameweek_id": 8, "kickoff_time": "2026-10-03T14:00:00Z", "home_club_id": 1, "away_club_id": 2, "finished": False, "team_h_difficulty": 2, "team_a_difficulty": 4},
    ])
    perf_rows = []
    # GW1 includes player 99 (later departed ARS) with 1.0 xG / 1.0 xA
    for gw in range(1, 8):
        ars_home = gw in (1, 3, 5, 7)
        perf_rows.append({"player_id": 10, "fixture_id": gw, "gameweek_id": gw, "was_home": ars_home, "minutes": 90, "goals_scored": 1, "assists": 0, "expected_goals": 0.6, "expected_assists": 0.2, "expected_goals_conceded": 0.7})
        perf_rows.append({"player_id": 11, "fixture_id": gw, "gameweek_id": gw, "was_home": ars_home, "minutes": 90, "goals_scored": 0, "assists": 1, "expected_goals": 0.2, "expected_assists": 0.4, "expected_goals_conceded": 0.7})
        perf_rows.append({"player_id": 20, "fixture_id": gw, "gameweek_id": gw, "was_home": not ars_home, "minutes": 90, "goals_scored": 0, "assists": 0, "expected_goals": 0.7, "expected_assists": 0.3, "expected_goals_conceded": 1.0})
    perf_rows.append({"player_id": 99, "fixture_id": 1, "gameweek_id": 1, "was_home": True, "minutes": 90, "goals_scored": 1, "assists": 1, "expected_goals": 1.0, "expected_assists": 1.0, "expected_goals_conceded": 0.7})

    players = pd.DataFrame([
        {"id": 10, "club_id": 1},
        {"id": 11, "club_id": 1},
        {"id": 20, "club_id": 2},
        # player 99 transferred out to club 2
        {"id": 99, "club_id": 2},
    ])

    result = build_club_matchup_ratings(clubs, fixtures, pd.DataFrame(perf_rows), unfinished_gws=[8], df_players=players)
    ars = next(c for c in result["clubs"] if c["club"] == "ARS")

    assert len(ars["past_fixtures"]) == 7
    assert ars["past_fixtures"][0]["result"] == "W"
    assert ars["past_fixtures"][1]["result"] == "D"
    assert ars["past_fixtures"][2]["result"] == "L"
    assert ars["past_fixtures"][0]["goals_for"] == 2
    assert ars["past_fixtures"][0]["goals_against"] == 1

    # Season window includes departed player 99 in true club denominator, omits from current squad rows
    season = ars["attacking_share"]["season"]
    assert season["fixtures_count"] == 7
    assert season["club_xg"] == pytest.approx(7 * 0.8 + 1.0, abs=0.01)
    assert season["club_xa"] == pytest.approx(7 * 0.6 + 1.0, abs=0.01)
    assert season["club_xgi"] == pytest.approx(season["club_xg"] + season["club_xa"], abs=0.01)
    assert [p["player_id"] for p in season["players"]] == [10, 11]
    assert season["players"][0]["xgi_share"] == pytest.approx(100.0 * (7 * 0.8) / season["club_xgi"], abs=0.1)
    assert season["players"][0]["goals"] == 7
    assert season["players"][1]["assists"] == 7

    # Last 6 window covers GW2-GW7 (departed player 99 dropped naturally, shares sum to 100%)
    last6 = ars["attacking_share"]["last_6"]
    assert last6["fixtures_count"] == 6
    assert last6["club_xg"] == pytest.approx(6 * 0.8, abs=0.01)
    assert last6["club_xa"] == pytest.approx(6 * 0.6, abs=0.01)
    assert sum(p["xgi_share"] for p in last6["players"]) == pytest.approx(100.0, abs=0.2)

    # Cold-Start empty state
    cold = build_club_matchup_ratings(clubs, fixtures, pd.DataFrame(), unfinished_gws=[8], df_players=players)
    ars_cold = next(c for c in cold["clubs"] if c["club"] == "ARS")
    assert ars_cold["past_fixtures"] == []
    assert ars_cold["attacking_share"]["season"]["players"] == []
    assert ars_cold["attacking_share"]["last_6"]["players"] == []

    # projection_snapshot preserves past_fixtures and attacking_share
    snap = projection_snapshot({
        "meta": {
            "default_model": "test_model",
            "target_gw": 8,
            "unfinished_gameweeks": [8],
            "planning_gw_ids": [8],
            "max_horizon": 1,
            "projection_generated_at": "2026-10-01T00:00:00Z",
            "inputs_updated_at": "2026-10-01T00:00:00Z",
            "global_gameweeks": {},
            "transfer_plan_deadline": None,
        },
        "players": [],
        "club_matchups": result,
    })
    ars_snap = next(c for c in snap["club_matchups"]["clubs"] if c["club"] == "ARS")
    assert len(ars_snap["past_fixtures"]) == 7
    assert len(ars_snap["attacking_share"]["season"]["players"]) == 2


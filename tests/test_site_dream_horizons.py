import json
from pathlib import Path

import pandas as pd
import pytest

from commands.export_dashboard import build_dashboard_dataset
from dashboard_site.export_snapshot import META_FIELDS, dream_team_horizons, main, projection_snapshot


def test_site_snapshot_exports_projections_without_research_or_methodology(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dataset = tmp_path / "dashboard_data.json"
    meta = {"unfinished_gameweeks": [17], "planning_gw_ids": [17], "max_horizon": 1}
    dataset.write_text(json.dumps({"meta": meta, "players": []}), encoding="utf-8")
    snapshot = tmp_path / "snapshot"
    monkeypatch.setattr("sys.argv", ["export_snapshot", str(dataset), str(snapshot)])

    main()

    assert json.loads((snapshot / "projections.json").read_text(encoding="utf-8"))["dream_team_actual"] is None
    assert not (snapshot / "methodology.json").exists()
    assert not (snapshot / "research.json").exists()
    assert not (snapshot / "research").exists()


def test_actual_dream_team_prioritizes_xi_then_squad_points_then_price(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    players = [
        {"id": i, "pos": pos, "price": 6.0, "start_price": 5.5, "team_id": i % 5, "total_points": -i, "minutes": 90}
        for i, pos in enumerate("GGDDDDDMMMMMFFF", 1)
    ]
    players.extend([
        {**players[2], "id": 16, "price": 29.0, "start_price": 29.0, "total_points": 90},  # Exceeds £100m, legal under uncapped
        {**players[0], "id": 17, "price": 5.0, "start_price": 5.0, "total_points": 30},
        {**players[0], "id": 18, "price": 4.0, "start_price": 4.0, "total_points": 30, "status": "i"},
        {**players[1], "id": 19, "price": 6.0, "start_price": 5.5, "total_points": 15},
        {**players[1], "id": 20, "price": 6.5, "start_price": 5.0, "total_points": 100, "status": "u"},
        {**players[0], "id": 21, "price": 6.5, "start_price": 5.0, "total_points": 101, "purchase_eligible": False, "status": "a"},
        {**players[0], "id": 22, "price": 4.0, "start_price": 4.0, "total_points": 0, "minutes": 0, "status": "u"},  # Departed 0-min fodder
    ])
    dataset = tmp_path / "dashboard_data.json"
    meta = {"unfinished_gameweeks": [], "planning_gw_ids": [], "max_horizon": 0}
    dataset.write_text(json.dumps({"meta": meta, "players": [dict(p, projections={}) for p in players]}), encoding="utf-8")
    snapshot = tmp_path / "snapshot"
    monkeypatch.setattr("sys.argv", ["export_snapshot", str(dataset), str(snapshot), "--projection-only"])
    main()

    exported = json.loads((snapshot / "projections.json").read_text(encoding="utf-8"))
    assert exported["meta"]["dream_team_horizons"] == []
    assert exported["meta"]["dream_team_budgets"] == ["100", "102", "104", "106", "uncapped"]
    result = exported["dream_team_actual"]
    assert result is not None
    assert result["price_basis"] == "start"
    assert result["budget"] == 100.0
    assert result["captain_id"] == 21
    assert result["bench_ids"][0] == 20
    squad = {p["id"]: p for p in players if p["id"] in result["player_ids"]}
    assert len(squad) == 15
    assert len(result["lineup_ids"]) == 11
    assert all(sum(p["team_id"] == club for p in squad.values()) <= 3 for club in range(5))
    assert result["spent"] == round(sum(p["start_price"] for p in squad.values()), 1)
    assert result["current_value"] == round(sum(p["price"] for p in squad.values()), 1)
    assert result["leftover"] == round(100.0 - result["spent"], 1)
    assert result["xi_points"] == 101 + sum(squad[i]["total_points"] for i in result["lineup_ids"])
    assert result["squad_points"] == sum(p["total_points"] for p in squad.values())
    assert {20, 21} <= squad.keys()
    assert not {16, 17, 18, 22} & squad.keys()

    variants = exported["dream_team_actual_variants"]
    assert variants["start"] == result
    assert list(variants["current"].keys()) == ["100", "102", "104", "106", "uncapped"]
    cur_100 = variants["current"]["100"]
    assert cur_100["price_basis"] == "current"
    assert cur_100["budget"] == 100.0
    assert cur_100["leftover"] == round(100.0 - cur_100["spent"], 1)
    assert 16 not in cur_100["player_ids"]
    uncapped = variants["current"]["uncapped"]
    assert uncapped["price_basis"] == "current"
    assert uncapped["budget"] is None
    assert uncapped["leftover"] is None
    assert 16 in uncapped["player_ids"]
    assert uncapped["squad_points"] >= cur_100["squad_points"]


def test_dashboard_and_snapshot_compute_start_price(tmp_path: Path) -> None:
    pd.DataFrame([
        {"id": 1, "club_id": 1, "position_id": 3, "now_cost": 62, "cost_change_start": 2, "minutes": 90},
        {"id": 2, "club_id": 1, "position_id": 4, "now_cost": 55, "cost_change_start": -5, "minutes": 90},
    ]).to_parquet(tmp_path / "players.parquet")
    pd.DataFrame([{"id": 1, "name": "Arsenal", "short_name": "ARS"}]).to_parquet(tmp_path / "clubs.parquet")
    pd.DataFrame([{"id": 1, "gameweek_id": 1, "finished": True, "home_club_id": 1, "away_club_id": 2}]).to_parquet(tmp_path / "fixtures.parquet")
    pd.DataFrame(columns=["player_id", "fixture_id", "gameweek_id", "minutes", "total_points"]).to_parquet(tmp_path / "player_performances.parquet")
    predictions = pd.DataFrame(columns=["player_id", "gameweek_id", "projected_points", "projected_minutes"])
    snapshot = projection_snapshot(build_dashboard_dataset(tmp_path, predictions, target_gw=1, horizon=1))
    assert snapshot["players"][0]["price"] == 6.2
    assert snapshot["players"][0]["start_price"] == 6.0
    assert snapshot["players"][1]["price"] == 5.5
    assert snapshot["players"][1]["start_price"] == 6.0


def test_dashboard_start_price_uses_bootstrap_fallback_and_none_when_absent(tmp_path: Path) -> None:
    processed = tmp_path / "processed"
    processed.mkdir()
    pd.DataFrame([
        {"id": 1, "club_id": 1, "position_id": 3, "now_cost": 73, "minutes": 90},
    ]).to_parquet(processed / "players.parquet")
    pd.DataFrame([{"id": 1, "name": "Arsenal", "short_name": "ARS"}]).to_parquet(processed / "clubs.parquet")
    pd.DataFrame([{"id": 1, "gameweek_id": 1, "finished": True, "home_club_id": 1, "away_club_id": 2}]).to_parquet(processed / "fixtures.parquet")
    pd.DataFrame(columns=["player_id", "fixture_id", "gameweek_id", "minutes", "total_points"]).to_parquet(processed / "player_performances.parquet")
    predictions = pd.DataFrame(columns=["player_id", "gameweek_id", "projected_points", "projected_minutes"])

    missing_snap = projection_snapshot(build_dashboard_dataset(processed, predictions, target_gw=1, horizon=1))
    assert missing_snap["players"][0]["start_price"] is None

    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "bootstrap_static.json").write_text(json.dumps({"elements": [{"id": 1, "cost_change_start": 3}]}), encoding="utf-8")
    fallback_snap = projection_snapshot(build_dashboard_dataset(processed, predictions, target_gw=1, horizon=1))
    assert fallback_snap["players"][0]["start_price"] == 7.0


def test_default_horizon_stops_at_a_gap_but_single_weeks_remain_available() -> None:
    assert dream_team_horizons([17, 18, 19, 21]) == [[17, 19], [17, 17], [18, 18], [19, 19], [21, 21]]
    assert dream_team_horizons([38]) == [[38, 38]]
    assert dream_team_horizons([]) == []


def test_site_exports_only_the_next_ten_gameweeks() -> None:
    meta = dict.fromkeys(META_FIELDS)
    meta.update(unfinished_gameweeks=list(range(14, 39)), planning_gw_ids=list(range(15, 25)),
                max_horizon=19, default_model="champion")
    dataset = {
        "meta": {**meta, "transfer_plan_deadline": "2026-12-21T11:30:00Z"},
        "players": [{
            "id": 1, "status": "d", "chance": 75, "total_points": 88, "apps": 13,
            "actual_starts": 12, "pts_per_90": 6.2, "bonus": 11,
            "actual_goals_conceded": 9, "actual_xgc": 10.4,
            "defcon_hits": 4, "defcon_hit_rate": 30.8, "defcon_per_app": 8.25, "actual_saves": 0,
            "actual_xgi": 5.2, "xgi_per_90": 0.41, "minutes": 1034,
            "recent_history": [{"gameweek_id": 13, "fixture_id": 121, "total_points": 6}],
            "projections": {"gw14": {}, "gw15": {"total_xp": 0, "xmins": 0},
                            "gw16": {"total_xp": 0, "xmins": 0, "projection_available": False},
                            "gw17": {"total_xp": 0, "xmins": 0, "missing_projection_fields": ["total_xp"]},
                            "gw24": {}},
        }],
    }
    snapshot = projection_snapshot(dataset)
    active = snapshot["meta"]
    assert active["unfinished_gameweeks"] == list(range(14, 24))
    assert active["planning_gw_ids"] == list(range(15, 24))
    assert active["transfer_plan_deadline"] == "2026-12-21T11:30:00Z"
    player = snapshot["players"][0]
    assert set(player["weeks"]) == {"14", "15", "16", "17"}
    assert player["weeks"]["15"]["total_xp"] == 0
    assert player["weeks"]["16"]["total_xp"] is None
    assert player["weeks"]["17"]["total_xp"] is None
    assert player["status"] == "d"
    assert player["chance"] == 75
    assert player["total_points"] == 88
    assert player["defcon_hit_rate"] == 30.8
    assert player["defcon_per_app"] == 8.25
    assert player["actual_xgi"] == 5.2
    assert player["xgi_per_90"] == 0.41
    assert player["minutes"] == 1034
    assert player["recent_history"] == [{"gameweek_id": 13, "fixture_id": 121, "total_points": 6}]
    assert active["dream_team_horizons"] == [[14, 23], *[[week, week] for week in range(14, 24)]]


def test_site_snapshot_counts_defensive_contributions_by_completed_appearance(tmp_path: Path) -> None:
    pd.DataFrame([
        {"id": pid, "club_id": 1, "position_id": pos, "now_cost": 45, "minutes": 100}
        for pid, pos in enumerate([2, 3, 1, 4, 4], 1)
    ]).to_parquet(tmp_path / "players.parquet")
    pd.DataFrame([{"id": 1, "name": "Arsenal", "short_name": "ARS"}]).to_parquet(tmp_path / "clubs.parquet")
    pd.DataFrame([
        {"id": fixture, "gameweek_id": 1, "finished": fixture != 3, "home_club_id": 1, "away_club_id": 2}
        for fixture in (1, 2, 3, 4)
    ]).to_parquet(tmp_path / "fixtures.parquet")
    pd.DataFrame([
        {"player_id": pid, "fixture_id": fixture, "gameweek_id": 1, "minutes": minutes,
         "defensive_contribution": actions, "total_points": 2, "was_home": True,
         "goals_scored": 0, "assists": 0, "goals_conceded": 0, "clean_sheets": 0, "saves": 0, "bonus": 0}
        for pid, fixture, minutes, actions in [
            (1, 1, 90, 9), (1, 2, 10, 10), (1, 3, 90, 20), (1, 4, 0, 18),
            (2, 1, 90, 11), (2, 2, 10, 12), (3, 1, 90, 10), (4, 1, 3, 0), (5, 1, 10, None),
        ]
    ]).to_parquet(tmp_path / "player_performances.parquet")
    predictions = pd.DataFrame(columns=["player_id", "gameweek_id", "projected_points", "projected_minutes"])
    snapshot = projection_snapshot(build_dashboard_dataset(tmp_path, predictions, target_gw=1, horizon=1))
    defender, midfielder, goalkeeper, zero, missing = snapshot["players"]
    assert (defender["apps"], defender["defcon_per_app"], defender["defcon_hits"], defender["defcon_hit_rate"]) == (2, 9.5, 1, 50.0)
    assert [fixture["fixture_id"] for fixture in defender["recent_history"]] == [4, 2, 1]
    assert [fixture["fixture_id"] for fixture in defender["fixture_history"]] == [4, 2, 1]
    assert [fixture["xp_minutes"] for fixture in defender["fixture_history"]] == [0, 1, 2]
    assert defender["fixture_history"][1]["xp_defcon"] == 2
    assert defender["fixture_history"][1]["other_points"] == -1
    assert (midfielder["defcon_per_app"], midfielder["defcon_hits"], midfielder["defcon_hit_rate"]) == (11.5, 1, 50.0)
    assert goalkeeper["defcon_per_app"] is None
    assert (zero["defcon_per_app"], zero["defcon_hits"], zero["defcon_hit_rate"]) == (0.0, 0, 0.0)
    assert missing["defcon_per_app"] is None


def test_site_snapshot_drops_live_gameweek_before_target_gw() -> None:
    meta = dict.fromkeys(META_FIELDS)
    meta.update(
        target_gw=15,
        unfinished_gameweeks=list(range(14, 39)),
        planning_gw_ids=list(range(15, 25)),
        max_horizon=19,
        default_model="champion",
    )
    dataset = {
        "meta": meta,
        "players": [{
            "id": 1,
            "projections": {f"gw{gw}": {"total_xp": 5.0, "xmins": 90.0} for gw in range(14, 26)},
        }],
    }
    snapshot = projection_snapshot(dataset)
    active = snapshot["meta"]
    assert active["unfinished_gameweeks"] == list(range(15, 25))
    assert active["planning_gw_ids"] == list(range(15, 25))
    assert active["dream_team_horizons"][0] == [15, 24]
    assert "14" not in snapshot["players"][0]["weeks"]
    assert "15" in snapshot["players"][0]["weeks"]
    assert "24" in snapshot["players"][0]["weeks"]


def test_site_snapshot_falls_back_when_all_unfinished_precede_target_gw() -> None:
    meta = dict.fromkeys(META_FIELDS)
    meta.update(target_gw=39, unfinished_gameweeks=[38], planning_gw_ids=[38], max_horizon=19, default_model="champion")
    dataset = {
        "meta": meta,
        "players": [{"id": 1, "projections": {"gw38": {"total_xp": 4.0, "xmins": 90.0}}}],
    }
    snapshot = projection_snapshot(dataset)
    assert snapshot["meta"]["unfinished_gameweeks"] == [38]
    assert snapshot["meta"]["dream_team_horizons"] == [[38, 38]]

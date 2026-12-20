from dashboard_site.export_snapshot import META_FIELDS, dream_team_horizons, projection_snapshot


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
            "defcon_hits": 4, "defcon_hit_rate": 0.31, "actual_saves": 0,
            "projections": {"gw14": {}, "gw24": {}},
        }],
    }
    snapshot = projection_snapshot(dataset)
    active = snapshot["meta"]
    assert active["unfinished_gameweeks"] == list(range(14, 24))
    assert active["planning_gw_ids"] == list(range(15, 24))
    assert active["transfer_plan_deadline"] == "2026-12-21T11:30:00Z"
    player = snapshot["players"][0]
    assert set(player["weeks"]) == {"14"}
    assert player["status"] == "d"
    assert player["chance"] == 75
    assert player["total_points"] == 88
    assert player["defcon_hit_rate"] == 0.31
    assert active["dream_team_horizons"] == [[14, 23], *[[week, week] for week in range(14, 24)]]

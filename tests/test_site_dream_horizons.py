from dashboard_site.compute_dream_team import valid_horizons
from dashboard_site.export_snapshot import META_FIELDS, projection_snapshot


def test_precompute_covers_every_contiguous_horizon_within_the_limit() -> None:
    assert valid_horizons([17, 18, 19, 21], 2) == [
        (17, 18), (18, 19), (17, 17), (18, 18), (19, 19), (21, 21),
    ]
    assert valid_horizons([], 19) == []


def test_site_exports_only_the_next_ten_gameweeks() -> None:
    meta = dict.fromkeys(META_FIELDS)
    meta.update(unfinished_gameweeks=list(range(14, 39)), planning_gw_ids=list(range(15, 25)),
                max_horizon=19, default_model="champion")
    dataset = {"meta": meta, "players": [{"id": 1, "projections": {"gw14": {}, "gw24": {}}}]}
    snapshot = projection_snapshot(dataset)
    active = snapshot["meta"]
    assert active["unfinished_gameweeks"] == list(range(14, 24))
    assert active["planning_gw_ids"] == list(range(15, 24))
    assert set(snapshot["players"][0]["weeks"]) == {"14"}
    assert len(valid_horizons(active["unfinished_gameweeks"], active["max_horizon"])) == 55

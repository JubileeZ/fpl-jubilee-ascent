from dashboard_site.compute_dream_team import valid_horizons


def test_precompute_covers_every_contiguous_horizon_within_the_limit() -> None:
    assert valid_horizons([17, 18, 19, 21], 2) == [
        (17, 18), (18, 19), (17, 17), (18, 18), (19, 19), (21, 21),
    ]
    assert len(set(valid_horizons(list(range(1, 39)), 19))) == 551
    assert valid_horizons([], 19) == []

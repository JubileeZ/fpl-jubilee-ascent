"""Offline checks for the S-1 dated Shield diagnostic."""

from datetime import date
from importlib import import_module
from pathlib import Path

import pandas as pd
import pytest


def test_dated_shield_bounds_and_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "docs/research/internal-minutes-baseline")
    )
    runner = import_module("continuity_runner")
    players = pd.DataFrame(
        [
            dict(
                id=pid,
                club_id=1,
                position_id=3,
                now_cost=55,
                status="i",
                news="Expected back 5 Aug",
                chance_of_playing_next_round=0.0,
            )
            for pid in (1, 2, 3)
        ]
    )
    # GW7 blank. GW8 double, GW9 native below the preceding per-fixture peak.
    fixtures = pd.DataFrame(
        [
            dict(
                id=fid,
                gameweek_id=week,
                home_club_id=1,
                away_club_id=2,
                kickoff_time=f"2025-08-{fid:02d}T14:00:00Z",
            )
            for fid, week in enumerate((1, 2, 3, 4, 5, 6, 8, 8, 9), start=1)
        ]
    )
    history = pd.DataFrame(
        [
            dict(
                player_id=pid,
                gameweek_id=gw,
                fixture_id=gw,
                starts=int(gw <= starts),
                minutes=80 if gw <= starts else 0,
            )
            for pid, starts in ((1, 0), (2, 3), (3, 2))
            for gw in range(1, 5)
        ]
    )
    native = {
        (pid, gw): (5.0 if pid == 1 else 50.0) * (2 if gw == 8 else 1) for pid in (1, 2, 3) for gw in (5, 6, 8, 9)
    }
    native[2, 8] = 132.0
    empty = pd.DataFrame()
    inputs = (players, fixtures, history, 5, 5, native, empty, empty, date(2025, 8, 4))
    arms = runner.interventions(*inputs, empty, [])
    for arm in arms.values():
        assert all(arm[pid, 5] == 0 and (pid, 7) not in arm for pid in (1, 2, 3))
    assert arms["shield"][1, 6] == 65
    assert arms["fringe_cap"][1, 6] == 5
    assert arms["fringe_cap"][2, 6] == 65
    assert (2, 9) not in arms["shield"]
    assert [arms["starter_floor"][2, gw] for gw in (6, 8, 9)] == [60, 132, 66]
    assert arms["starter_floor"][3, 6] == 65
    assert arms["tenure_floor"][3, 6] == 40
    with pytest.raises(AssertionError):
        runner.interventions(*inputs, pd.DataFrame({"gameweek_id": [5]}), [])

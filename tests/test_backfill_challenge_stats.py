"""Unit tests for commands.backfill_challenge_stats (offline, zero HTTP calls)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from commands.backfill_challenge_stats import PARITY_VERIFIED_COLS, backfill_season


def _write_archive(archive_root: Path, season: str) -> Path:
    proc = archive_root / season / "processed"
    proc.mkdir(parents=True)
    pd.DataFrame([
        {"id": 1, "name": "Arsenal"},
        {"id": 14, "name": "Man Utd"},
        {"id": 18, "name": "Spurs"},
        {"id": 20, "name": "Wolves"},
    ]).to_parquet(proc / "clubs.parquet", index=False)
    pd.DataFrame([
        {"id": 101, "gameweek_id": 1, "home_club_id": 14, "away_club_id": 1},
        {"id": 102, "gameweek_id": 1, "home_club_id": 18, "away_club_id": 20},
    ]).to_parquet(proc / "fixtures.parquet", index=False)
    pd.DataFrame([
        {"player_id": 10, "fixture_id": 101, "gameweek_id": 1, "minutes": 90, "total_points": 6},
        {"player_id": 20, "fixture_id": 102, "gameweek_id": 1, "minutes": 75, "total_points": 2},
        {"player_id": 30, "fixture_id": 102, "gameweek_id": 1, "minutes": 0, "total_points": 0},
    ]).to_parquet(proc / "player_performances.parquet", index=False)
    return proc


def _write_cached_csvs(external_root: Path, season: str) -> None:
    cache = external_root / "fpl-core-insights" / season
    cache.mkdir(parents=True)
    header = (
        "player_id,match_id,total_shots,shots_on_target,chances_created,"
        "clearances,blocks,interceptions,recoveries,fouls_committed,was_fouled,"
        "successful_dribbles,tackles,accurate_passes\n"
    )
    gw1 = (
        header
        + "10,25-26-prem-manchester-united-vs-arsenal,4,2,3,1,2,1,5,1,2,9,7,40\n"
        + "20,25-26-prem-tottenham-hotspur-vs-wolverhampton-wanderers,2,1,1,0,0,2,3,2,0,4,5,30\n"
    )
    for gw in range(1, 39):
        (cache / f"gw{gw:02d}_playermatchstats.csv").write_text(
            gw1 if gw == 1 else header, encoding="utf-8"
        )


def test_backfill_season_maps_slugs_preserves_rows_and_is_idempotent(tmp_path: Path) -> None:
    archive_root = tmp_path / "archive"
    external_root = tmp_path / "external"
    proc = _write_archive(archive_root, "2025-26")
    _write_cached_csvs(external_root, "2025-26")

    stats1 = backfill_season("2025-26", archive_root=archive_root, external_root=external_root)
    stats2 = backfill_season("2025-26", archive_root=archive_root, external_root=external_root)
    assert stats1 == stats2
    assert stats1["rows"] == 3
    assert stats1["matched_active"] == 2
    assert stats1["total_active"] == 2
    assert stats1["active_coverage"] == 1.0

    df = pd.read_parquet(proc / "player_performances.parquet")
    assert len(df) == 3
    assert df["player_id"].tolist() == [10, 20, 30]
    assert df["fixture_id"].tolist() == [101, 102, 102]
    for col in PARITY_VERIFIED_COLS:
        assert col in df.columns
    for excluded in ("dribbles", "tackles", "successful_tackles", "completed_passes"):
        assert excluded not in df.columns

    p10 = df.iloc[0]
    assert int(p10["total_shots"]) == 4
    assert int(p10["shots_on_target"]) == 2
    assert int(p10["key_passes"]) == 3
    assert int(p10["clearances_blocks_interceptions"]) == 4  # 1 + 2 + 1
    assert int(p10["interceptions"]) == 1
    assert int(p10["recoveries"]) == 5
    assert int(p10["fouls"]) == 1
    assert int(p10["fouls_won"]) == 2

    # Unplayed player defaults to 0
    assert int(df.iloc[2]["total_shots"]) == 0


def test_backfill_season_refuses_live_season(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Backfill only permitted"):
        backfill_season("2026-27", archive_root=tmp_path / "archive", external_root=tmp_path / "external")

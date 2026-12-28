from pathlib import Path

import pandas as pd

from commands.snapshot_season import main
from features.vaastav_archive import process_vaastav_directory


def _write_vaastav_dir(root: Path) -> Path:
    gw = root / "gws"
    gw.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "id": 1,
                "code": 101,
                "first_name": "Bukayo",
                "second_name": "Saka",
                "web_name": "Saka",
                "team": 1,
                "element_type": 3,
                "now_cost": 100,
                "status": "a",
            }
        ]
    ).to_csv(root / "players_raw.csv", index=False)
    pd.DataFrame(
        [
            {
                "id": 1,
                "name": "Arsenal",
                "short_name": "ARS",
                "strength": 5,
                "strength_overall_home": 1350,
                "strength_overall_away": 1350,
                "strength_attack_home": 1390,
                "strength_attack_away": 1400,
                "strength_defence_home": 1310,
                "strength_defence_away": 1300,
            }
        ]
    ).to_csv(root / "teams.csv", index=False)
    pd.DataFrame(
        [
            {
                "id": 9,
                "event": 1,
                "kickoff_time": "2024-08-17T14:00:00Z",
                "team_h": 1,
                "team_a": 2,
                "finished": True,
                "started": True,
                "team_h_score": 2,
                "team_a_score": 0,
                "team_h_difficulty": 2,
                "team_a_difficulty": 4,
            }
        ]
    ).to_csv(root / "fixtures.csv", index=False)
    pd.DataFrame(
        [
            {
                "element": 1,
                "fixture": 9,
                "round": 1,
                "GW": 1,
                "opponent_team": 2,
                "was_home": True,
                "kickoff_time": "2024-08-17T14:00:00Z",
                "team_h_score": 2,
                "team_a_score": 0,
                "value": 100,
                "selected": 10,
                "transfers_balance": 0,
                "transfers_in": 0,
                "transfers_out": 0,
                "minutes": 90,
                "total_points": 8,
                "goals_scored": 1,
                "assists": 0,
                "clean_sheets": 1,
                "goals_conceded": 0,
                "own_goals": 0,
                "penalties_saved": 0,
                "penalties_missed": 0,
                "yellow_cards": 0,
                "red_cards": 0,
                "saves": 0,
                "bonus": 3,
                "bps": 30,
                "influence": 40.0,
                "creativity": 12.0,
                "threat": 20.0,
                "ict_index": 7.0,
                "starts": 1,
                "expected_goals": 0.4,
                "expected_assists": 0.1,
                "expected_goal_involvements": 0.5,
                "expected_goals_conceded": 0.8,
            }
        ]
    ).to_csv(gw / "merged_gw.csv", index=False)
    return root


def test_vaastav_dir_writes_seed_parquets(tmp_path: Path) -> None:
    src = _write_vaastav_dir(tmp_path / "vaastav")
    out = tmp_path / "processed"
    process_vaastav_directory(src, out)
    players = pd.read_parquet(out / "players.parquet")
    performances = pd.read_parquet(out / "player_performances.parquet")
    assert int(players.loc[0, "id"]) == 1
    assert int(players.loc[0, "code"]) == 101
    assert int(players.loc[0, "club_id"]) == 1
    assert int(players.loc[0, "position_id"]) == 3
    assert int(performances.loc[0, "player_id"]) == 1
    assert int(performances.loc[0, "fixture_id"]) == 9
    assert int(performances.loc[0, "gameweek_id"]) == 1
    assert int(performances.loc[0, "minutes"]) == 90
    assert int(performances.loc[0, "starts"]) == 1
    assert int(performances.loc[0, "price"]) == 100
    assert "defensive_contribution" not in performances.columns
    clubs = pd.read_parquet(out / "clubs.parquet")
    assert clubs.loc[0, "short_name"] == "ARS"
    fixtures = pd.read_parquet(out / "fixtures.parquet")
    assert int(fixtures.loc[0, "home_club_id"]) == 1


def test_cli_from_vaastav_dir(tmp_path: Path) -> None:
    src = _write_vaastav_dir(tmp_path / "vaastav")
    archive_root = tmp_path / "archive"
    assert main(
        ["--season", "2024-25", "--from-vaastav-dir", str(src), "--archive-root", str(archive_root)]
    ) == 0
    assert (archive_root / "2024-25" / "processed" / "player_performances.parquet").exists()
    assert main(
        ["--season", "2023-24", "--from-vaastav-dir", str(src), "--archive-root", str(archive_root)]
    ) == 0
    assert (archive_root / "2023-24" / "processed" / "player_performances.parquet").exists()


def test_cli_from_vaastav_dir_rejects_other_seasons(tmp_path: Path) -> None:
    src = _write_vaastav_dir(tmp_path / "vaastav")
    archive_root = tmp_path / "archive"
    try:
        main(
            ["--season", "2025-26", "--from-vaastav-dir", str(src), "--archive-root", str(archive_root)]
        )
    except ValueError as exc:
        assert "2024-25" in str(exc)
    else:
        raise AssertionError("expected vaastav reconstruct-only rejection")


def test_2023_24_schema_parity_with_2024_25() -> None:
    from commands.backfill_challenge_stats import PARITY_VERIFIED_COLS

    root = Path(__file__).resolve().parents[1]
    dir_2324 = root / "data" / "archive" / "2023-24" / "processed"
    dir_2425 = root / "data" / "archive" / "2024-25" / "processed"
    assert dir_2324.exists(), f"Archive missing: {dir_2324}"
    assert dir_2425.exists(), f"Archive missing: {dir_2425}"
    tables = ["clubs", "players", "fixtures", "gameweeks", "player_performances"]
    for table in tables:
        f_2324 = dir_2324 / f"{table}.parquet"
        f_2425 = dir_2425 / f"{table}.parquet"
        assert f_2324.exists(), f"Missing {f_2324}"
        assert f_2425.exists(), f"Missing {f_2425}"
        df_2324 = pd.read_parquet(f_2324)
        df_2425 = pd.read_parquet(f_2425)
        if table == "player_performances":
            assert set(df_2324.columns) - set(df_2425.columns) == set()
            assert set(df_2425.columns) - set(df_2324.columns) == set(PARITY_VERIFIED_COLS)
        else:
            diff = set(df_2425.columns) ^ set(df_2324.columns)
            assert diff == set(), f"Schema mismatch in {table}: {diff}"


def test_2024_25_gw1_build_features_with_2023_24_seed_no_leakage() -> None:
    from features.builder import TERMINAL_PLAYER_COLUMNS, build_features

    root = Path(__file__).resolve().parents[1]
    dir_2324 = root / "data" / "archive" / "2023-24" / "processed"
    dir_2425 = root / "data" / "archive" / "2024-25" / "processed"
    assert dir_2324.exists() and dir_2425.exists()
    df_feat = build_features(
        dir_2425,
        target_gw=1,
        horizon=1,
        seed_processed_dir=dir_2324,
        use_archive_seed=False,
        as_of_gw=1,
    )
    assert not df_feat.empty
    for col in TERMINAL_PLAYER_COLUMNS:
        assert col not in df_feat.columns, f"Leaked terminal column {col}"




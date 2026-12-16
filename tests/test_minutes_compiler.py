"""TDD tests for Deterministic Minutes Compiler and 10-GW curve invariants (ADR 0083)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from features.availability_evidence import build_receipt
from features.internal_xmins import soft_doubtful_multiplier
from features.minutes_compiler import (
    CompilerInvariantError,
    assert_compiled_minutes_invariants,
    compile_deterministic_minutes,
    convert_fixture_minutes_to_gw_totals,
)


def _horizon_tables(target_gw: int = 10, horizon: int = 10) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    clubs = pd.DataFrame([
        {"id": 1, "short_name": "ARS"},
        {"id": 2, "short_name": "LIV"},
        {"id": 3, "short_name": "MCI"},
    ])
    # Player 10: tenured ARS MID (many prior starts)
    # Player 11: fringe ARS MID (0 prior starts -> has_tenure=False)
    # Player 12: tenured ARS GKP
    # Player 20: tenured LIV MID (flagged status='i', return date in news -> Tier 2 dated injury)
    # Player 21: fringe LIV FWD (flagged status='i', return date in news -> Tier 2 fringe)
    players = pd.DataFrame([
        {"id": 10, "web_name": "Saka", "club_id": 1, "position_id": 3, "now_cost": 100, "status": "i", "chance_of_playing_next_round": 0.0, "news": "Hamstring - Expected back 14 Nov"},
        {"id": 11, "web_name": "Nwaneri", "club_id": 1, "position_id": 3, "now_cost": 45, "status": "i", "chance_of_playing_next_round": 0.0, "news": "Knock - Expected back 14 Nov"},
        {"id": 12, "web_name": "Raya", "club_id": 1, "position_id": 1, "now_cost": 55, "status": "a", "chance_of_playing_next_round": 100.0, "news": ""},
        {"id": 20, "web_name": "Salah", "club_id": 2, "position_id": 3, "now_cost": 130, "status": "i", "chance_of_playing_next_round": 0.0, "news": "Muscle - Expected back 14 Nov"},
        {"id": 21, "web_name": "YoungFWD", "club_id": 2, "position_id": 4, "now_cost": 45, "status": "i", "chance_of_playing_next_round": 0.0, "news": "Ankle - Expected back 14 Nov"},
    ])
    # Prior history GW1..GW9 (9 prior fixtures)
    hist_fixtures = [
        {"id": gw, "gameweek_id": gw, "home_club_id": 1, "away_club_id": 2, "kickoff_time": f"2026-08-{10 + gw:02d}T15:00:00Z", "finished": True}
        for gw in range(1, target_gw)
    ]
    # Future horizon GW10..GW19:
    # GW10: ARS & LIV play (101, 201)
    # GW11: ARS has BGW; LIV plays (202)
    # GW12: ARS has DGW (102, 103); LIV plays (203)
    # GW13..GW19: ARS & LIV play 1 fixture each
    fut_fixtures = [
        {"id": 101, "gameweek_id": 10, "home_club_id": 1, "away_club_id": 3, "kickoff_time": "2026-11-01T15:00:00Z", "finished": False},
        {"id": 201, "gameweek_id": 10, "home_club_id": 2, "away_club_id": 3, "kickoff_time": "2026-11-01T17:30:00Z", "finished": False},
        {"id": 202, "gameweek_id": 11, "home_club_id": 3, "away_club_id": 2, "kickoff_time": "2026-11-08T15:00:00Z", "finished": False},
        {"id": 102, "gameweek_id": 12, "home_club_id": 1, "away_club_id": 2, "kickoff_time": "2026-11-14T15:00:00Z", "finished": False},
        {"id": 103, "gameweek_id": 12, "home_club_id": 3, "away_club_id": 1, "kickoff_time": "2026-11-18T20:00:00Z", "finished": False},
    ]
    for idx, gw in enumerate(range(13, target_gw + horizon), start=1):
        fut_fixtures.append({"id": 103 + idx, "gameweek_id": gw, "home_club_id": 1, "away_club_id": 3, "kickoff_time": f"2026-11-{20 + idx:02d}T15:00:00Z", "finished": False})
        fut_fixtures.append({"id": 300 + idx, "gameweek_id": gw, "home_club_id": 2, "away_club_id": 3, "kickoff_time": f"2026-11-{20 + idx:02d}T17:30:00Z", "finished": False})

    fixtures = pd.DataFrame(hist_fixtures + fut_fixtures)
    perf_rows = []
    for gw in range(1, target_gw):
        perf_rows.append({"player_id": 10, "gameweek_id": gw, "fixture_id": gw, "minutes": 86, "starts": 1})
        perf_rows.append({"player_id": 12, "gameweek_id": gw, "fixture_id": gw, "minutes": 90, "starts": 1})
        perf_rows.append({"player_id": 20, "gameweek_id": gw, "fixture_id": gw, "minutes": 88, "starts": 1})
        perf_rows.append({"player_id": 11, "gameweek_id": gw, "fixture_id": gw, "minutes": 8 if gw % 2 == 0 else 0, "starts": 0})
        perf_rows.append({"player_id": 21, "gameweek_id": gw, "fixture_id": gw, "minutes": 5 if gw % 2 == 0 else 0, "starts": 0})
    perfs = pd.DataFrame(perf_rows)
    return players, fixtures, perfs, clubs


def _obs(
    obs_id: str,
    player_id: int,
    claim: str,
    *,
    source_id: str = "club_official_arsenal",
    source_url: str = "https://www.arsenal.com/news",
    published_at: str = "2026-10-30T13:00:00Z",
    stated_at: str = "2026-10-30T12:30:00Z",
    fixture_ids: list[int] | None = None,
    certainty: str = "confirmed",
    return_window: dict | None = None,
    absence_reason: str | None = None,
    scope: str = "named",
    dimension: str = "availability",
) -> dict:
    return {
        "id": obs_id,
        "player_id": player_id,
        "source_id": source_id,
        "source_url": source_url,
        "origin_id": f"orig-{obs_id}",
        "published_at": published_at,
        "stated_at": stated_at,
        "fixture_ids": fixture_ids if fixture_ids is not None else ([101] if scope != "continuing" else []),
        "claim": claim,
        "certainty": certainty,
        "return_window": return_window,
        "excerpt": "Excerpt.",
        "absence_reason": absence_reason,
        "scope": scope,
        "dimension": dimension,
    }


def test_10gw_curve_invariants_zero_fringe_spikes_and_zero_post_return_drops() -> None:
    players, fixtures, perfs, clubs = _horizon_tables(target_gw=10, horizon=10)
    # Player 10 (tenured) & Player 11 (fringe) both get receipt return_timeline interval 2026-11-10..2026-11-14
    # Player 20 (tenured) & Player 21 (fringe) are unreviewed Tier 2 dated-injury pool players
    win = {"kind": "interval", "earliest": "2026-11-10", "latest": "2026-11-14", "event_id": None}
    receipt = build_receipt(
        season="2026-27",
        target_gw=10,
        horizon=10,
        evaluated_at="2026-10-30T14:00:00Z",
        deadline_at="2026-10-31T11:00:00Z",
        players_df=players,
        fixtures_df=fixtures,
        clubs_df=clubs,
        review_list=[
            {"player_id": 10, "search": "complete", "added_for": "initial"},
            {"player_id": 11, "search": "complete", "added_for": "initial"},
        ],
        raw_observations=[
            _obs("o1", 10, "return_timeline", scope="continuing", fixture_ids=[], certainty="expected", return_window=win),
            _obs("o2", 11, "return_timeline", scope="continuing", fixture_ids=[], certainty="expected", return_window=win),
        ],
    )
    # Native Champion baseline: tenured ~85m in GW10-12, then depressed to 45m mid-horizon (simulating Champion drop-off);
    # fringe players = 6.0m across all fixtures
    native_fix_map: dict[tuple[int, int, int], float] = {}
    for _, fx in fixtures[fixtures["gameweek_id"] >= 10].iterrows():
        fid, gw = int(fx["id"]), int(fx["gameweek_id"])
        for cid_col in ("home_club_id", "away_club_id"):
            cid = int(fx[cid_col])
            for _, p in players[players["club_id"] == cid].iterrows():
                pid = int(p["id"])
                if pid in {10, 20}:
                    native_fix_map[(pid, gw, fid)] = 45.0 if gw >= 14 else 82.0
                elif pid == 12:
                    native_fix_map[(pid, gw, fid)] = 89.0
                else:
                    native_fix_map[(pid, gw, fid)] = 6.0

    compiled = compile_deterministic_minutes(
        receipt=receipt,
        players_df=players,
        fixtures_df=fixtures,
        perfs_df=perfs,
        clubs_df=clubs,
        target_gw=10,
        horizon=10,
        native_fixture_mins_map=native_fix_map,
        reference_date=pd.Timestamp("2026-10-31").date(),
    )

    # Zero BGW rows emitted for ARS in GW11
    assert all(gw != 11 for (pid, gw, _fid) in compiled.fixture_minutes if pid in {10, 11, 12})

    # Fringe players (11 Tier 1, 21 Tier 2) NEVER exceed B=6.0 (zero 20/65 spikes!)
    for pid in (11, 21):
        vals = [v for (p, _gw, _fid), v in compiled.fixture_minutes.items() if p == pid]
        assert vals, f"Expected compiled values for fringe player {pid}"
        assert max(vals) <= 6.0

    # Tenured player 10: GW10 (101) = 0.0; GW12 DGW (102, 103) advances per playable fixture 20 -> 65 -> 86 steady state with zero drops
    assert compiled.fixture_minutes[(10, 10, 101)] == pytest.approx(0.0)
    assert compiled.fixture_minutes[(10, 12, 102)] == pytest.approx(20.0)
    assert compiled.fixture_minutes[(10, 12, 103)] == pytest.approx(65.0)
    post_vals_10 = [
        v for (p, gw, _fid), v in sorted(compiled.fixture_minutes.items(), key=lambda kv: (kv[0][1], kv[0][2]))
        if p == 10 and gw >= 12
    ]
    assert post_vals_10[2] >= 85.0
    for a, b in zip(post_vals_10, post_vals_10[1:]):
        assert b >= a - 1e-9

    # Tenured Tier 2 player 20: GW10 (0.0), GW11 (0.0), GW12 (fixture 102 = 20.0), GW13 (65.0), GW14+ (>= 88.0, overcoming 45.0 native drop-off!)
    assert compiled.fixture_minutes[(20, 10, 201)] == pytest.approx(0.0)
    assert compiled.fixture_minutes[(20, 11, 202)] == pytest.approx(0.0)
    assert compiled.fixture_minutes[(20, 12, 102)] == pytest.approx(20.0)
    assert compiled.fixture_minutes[(20, 13, 301)] == pytest.approx(65.0)
    assert compiled.fixture_minutes[(20, 14, 302)] >= 88.0


def test_protected_exclusions_survive_base_csv_and_tactical_rest_has_no_ramp() -> None:
    players, fixtures, perfs, clubs = _horizon_tables(target_gw=10, horizon=4)
    # Player 12 healthy GKP gets tactical_rest on 101 only; Player 10 has suspension on 101 & 102
    players_mod = players.copy()
    players_mod.loc[players_mod["id"] == 10, "status"] = "s"
    players_mod.loc[players_mod["id"] == 10, "news"] = "Suspended"
    receipt = build_receipt(
        season="2026-27",
        target_gw=10,
        horizon=4,
        evaluated_at="2026-10-30T14:00:00Z",
        deadline_at="2026-10-31T11:00:00Z",
        players_df=players_mod,
        fixtures_df=fixtures,
        clubs_df=clubs,
        review_list=[
            {"player_id": 10, "search": "complete", "added_for": "initial"},
            {"player_id": 12, "search": "complete", "added_for": "initial"},
        ],
        raw_observations=[
            _obs("o_rest", 12, "fixture_ruled_out", fixture_ids=[101], absence_reason="tactical_rest"),
        ],
    )
    base_csv_map = {(10, 10): 85.0, (10, 12): 170.0, (12, 10): 89.0, (12, 12): 178.0}
    compiled = compile_deterministic_minutes(
        receipt=receipt,
        players_df=players_mod,
        fixtures_df=fixtures,
        perfs_df=perfs,
        clubs_df=clubs,
        target_gw=10,
        horizon=4,
        base_csv_map=base_csv_map,
    )
    assert compiled.fixture_minutes[(10, 10, 101)] == 0.0
    assert compiled.fixture_minutes[(10, 12, 102)] == 0.0
    assert compiled.fixture_minutes[(12, 10, 101)] == 0.0
    # No injury ramp after tactical_rest on 101 -> 102 retains 89.0m immediately!
    assert compiled.fixture_minutes[(12, 12, 102)] == pytest.approx(89.0)


def test_doubts_selection_modifiers_disputed_cap_and_asymmetric_dgw_block() -> None:
    players, fixtures, perfs, clubs = _horizon_tables(target_gw=10, horizon=7)
    players_mod = players.copy()
    players_mod.loc[players_mod["id"] == 10, ["status", "chance_of_playing_next_round", "news"]] = ["a", 100.0, ""]
    players_mod.loc[players_mod["id"] == 11, ["status", "chance_of_playing_next_round", "news"]] = ["a", 100.0, ""]

    # On DGW GW12 (fixtures 102, 103):
    # Player 10: 101 = absence_expected, 102 = ruled_out (tactical_rest), 103 = comeback_managed + start_confirmed (capped at 65m), 104 = available
    # Player 12: 101 = starter_plausible (GKP 70m), 102 = bench_confirmed (GKP 1m)
    # Player 11: 101 = start_expected vs rotation_risk conflict -> selection unresolved (capped at B)
    receipt = build_receipt(
        season="2026-27",
        target_gw=10,
        horizon=7,
        evaluated_at="2026-10-30T14:00:00Z",
        deadline_at="2026-10-31T11:00:00Z",
        players_df=players_mod,
        fixtures_df=fixtures,
        clubs_df=clubs,
        review_list=[
            {"player_id": 10, "search": "complete", "added_for": "initial"},
            {"player_id": 11, "search": "complete", "added_for": "initial"},
            {"player_id": 12, "search": "complete", "added_for": "initial"},
        ],
        raw_observations=[
            _obs("o1", 10, "absence_expected", fixture_ids=[101], certainty="expected", absence_reason="illness"),
            _obs("o2", 10, "fixture_ruled_out", fixture_ids=[102], absence_reason="tactical_rest"),
            _obs("o3", 10, "workload_restricted", fixture_ids=[103]),
            _obs("o4", 10, "start_confirmed", fixture_ids=[103], dimension="selection"),
            _obs("o5", 12, "start_expected", fixture_ids=[101], certainty="expected", dimension="selection"),
            _obs("o6", 12, "bench_confirmed", fixture_ids=[102], dimension="selection"),
            _obs("o7", 11, "start_expected", fixture_ids=[101], certainty="expected", dimension="selection"),
            _obs("o8", 11, "rotation_risk", fixture_ids=[101], certainty="expected", dimension="selection"),
        ],
    )
    native_fix_map = {
        (10, 10, 101): 80.0,
        (10, 12, 102): 80.0,
        (10, 12, 103): 80.0,
        (10, 13, 104): 80.0,
        (11, 10, 101): 12.0,
        (12, 10, 101): 89.0,
        (12, 12, 102): 89.0,
        (12, 12, 103): 89.0,
    }
    compiled = compile_deterministic_minutes(
        receipt=receipt,
        players_df=players_mod,
        fixtures_df=fixtures,
        perfs_df=perfs,
        clubs_df=clubs,
        target_gw=10,
        horizon=7,
        native_fixture_mins_map=native_fix_map,
    )
    assert compiled.fixture_minutes[(10, 10, 101)] == pytest.approx(soft_doubtful_multiplier(25, 0, position_id=3) * 80.0)
    assert compiled.fixture_minutes[(10, 12, 102)] == pytest.approx(0.0)
    assert compiled.fixture_minutes[(10, 12, 103)] == pytest.approx(65.0)
    assert compiled.fixture_minutes[(12, 10, 101)] == pytest.approx(70.0)
    assert compiled.fixture_minutes[(12, 12, 102)] == pytest.approx(1.0)
    assert compiled.fixture_minutes[(12, 12, 103)] == pytest.approx(89.0)
    # Disputed selection on player 11 never exceeds B=12.0
    assert compiled.fixture_minutes[(11, 10, 101)] <= 12.0

    # Asymmetric DGW (102=0.0, 103=65.0) blocks conversion to shared GW total
    with pytest.raises(ValueError, match="Asymmetric Double Gameweek"):
        convert_fixture_minutes_to_gw_totals(compiled.fixture_minutes)

    # Determinism check
    compiled2 = compile_deterministic_minutes(
        receipt=receipt,
        players_df=players_mod,
        fixtures_df=fixtures,
        perfs_df=perfs,
        clubs_df=clubs,
        target_gw=10,
        horizon=7,
        native_fixture_mins_map=native_fix_map,
    )
    assert compiled.csv_text == compiled2.csv_text
    assert compiled.compiled_digest == compiled2.compiled_digest


def test_remaining_adr0083_formulas_and_all_7_post_compile_invariants() -> None:
    players, fixtures, perfs, clubs = _horizon_tables(target_gw=10, horizon=8)
    players_mod = players.copy()
    players_mod.loc[players_mod["id"] == 10, ["status", "chance_of_playing_next_round", "news"]] = ["a", 100.0, ""]
    players_mod.loc[players_mod["id"] == 20, ["status", "chance_of_playing_next_round", "news"]] = ["a", 100.0, ""]

    # 10: 101=comeback_ready, 102=minor_doubt_75 (step=2), 103=rotation_risk, 104=bench_confirmed (named only), 105=unchanged, 109(gw17,step=7)=minor_doubt_25 -> inherits B past step 5
    # 20: 201=ruled_out_until(event), role_lost corroborated via two independent Tier 2 origins -> tactical_dropped across horizon
    receipt = build_receipt(
        season="2026-27",
        target_gw=10,
        horizon=8,
        evaluated_at="2026-10-30T14:00:00Z",
        deadline_at="2026-10-31T11:00:00Z",
        players_df=players_mod,
        fixtures_df=fixtures,
        clubs_df=clubs,
        review_list=[
            {"player_id": 10, "search": "complete", "added_for": "initial"},
            {"player_id": 20, "search": "complete", "added_for": "initial"},
        ],
        raw_observations=[
            _obs("o1", 10, "fully_fit", fixture_ids=[101]),
            _obs("o2", 10, "chance_75", fixture_ids=[102]),
            _obs("o3", 10, "rotation_risk", fixture_ids=[103], certainty="expected", dimension="selection"),
            _obs("o4", 10, "bench_confirmed", fixture_ids=[104], dimension="selection"),
            _obs("o5", 10, "chance_25", fixture_ids=[108]),  # GW17 -> step 7 > 5
            _obs(
                "o6",
                20,
                "return_timeline",
                source_id="club_official_liverpool",
                source_url="https://www.liverpoolfc.com/1",
                scope="continuing",
                fixture_ids=[],
                certainty="expected",
                return_window={"kind": "event", "earliest": None, "latest": None, "event_id": "nov_intl_break"},
            ),
            _obs(
                "o7",
                20,
                "fixture_ruled_out",
                source_id="club_official_liverpool",
                source_url="https://www.liverpoolfc.com/2",
                fixture_ids=[201],
                absence_reason="injury",
            ),
            {
                **_obs("o8", 20, "role_lost", source_id="reporter_david_ornstein", source_url="https://www.nytimes.com/1", scope="continuing", fixture_ids=[], dimension="selection"),
                "origin_id": "ornstein-orig",
            },
            {
                **_obs("o9", 20, "role_lost", source_id="reporter_paul_joyce", source_url="https://www.thetimes.com/1", scope="continuing", fixture_ids=[], dimension="selection"),
                "origin_id": "joyce-orig",
            },
        ],
    )
    native_fix_map = {
        (10, 10, 101): 70.0,
        (10, 12, 102): 80.0,
        (10, 12, 103): 80.0,
        (10, 13, 104): 80.0,
        (10, 14, 105): 80.0,
        (10, 17, 108): 80.0,
        (20, 10, 201): 80.0,
        (20, 11, 202): 80.0,
    }
    compiled = compile_deterministic_minutes(
        receipt=receipt,
        players_df=players_mod,
        fixtures_df=fixtures,
        perfs_df=perfs,
        clubs_df=clubs,
        target_gw=10,
        horizon=8,
        native_fixture_mins_map=native_fix_map,
    )
    # comeback_ready -> immediate steady state >= 86.0 (fit_mins=86 * 1.0)
    assert compiled.fixture_minutes[(10, 10, 101)] == pytest.approx(86.0)
    # minor_doubt_75 at step 2 -> soft_doubtful_multiplier(75, 2, 3) * 80.0
    assert compiled.fixture_minutes[(10, 12, 102)] == pytest.approx(soft_doubtful_multiplier(75, 2, position_id=3) * 80.0)
    # rotation_risk -> 0.65 * 80.0
    assert compiled.fixture_minutes[(10, 12, 103)] == pytest.approx(0.65 * 80.0)
    # bench_confirmed named only -> 15.0 on 104, 105 omitted to inherit Layer 1 native Champion (80.0)
    assert compiled.fixture_minutes[(10, 13, 104)] == pytest.approx(15.0)
    assert (10, 14, 105) not in compiled.fixture_minutes
    # step > 5 doubt inherits B=80.0
    assert compiled.fixture_minutes[(10, 17, 108)] == pytest.approx(80.0)
    # event return_timeline stays conservative 0.0 on 201; tactical_dropped on 202 caps at min(15, 80) = 15.0
    assert compiled.fixture_minutes[(20, 10, 201)] == pytest.approx(0.0)
    assert compiled.fixture_minutes[(20, 11, 202)] == pytest.approx(15.0)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"fixture_minutes": {(10, 10, 101): 95.0}},
        {"fixture_minutes": {(10, 11, 101): 50.0}, "blank_gw_keys": {(10, 11)}},
        {"fixture_minutes": {(10, 10, 101): 20.0}, "protected_exclusion_keys": {(10, 10, 101)}},
        {"fixture_minutes": {(11, 10, 101): 20.0}, "baseline_b": {(11, 10, 101): 5.0}, "non_tenured_recovery_keys": {(11, 10, 101)}},
        {"fixture_minutes": {(10, 10, 101): 65.0, (10, 11, 102): 40.0}, "tenured_recovery_sequences": {10: [(10, 101, 65.0), (11, 102, 40.0)]}},
        {"fixture_minutes": {(10, 10, 101): 80.0}, "baseline_b": {(10, 10, 101): 40.0}, "disputed_selection_keys": {(10, 10, 101)}},
    ],
)
def test_post_compile_invariants_fail_loud_on_violation(kwargs: dict) -> None:
    base = {
        "fixture_minutes": {(10, 10, 101): 50.0},
        "baseline_b": {(10, 10, 101): 50.0},
        "protected_exclusion_keys": set(),
        "non_tenured_recovery_keys": set(),
        "tenured_recovery_sequences": {},
        "disputed_selection_keys": set(),
        "blank_gw_keys": set(),
    }
    base.update(kwargs)
    with pytest.raises(CompilerInvariantError):
        assert_compiled_minutes_invariants(**base)


def test_injury_triage_cli_evidence_file_and_legacy_guards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import json
    from commands import injury_triage as cli
    from features.injury_triage import audit_solution_players, validate_legacy_targeted_overrides

    players, fixtures, perfs, clubs = _horizon_tables(target_gw=10, horizon=3)
    players["selected_by_percent"] = 15.0
    proc = tmp_path / "processed"
    proc.mkdir()
    clubs.to_parquet(proc / "clubs.parquet", index=False)
    players.to_parquet(proc / "players.parquet", index=False)
    fixtures.to_parquet(proc / "fixtures.parquet", index=False)
    perfs.to_parquet(proc / "player_performances.parquet", index=False)
    pd.DataFrame([
        {"id": 9, "deadline_time": "2026-10-24T10:00:00Z", "finished": True},
        {"id": 10, "deadline_time": "2026-10-31T11:00:00Z", "finished": False},
        {"id": 11, "deadline_time": "2026-11-07T11:00:00Z", "finished": False},
        {"id": 12, "deadline_time": "2026-11-14T11:00:00Z", "finished": False},
    ]).to_parquet(proc / "gameweeks.parquet", index=False)

    # 1. Legacy guard rejects lifting protected 0.0m exclusion
    with pytest.raises(ValueError, match="protected 0.0m exclusion"):
        validate_legacy_targeted_overrides(proc, target_gw=10, horizon=3, targeted_map={(10, 10): 75.0})

    # 2. Legacy guard rejects targeting DGW with excluded/protected fixture
    players_dgw = players.copy()
    players_dgw.to_parquet(proc / "players.parquet", index=False)
    fixtures_dgw = fixtures.copy()
    fixtures_dgw.loc[fixtures_dgw["id"] == 101, "gameweek_id"] = 10
    # Add second fixture in GW10 for ARS (club 1) -> GW10 is DGW while player 10 is injured (0m)
    fixtures_dgw = pd.concat([
        fixtures_dgw,
        pd.DataFrame([{"id": 199, "gameweek_id": 10, "home_club_id": 1, "away_club_id": 2, "kickoff_time": "2026-11-04T19:45:00Z", "finished": False}]),
    ], ignore_index=True)
    fixtures_dgw.to_parquet(proc / "fixtures.parquet", index=False)
    with pytest.raises(ValueError, match="Double Gameweek"):
        validate_legacy_targeted_overrides(proc, target_gw=10, horizon=3, targeted_map={(10, 10): 80.0})

    # Restore non-DGW GW10 fixtures for CLI --evidence-file run
    fixtures.to_parquet(proc / "fixtures.parquet", index=False)

    receipt = build_receipt(
        season="2026-27",
        target_gw=10,
        horizon=3,
        evaluated_at="2026-10-30T14:00:00Z",
        deadline_at="2026-10-31T11:00:00Z",
        players_df=players,
        fixtures_df=fixtures,
        clubs_df=clubs,
        review_list=[{"player_id": 10, "search": "complete", "added_for": "initial"}],
        raw_observations=[_obs("o1", 10, "available_for_selection", fixture_ids=[101])],
    )
    ev_path = tmp_path / "evidence.json"
    ev_path.write_text(json.dumps(receipt), encoding="utf-8")
    out_csv = tmp_path / "xmins_override.csv"

    monkeypatch.setattr(cli, "resolve_operational_processed_dir", lambda _root: proc)

    # 3. Hard-reject --set / --set-gw alongside --evidence-file
    monkeypatch.setattr("sys.argv", ["injury_triage", "--target_gw", "10", "--horizon", "3", "--evidence-file", str(ev_path), "--set", "10:80"])
    with pytest.raises(SystemExit) as exc_info:
        cli.main()
    assert exc_info.value.code != 0

    # 4. Run CLI cleanly with --evidence-file --json
    monkeypatch.setattr("sys.argv", ["injury_triage", "--target_gw", "10", "--horizon", "3", "--evidence-file", str(ev_path), "--output", str(out_csv), "--json"])
    cli.main()
    stdout_payload = json.loads(capsys.readouterr().out)
    assert stdout_payload["mode"] == "deterministic_compiler"
    assert out_csv.exists()
    compiled_df = pd.read_csv(out_csv)
    assert {"player_id", "gameweek_id", "fixture_id", "xmins"}.issubset(compiled_df.columns)

    # 5. Verify audit_solution_players reads fixture-grained CSV cleanly
    sol_path = tmp_path / "solution.json"
    sol_path.write_text(
        json.dumps({"meta": {"next_gw": 10, "horizon": 3}, "weeks": [{"gw": 10, "buy": [{"id": 10}], "sell": [], "squad_ids": [10]}]}),
        encoding="utf-8",
    )
    audit_res = audit_solution_players(proc, sol_path, override_csv_path=out_csv)
    assert audit_res["transfers_in"][0]["override_xmins"]["10"] > 0.0

    # 6. Without --evidence-file, CLI reports fallback mode cleanly
    monkeypatch.setattr("sys.argv", ["injury_triage", "--target_gw", "10", "--horizon", "3", "--output", str(out_csv), "--json"])
    cli.main()
    fb_payload = json.loads(capsys.readouterr().out)
    assert fb_payload["mode"] == "broad_pool_shield_fallback"


def _setup_cli_processed_dir(tmp_path: Path) -> Path:
    """Write minimal operational processed parquet tables for CLI tests."""
    players, fixtures, perfs, clubs = _horizon_tables(target_gw=10, horizon=3)
    players["selected_by_percent"] = 15.0
    proc = tmp_path / "processed"
    proc.mkdir(exist_ok=True)
    clubs.to_parquet(proc / "clubs.parquet", index=False)
    players.to_parquet(proc / "players.parquet", index=False)
    fixtures.to_parquet(proc / "fixtures.parquet", index=False)
    perfs.to_parquet(proc / "player_performances.parquet", index=False)
    pd.DataFrame([
        {"id": 9, "deadline_time": "2026-10-24T10:00:00Z", "finished": True},
        {"id": 10, "deadline_time": "2026-10-31T11:00:00Z", "finished": False},
        {"id": 11, "deadline_time": "2026-11-07T11:00:00Z", "finished": False},
        {"id": 12, "deadline_time": "2026-11-14T11:00:00Z", "finished": False},
    ]).to_parquet(proc / "gameweeks.parquet", index=False)
    return proc


def test_cli_observations_file_revision_0_and_replay_hash_gating(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import hashlib
    import json
    from commands import injury_triage as cli
    from features.availability_evidence import validate_receipt_schema

    proc = _setup_cli_processed_dir(tmp_path)
    monkeypatch.setattr(cli, "resolve_operational_processed_dir", lambda _root: proc)

    obs_path = tmp_path / "observations_gw10.json"
    emit_path = tmp_path / "evidence_gw10.json"
    out_csv = tmp_path / "xmins_override.csv"
    obs_path.write_text(
        json.dumps({
            "evaluated_at": "2026-10-30T14:00:00Z",
            "review_list": [{"player_id": 10, "search": "complete"}],
            "observations": [_obs("o1", 10, "available_for_selection", fixture_ids=[101])],
        }),
        encoding="utf-8",
    )

    # 1. Mutual exclusion & flag guards exit non-zero
    for bad_argv in (
        ["injury_triage", "--target_gw", "10", "--horizon", "3", "--observations-file", str(obs_path), "--evidence-file", str(emit_path)],
        ["injury_triage", "--target_gw", "10", "--horizon", "3", "--observations-file", str(obs_path), "--set", "10:80"],
        ["injury_triage", "--target_gw", "10", "--horizon", "3", "--observations-file", str(obs_path), "--set-gw", "10:10:80"],
        ["injury_triage", "--target_gw", "10", "--horizon", "3", "--emit-evidence", str(emit_path)],
    ):
        monkeypatch.setattr("sys.argv", bad_argv)
        with pytest.raises(SystemExit) as exc_info:
            cli.main()
        assert exc_info.value.code != 0

    # 2. Assemble revision-0 receipt + compile fixture CSV
    monkeypatch.setattr(
        "sys.argv",
        [
            "injury_triage",
            "--target_gw",
            "10",
            "--horizon",
            "3",
            "--observations-file",
            str(obs_path),
            "--emit-evidence",
            str(emit_path),
            "--output",
            str(out_csv),
            "--json",
        ],
    )
    cli.main()
    res_rev0 = json.loads(capsys.readouterr().out)
    assert res_rev0["mode"] == "deterministic_compiler"
    assert res_rev0["revision"] == 0
    assert res_rev0["csv_changed"] is True
    assert res_rev0["previous_compiled_digest"] is None
    assert emit_path.exists()
    assert out_csv.exists()
    assert res_rev0["compiled_digest"] == hashlib.sha256(out_csv.read_bytes()).hexdigest()

    receipt_obj = json.loads(emit_path.read_text(encoding="utf-8"))
    validate_receipt_schema(receipt_obj)
    assert receipt_obj["season"] == "2026-27"
    assert receipt_obj["revision"] == 0
    assert receipt_obj["input_digest"] == res_rev0["input_digest"]

    # 3. Replay assembled receipt via --evidence-file reports unchanged CSV digest
    monkeypatch.setattr(
        "sys.argv",
        [
            "injury_triage",
            "--target_gw",
            "10",
            "--horizon",
            "3",
            "--evidence-file",
            str(emit_path),
            "--output",
            str(out_csv),
            "--json",
        ],
    )
    cli.main()
    res_replay = json.loads(capsys.readouterr().out)
    assert res_replay["csv_changed"] is False
    assert res_replay["previous_compiled_digest"] == res_rev0["compiled_digest"]
    assert res_replay["compiled_digest"] == res_rev0["compiled_digest"]


def test_cli_observations_file_revision_1_append_only_and_hash_toggle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import hashlib
    import json
    from commands import injury_triage as cli

    proc = _setup_cli_processed_dir(tmp_path)
    monkeypatch.setattr(cli, "resolve_operational_processed_dir", lambda _root: proc)

    obs0_path = tmp_path / "obs_rev0.json"
    ev0_path = tmp_path / "evidence_rev0.json"
    out_csv = tmp_path / "xmins_override.csv"
    obs0_path.write_text(
        json.dumps({
            "evaluated_at": "2026-10-30T14:00:00Z",
            "review_list": [{"player_id": 10, "search": "complete"}],
            "observations": [_obs("o1", 10, "available_for_selection", fixture_ids=[101])],
        }),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "sys.argv",
        [
            "injury_triage",
            "--target_gw",
            "10",
            "--horizon",
            "3",
            "--observations-file",
            str(obs0_path),
            "--emit-evidence",
            str(ev0_path),
            "--output",
            str(out_csv),
            "--json",
        ],
    )
    cli.main()
    res0 = json.loads(capsys.readouterr().out)
    parent_sha = hashlib.sha256(ev0_path.read_bytes()).hexdigest()

    # Case A: Attempt to alter existing rev-0 player review in rev-1 must fail
    obs1_bad_path = tmp_path / "obs_rev1_bad.json"
    obs1_bad_path.write_text(
        json.dumps({
            "evaluated_at": "2026-10-30T14:04:00Z",
            "review_list": [{"player_id": 10, "search": "incomplete"}],
            "observations": [],
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "injury_triage",
            "--target_gw",
            "10",
            "--horizon",
            "3",
            "--observations-file",
            str(obs1_bad_path),
            "--parent-evidence-file",
            str(ev0_path),
            "--output",
            str(out_csv),
        ],
    )
    with pytest.raises(SystemExit) as exc_info:
        cli.main()
    assert exc_info.value.code != 0

    # Case B: Append new observation for existing player 10 with empty review_list -> valid rev-1
    obs1_existing_path = tmp_path / "obs_rev1_existing.json"
    ev1_existing_path = tmp_path / "evidence_rev1_existing.json"
    obs1_existing_path.write_text(
        json.dumps({
            "evaluated_at": "2026-10-30T14:05:00Z",
            "review_list": [],
            "observations": [_obs("o1_bench", 10, "bench_confirmed", fixture_ids=[101], dimension="selection")],
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "injury_triage",
            "--target_gw",
            "10",
            "--horizon",
            "3",
            "--observations-file",
            str(obs1_existing_path),
            "--parent-evidence-file",
            str(ev0_path),
            "--emit-evidence",
            str(ev1_existing_path),
            "--output",
            str(out_csv),
            "--json",
        ],
    )
    cli.main()
    res1_existing = json.loads(capsys.readouterr().out)
    assert res1_existing["revision"] == 1
    assert res1_existing["csv_changed"] is True
    ev1_ex_obj = json.loads(ev1_existing_path.read_text(encoding="utf-8"))
    assert ev1_ex_obj["reviewed_player_ids"] == [10]
    assert [o["id"] for o in ev1_ex_obj["observations"]] == ["o1", "o1_bench"]

    # Case C: Append solution_player 12 with no_change relative to rev-0 -> CSV digest unchanged (csv_changed=False)
    # Re-compile rev-0 baseline first so out_csv holds res0 digest
    monkeypatch.setattr(
        "sys.argv",
        ["injury_triage", "--target_gw", "10", "--horizon", "3", "--evidence-file", str(ev0_path), "--output", str(out_csv), "--json"],
    )
    cli.main()
    _ = capsys.readouterr()

    obs1_noop_path = tmp_path / "obs_rev1_noop.json"
    ev1_noop_path = tmp_path / "evidence_rev1_noop.json"
    obs1_noop_path.write_text(
        json.dumps({
            "evaluated_at": "2026-10-30T14:06:00Z",
            "review_list": [{"player_id": 12, "search": "complete", "added_for": "solution_player"}],
            "observations": [],
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "injury_triage",
            "--target_gw",
            "10",
            "--horizon",
            "3",
            "--observations-file",
            str(obs1_noop_path),
            "--parent-evidence-file",
            str(ev0_path),
            "--emit-evidence",
            str(ev1_noop_path),
            "--output",
            str(out_csv),
            "--json",
        ],
    )
    cli.main()
    res1_noop = json.loads(capsys.readouterr().out)
    assert res1_noop["revision"] == 1
    assert res1_noop["csv_changed"] is False
    assert res1_noop["compiled_digest"] == res0["compiled_digest"]
    ev1_noop_obj = json.loads(ev1_noop_path.read_text(encoding="utf-8"))
    assert ev1_noop_obj["parent_digest"] == parent_sha
    assert ev1_noop_obj["reviewed_player_ids"] == [10, 12]
    assert [o["id"] for o in ev1_noop_obj["observations"]] == ["o1"]

    # Case D: Append solution_player 20 clearing fixture 201 -> CSV digest changes (csv_changed=True)
    obs1_chg_path = tmp_path / "obs_rev1_chg.json"
    ev1_chg_path = tmp_path / "evidence_rev1_chg.json"
    obs1_chg_path.write_text(
        json.dumps({
            "evaluated_at": "2026-10-30T14:10:00Z",
            "review_list": [{"player_id": 20, "search": "complete", "added_for": "solution_player"}],
            "observations": [
                _obs(
                    "o2",
                    20,
                    "available_for_selection",
                    source_id="club_official_liverpool",
                    source_url="https://www.liverpoolfc.com/news",
                    fixture_ids=[201],
                )
            ],
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "injury_triage",
            "--target_gw",
            "10",
            "--horizon",
            "3",
            "--observations-file",
            str(obs1_chg_path),
            "--parent-evidence-file",
            str(ev0_path),
            "--emit-evidence",
            str(ev1_chg_path),
            "--output",
            str(out_csv),
            "--json",
        ],
    )
    cli.main()
    res1_chg = json.loads(capsys.readouterr().out)
    assert res1_chg["revision"] == 1
    assert res1_chg["csv_changed"] is True
    assert res1_chg["previous_compiled_digest"] == res0["compiled_digest"]
    assert res1_chg["compiled_digest"] != res0["compiled_digest"]
    assert res1_chg["hard_dnp_exceptions_count"] >= 1
    ev1_chg_obj = json.loads(ev1_chg_path.read_text(encoding="utf-8"))
    assert ev1_chg_obj["parent_digest"] == parent_sha
    assert ev1_chg_obj["reviewed_player_ids"] == [10, 20]
    assert [o["id"] for o in ev1_chg_obj["observations"]] == ["o1", "o2"]


def test_unreviewed_protected_exclusion_survives_base_csv_and_prior_injury_triggers_ramp() -> None:
    players, fixtures, perfs, clubs = _horizon_tables(target_gw=10, horizon=4)
    players_mod = players.copy()
    # Player 10: status='a', gets fixture_ruled_out (injury) on 101, then no_change on 102, 103
    players_mod.loc[players_mod["id"] == 10, ["status", "chance_of_playing_next_round", "news"]] = ["a", 100.0, ""]
    # Player 20: unreviewed status='u' (transferred/unavailable) with positive --base-csv=85.0 -> must stay 0.0
    players_mod.loc[players_mod["id"] == 20, ["status", "chance_of_playing_next_round", "news"]] = ["u", 0.0, "Transferred out"]

    receipt = build_receipt(
        season="2026-27",
        target_gw=10,
        horizon=4,
        evaluated_at="2026-10-30T14:00:00Z",
        deadline_at="2026-10-31T11:00:00Z",
        players_df=players_mod,
        fixtures_df=fixtures,
        clubs_df=clubs,
        review_list=[{"player_id": 10, "search": "complete", "added_for": "initial"}],
        raw_observations=[_obs("o1", 10, "fixture_ruled_out", fixture_ids=[101], absence_reason="injury")],
    )
    compiled = compile_deterministic_minutes(
        receipt=receipt,
        players_df=players_mod,
        fixtures_df=fixtures,
        perfs_df=perfs,
        clubs_df=clubs,
        target_gw=10,
        horizon=4,
        base_csv_map={(20, 10): 85.0, (20, 11): 85.0, (20, 12): 85.0},
        native_fixture_mins_map={(10, 10, 101): 80.0, (10, 12, 102): 80.0, (10, 12, 103): 80.0, (10, 13, 104): 80.0},
    )
    # Unreviewed status='u' stays 0.0m despite --base-csv=85.0
    assert compiled.fixture_minutes[(20, 10, 201)] == 0.0
    assert compiled.fixture_minutes[(20, 11, 202)] == 0.0
    assert compiled.fixture_minutes[(20, 12, 102)] == 0.0

    # Player 10 enters 20 -> 65 -> steady ramp after fixture 101 injury exclusion even though 102/103 are no_change
    assert compiled.fixture_minutes[(10, 10, 101)] == 0.0
    assert compiled.fixture_minutes[(10, 12, 102)] == pytest.approx(20.0)
    assert compiled.fixture_minutes[(10, 12, 103)] == pytest.approx(65.0)
    assert compiled.fixture_minutes[(10, 13, 104)] >= 86.0

    # Unreviewed undated status='i' falls through to Tier 3 SP_Soft_Shield_M1 (not Tier 2 20->65 ramp)
    players_undated = players.copy()
    players_undated.loc[players_undated["id"] == 10, ["status", "chance_of_playing_next_round", "news"]] = ["a", 100.0, ""]
    players_undated.loc[players_undated["id"] == 20, ["status", "chance_of_playing_next_round", "news"]] = ["i", 0.0, "Unknown return date"]
    receipt_u = build_receipt(
        season="2026-27",
        target_gw=10,
        horizon=4,
        evaluated_at="2026-10-30T14:00:00Z",
        deadline_at="2026-10-31T11:00:00Z",
        players_df=players_undated,
        fixtures_df=fixtures,
        clubs_df=clubs,
        review_list=[{"player_id": 10, "search": "complete", "added_for": "initial"}],
        raw_observations=[],
    )
    compiled_u = compile_deterministic_minutes(
        receipt=receipt_u,
        players_df=players_undated,
        fixtures_df=fixtures,
        perfs_df=perfs,
        clubs_df=clubs,
        target_gw=10,
        horizon=4,
    )
    assert compiled_u.provenance[(20, 11, 202)] == "tier3_layer2_shield"

"""Tests for live-football-data allowlist, public observations, and two-device sync (2B.1, 2B.2)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from features.live_snapshot import stage_and_publish_official_snapshot
from features.live_sync import (
    COMPACTION_SOFT_LIMIT_BYTES,
    MIGRATION_PACK_LIMIT_BYTES,
    PendingObservationOutbox,
    default_expiry_utc,
    evaluate_branch_health,
    hydrate_device_inputs,
    merge_observations,
    supersede_club_scoped_on_transfer,
    validate_live_branch_paths,
    write_observation_file,
)
from features.season_archive import OFFICIAL_PROCESSED_FILES


def _make_obs(
    obs_id: str,
    *,
    player_code: int = 10010,
    player_id: int = 10,
    club_id: int = 1,
    claim_type: str = "injury",
    status: str = "active",
    supersedes_id: str | None = None,
    expires_at: str = "2026-12-30T12:00:00Z",
    value: str = "out",
    gw: int | None = 18,
    fixture_id: int | None = 180,
) -> dict[str, Any]:
    return {
        "observation_id": obs_id,
        "player_code": player_code,
        "player_id": player_id,
        "club_id": club_id,
        "fixture_scope": {"season": "2026-27", "gw": gw, "fixture_id": fixture_id},
        "source_url": "https://www.arsenal.com/news/team-update",
        "source_name": "arsenal_official",
        "published_at": "2026-12-23T10:00:00Z",
        "retrieved_at": "2026-12-23T10:05:00Z",
        "claim_type": claim_type,
        "value": value,
        "expires_at": expires_at,
        "status": status,
        "supersedes_id": supersedes_id,
    }


def _publish_fixture_snapshot(root: Path, tmp_path: Path, ts: datetime, *, chance: int = 100, season: str = "2026-27") -> str:
    processed = tmp_path / f"proc_{int(ts.timestamp())}_{chance}"
    processed.mkdir(parents=True, exist_ok=True)
    for name in OFFICIAL_PROCESSED_FILES:
        pd.DataFrame({"id": [10]}).to_parquet(processed / name, index=False)
    bootstrap = {
        "events": [{"id": 18, "deadline_time": (ts + timedelta(hours=24)).isoformat(), "is_next": True}],
        "elements": [{"id": 10, "code": 10010, "team": 1, "element_type": 3, "now_cost": 100, "status": "a", "chance_of_playing_next_round": chance}],
    }
    fixtures = [{"id": 180, "event": 18, "team_h": 1, "team_a": 2, "kickoff_time": (ts + timedelta(hours=28)).isoformat(), "finished": False}]
    summaries = {10: {"history": []}}
    res = stage_and_publish_official_snapshot(
        root,
        season=season,
        processed_dir=processed,
        bootstrap=bootstrap,
        fixtures=fixtures,
        element_summaries=summaries,
        observed_at=ts,
        validated_at=ts,
        producing_sha="sha",
        producing_run_id="run",
    )
    return res.snapshot_id


def test_branch_health_and_allowlist_guard() -> None:
    assert evaluate_branch_health(50 * 1024 * 1024, 2.0) == {
        "needs_compaction": False,
        "needs_object_storage_migration": False,
    }
    assert evaluate_branch_health(COMPACTION_SOFT_LIMIT_BYTES, 2.0)["needs_compaction"] is True
    assert evaluate_branch_health(MIGRATION_PACK_LIMIT_BYTES, 2.0)["needs_object_storage_migration"] is True
    assert evaluate_branch_health(1024, 16.0)["needs_object_storage_migration"] is True

    allowed = [
        "official/latest_official.json",
        "planner_prep/latest_planner_prep.json",
        "observations/2026-27/obs_1.json",
    ]
    assert validate_live_branch_paths(allowed) == []

    bad_paths = [
        "me.json",
        "my_team_123.json",
        "data/external/solio/2026-27/gw18.csv",
        "observations/2026-27/user_picks.json",
        "validation-evidence/slate.json",
        "availability-snapshots/latest.json",
        "official/snapshots/s1/element_summary_10.json",
    ]
    violations = validate_live_branch_paths(bad_paths)
    assert len(violations) == len(bad_paths)

    payload_violations = validate_live_branch_paths(
        ["observations/2026-27/obs_bad.json"],
        payloads={"observations/2026-27/obs_bad.json": {"entry_id": 12345, "token": "secret"}},
    )
    assert len(payload_violations) == 2


def test_observation_expiry_withdrawal_transfer_and_conflict_merge(tmp_path: Path) -> None:
    now = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
    kickoff = now + timedelta(days=2)
    assert default_expiry_utc("role", observed_at=now, fixture_kickoff_utc=kickoff) == kickoff
    assert default_expiry_utc("injury", observed_at=now) == now + timedelta(days=14)

    obs_orig = _make_obs("obs_1", claim_type="injury", value="out")
    obs_withdraw = _make_obs("obs_2", claim_type="retraction", status="withdrawn", supersedes_id="obs_1")
    obs_expired = _make_obs("obs_exp", expires_at=(now - timedelta(minutes=1)).isoformat())
    obs_a = _make_obs("obs_a", player_code=20020, claim_type="role", value="starter")
    obs_b = _make_obs("obs_b", player_code=20020, claim_type="role", value="bench")

    p1 = write_observation_file(tmp_path / "observations", obs_orig)
    assert p1.name == "obs_1.json"
    with pytest.raises(FileExistsError, match="immutable"):
        write_observation_file(tmp_path / "observations", obs_orig)
    with pytest.raises(ValueError, match="Conflicting duplicate"):
        merge_observations([obs_orig, {**obs_orig, "value": "fit"}], now_utc=now)
    assert validate_live_branch_paths(["observations/bad-season/obs_1.json"]) != []

    # Order independence: withdrawn supersedes original regardless of input order
    merged_1 = merge_observations([obs_orig, obs_withdraw, obs_expired, obs_a, obs_b], now_utc=now)
    merged_2 = merge_observations([obs_b, obs_expired, obs_withdraw, obs_orig, obs_a], now_utc=now)
    assert merged_1.active_observations_digest == merged_2.active_observations_digest
    active_ids = {o["observation_id"] for o in merged_1.active}
    assert "obs_1" not in active_ids
    assert "obs_exp" not in active_ids
    assert active_ids == {"obs_a", "obs_b"}
    assert merged_1.conflict_count == 1
    assert all(o["conflict"] is True for o in merged_1.active)

    # Club transfer supersedes club-scoped role/fixture observations, keeps injury continuity
    transferred = supersede_club_scoped_on_transfer(
        [_make_obs("r1", claim_type="role", club_id=1), _make_obs("i1", claim_type="injury", club_id=1)],
        player_code=10010,
        new_club_id=5,
        observed_at=now,
    )
    by_id = {o["observation_id"]: o for o in transferred}
    assert by_id["r1"]["status"] == "superseded"
    assert by_id["r1"]["supersede_reason"] == "club_transfer"
    assert by_id["i1"]["status"] == "active"


def test_outbox_clear_cannot_escape_its_directory(tmp_path: Path) -> None:
    neighboring_file = tmp_path / "neighbor.json"
    neighboring_file.write_text("{}", encoding="utf-8")
    outbox = PendingObservationOutbox(tmp_path / "outbox")
    outbox.outbox_dir.mkdir()
    with pytest.raises(ValueError, match="Invalid observation_id"):
        outbox.clear("../neighbor")
    assert neighboring_file.exists()


def test_bad_expiry_does_not_remove_valid_fact() -> None:
    now = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
    valid = _make_obs("valid")
    invalid = {**_make_obs("invalid"), "expires_at": "invalid", "supersedes_id": "valid"}
    merged = merge_observations([valid, invalid], now_utc=now)
    assert [row["observation_id"] for row in merged.active] == ["valid"]
    assert merged.audit[0]["effective_status"] == "invalid_expiry"


def test_hydrate_cli_stages_official_tables_with_local_squad(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from commands import sync_live_data

    remote = tmp_path / "remote"
    _publish_fixture_snapshot(remote, tmp_path, datetime.now(UTC) - timedelta(minutes=5))
    local = tmp_path / "data" / "processed"
    local.mkdir(parents=True)
    (local / "user_picks.parquet").write_bytes(b"local squad")
    monkeypatch.setattr(sync_live_data, "ROOT", tmp_path)
    planner = tmp_path / "planner"
    assert sync_live_data.main([
        "hydrate", "--remote-root", str(remote), "--cache-root", str(tmp_path / "cache"),
        "--season", "2026-27", "--planner-dir", str(planner),
    ]) == 0
    assert (planner / "user_picks.parquet").read_bytes() == b"local squad"
    assert (planner / "players.parquet").is_file()
    assert (planner / "planner_hydration.json").is_file()


def test_two_device_hydration_parity_recovery_and_outbox(tmp_path: Path) -> None:
    now = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
    remote = tmp_path / "remote"
    snap_id = _publish_fixture_snapshot(remote, tmp_path, now - timedelta(minutes=30))
    write_observation_file(remote / "observations", _make_obs("obs_shared", claim_type="role", value="starter"))

    cache_a = tmp_path / "cache_a"
    cache_b = tmp_path / "cache_b"
    outbox = PendingObservationOutbox(tmp_path / "pending")

    res_a = hydrate_device_inputs(remote, cache_a, active_season="2026-27", now_utc=now, online=True)
    res_b = hydrate_device_inputs(remote, cache_b, active_season="2026-27", now_utc=now, online=True, pending_outbox=outbox)
    assert res_a.digest.hydration_status == "fresh"
    assert res_a.digest.official_snapshot_id == snap_id
    assert res_a.digest.official_snapshot_id == res_b.digest.official_snapshot_id
    assert res_a.digest.semantic_content_hash == res_b.digest.semantic_content_hash
    assert res_a.digest.active_observations_digest == res_b.digest.active_observations_digest

    # Failed upload outbox is queued and counted on next run
    outbox.enqueue(_make_obs("obs_local_pending", player_code=30030, claim_type="injury"))
    res_b2 = hydrate_device_inputs(remote, cache_b, active_season="2026-27", now_utc=now, online=True, pending_outbox=outbox)
    assert res_b2.digest.pending_local_count == 1
    outbox.clear("obs_local_pending")
    assert outbox.load() == []

    # Offline with verified local cache serves last known good with stale_offline warning
    offline_res = hydrate_device_inputs(None, cache_a, active_season="2026-27", now_utc=now + timedelta(hours=5), online=False)
    assert offline_res.digest.hydration_status == "stale_offline"
    assert offline_res.digest.last_known_good_snapshot_id == snap_id

    # Offline with empty cache stops hard
    with pytest.raises(RuntimeError, match="no valid"):
        hydrate_device_inputs(None, tmp_path / "empty_cache", active_season="2026-27", now_utc=now, online=False)

    # Stale remote while online triggers local_fallback
    stale_res = hydrate_device_inputs(remote, cache_a, active_season="2026-27", now_utc=now + timedelta(hours=3), online=True)
    assert stale_res.digest.hydration_status == "local_fallback"

    # Wrong season remote rejected cleanly
    wrong_season_remote = tmp_path / "wrong_season"
    _publish_fixture_snapshot(wrong_season_remote, tmp_path, now - timedelta(minutes=10), season="2025-26")
    with pytest.raises(ValueError, match="season"):
        hydrate_device_inputs(wrong_season_remote, tmp_path / "fresh_cache", active_season="2026-27", now_utc=now, online=False)

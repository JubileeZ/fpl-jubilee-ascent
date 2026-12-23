"""Tests for shared Official FPL snapshot, two-hash contract, and freshness rules (2A.1, 2A.2)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from features.live_snapshot import (
    SCHEMA_VERSION,
    SnapshotValidationError,
    evaluate_freshness,
    needs_full_element_summary_fetch,
    publish_planner_prep,
    semantic_content_hash,
    stage_and_publish_official_snapshot,
    validate_snapshot_for_consumer,
)
from features.season_archive import OFFICIAL_PROCESSED_FILES


def _sample_bootstrap(*, total_players: int = 10_000_000, transfers_in: int = 500, chance: int = 100, news: str = "") -> dict[str, Any]:
    return {
        "total_players": total_players,
        "events": [
            {
                "id": 18,
                "deadline_time": "2026-12-26T11:00:00Z",
                "finished": False,
                "data_checked": False,
                "is_current": False,
                "is_next": True,
            }
        ],
        "teams": [{"id": 1, "code": 3, "name": "Arsenal", "short_name": "ARS"}],
        "elements": [
            {
                "id": 10,
                "code": 10010,
                "team": 1,
                "element_type": 3,
                "web_name": "Saka",
                "now_cost": 100,
                "status": "a",
                "chance_of_playing_next_round": chance,
                "news": news,
                "total_points": 95,
                "minutes": 1200,
                "starts": 14,
                "selected_by_percent": "42.7",
                "selected_rank": 4,
                "selected_rank_type": 1,
                "transfers_in": transfers_in,
                "transfers_in_event": 99,
                "transfers_out": 200,
                "transfers_out_event": 12,
                "ep_this": "6.2",
                "ep_next": "6.5",
            }
        ],
    }


def _sample_fixtures(*, kickoff: str = "2026-12-26T15:00:00Z", finished: bool = False, home_score: int | None = None) -> list[dict[str, Any]]:
    return [
        {
            "id": 180,
            "event": 18,
            "team_h": 1,
            "team_a": 2,
            "kickoff_time": kickoff,
            "started": False,
            "finished": finished,
            "finished_provisional": False,
            "team_h_score": home_score,
            "team_a_score": None,
            "team_h_difficulty": 2,
            "team_a_difficulty": 4,
            "stats": [],
        }
    ]


def _sample_summaries(minutes: int = 90) -> dict[int, dict[str, Any]]:
    return {
        10: {
            "history": [
                {"fixture": 170, "round": 17, "minutes": minutes, "total_points": 8, "goals_scored": 1}
            ]
        }
    }


def _write_official_parquets(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name in OFFICIAL_PROCESSED_FILES:
        if name == "price_history.parquet":
            pd.DataFrame({"player_id": [10], "now_cost": [100], "captured_at": [pd.Timestamp("2026-12-23T00:00:00Z")]}).to_parquet(directory / name, index=False)
        else:
            pd.DataFrame({"id": [10]}).to_parquet(directory / name, index=False)


def test_semantic_content_hash_ignores_volatile_counters_and_detects_real_changes() -> None:
    b1 = _sample_bootstrap(total_players=10_000_000, transfers_in=500)
    b2 = _sample_bootstrap(total_players=10_500_000, transfers_in=999_999)
    b2["elements"][0]["selected_by_percent"] = "49.1"
    b2["elements"][0]["selected_rank"] = 1
    b2["elements"][0]["ep_next"] = "9.9"
    fixtures = _sample_fixtures()
    summaries = _sample_summaries()

    assert semantic_content_hash(b1, fixtures, summaries) == semantic_content_hash(b2, fixtures, summaries)

    b3 = _sample_bootstrap(chance=75, news="Knock in training")
    assert semantic_content_hash(b1, fixtures, summaries) != semantic_content_hash(b3, fixtures, summaries)

    f_postponed = _sample_fixtures(kickoff="2026-12-27T15:00:00Z")
    assert semantic_content_hash(b1, fixtures, summaries) != semantic_content_hash(b1, f_postponed, summaries)

    s_changed = _sample_summaries(minutes=45)
    assert semantic_content_hash(b1, fixtures, summaries) != semantic_content_hash(b1, fixtures, s_changed)


def test_freshness_ttls_deadline_window_replay_force_and_overdue_alerts() -> None:
    now = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)
    far_deadline = now + timedelta(hours=24)
    near_deadline = now + timedelta(hours=2)

    pointer_3h = {
        "validated_at": (now - timedelta(hours=3)).isoformat(),
        "last_verified_at": (now - timedelta(hours=1)).isoformat(),
    }
    assert evaluate_freshness(
        pointer_3h, consumer="site_scheduled", now_utc=now, next_deadline_utc=far_deadline
    ).is_fresh is True
    assert evaluate_freshness(
        pointer_3h, consumer="site_scheduled", now_utc=now, next_deadline_utc=near_deadline
    ).is_fresh is False
    assert evaluate_freshness(
        pointer_3h, consumer="planner", now_utc=now, next_deadline_utc=far_deadline
    ).is_fresh is False

    pointer_45m = {
        "validated_at": (now - timedelta(minutes=45)).isoformat(),
        "last_verified_at": (now - timedelta(minutes=45)).isoformat(),
    }
    assert evaluate_freshness(
        pointer_45m, consumer="planner", now_utc=now, next_deadline_utc=far_deadline
    ).is_fresh is True
    assert evaluate_freshness(
        pointer_45m, consumer="planner", now_utc=now, next_deadline_utc=near_deadline
    ).is_fresh is False

    pointer_13h = {
        "validated_at": (now - timedelta(hours=13)).isoformat(),
        "last_verified_at": (now - timedelta(hours=13)).isoformat(),
    }
    replay = evaluate_freshness(
        pointer_13h,
        consumer="site_replay",
        now_utc=now,
        next_deadline_utc=near_deadline,
        last_site_published_at=now - timedelta(hours=1),
    )
    assert replay.should_fetch is False
    assert replay.preserves_original_validated_at is True
    assert replay.ingestion_overdue is True
    assert replay.site_publish_overdue is False

    forced = evaluate_freshness(
        pointer_45m,
        consumer="site_force_fetch",
        now_utc=now,
        next_deadline_utc=far_deadline,
        last_site_published_at=now - timedelta(hours=14),
    )
    assert forced.should_fetch is True
    assert forced.site_publish_overdue is True
    assert forced.ingestion_overdue is False


def test_probe_escalation_only_on_match_history_roster_cold_start_or_force() -> None:
    b1 = _sample_bootstrap()
    f1 = _sample_fixtures()

    # Pure news / price / future postponement stays 2-request delta
    b_news = _sample_bootstrap(chance=50, news="Hamstring doubt")
    f_postponed = _sample_fixtures(kickoff="2026-12-27T17:30:00Z")
    assert needs_full_element_summary_fetch(b1, f1, b_news, f_postponed, has_prior_summaries=True) is False

    # Finished / score change escalates
    f_finished = _sample_fixtures(finished=True, home_score=2)
    assert needs_full_element_summary_fetch(b1, f1, b1, f_finished, has_prior_summaries=True) is True

    # New player ID escalates
    b_new = _sample_bootstrap()
    b_new["elements"].append({**b_new["elements"][0], "id": 11, "code": 10011})
    assert needs_full_element_summary_fetch(b1, f1, b_new, f1, has_prior_summaries=True) is True

    # Cold start & force_fetch escalate
    assert needs_full_element_summary_fetch(b1, f1, b1, f1, has_prior_summaries=False) is True
    assert needs_full_element_summary_fetch(b1, f1, b1, f1, has_prior_summaries=True, force_fetch=True) is True


def test_stage_publish_unchanged_monotonic_prune_and_corruption_rejection(tmp_path: Path) -> None:
    root = tmp_path / "live"
    processed = tmp_path / "processed"
    _write_official_parquets(processed)
    t0 = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
    b = _sample_bootstrap()
    f = _sample_fixtures()
    s = _sample_summaries()

    r1 = stage_and_publish_official_snapshot(
        root,
        season="2026-27",
        processed_dir=processed,
        bootstrap=b,
        fixtures=f,
        element_summaries=s,
        observed_at=t0,
        validated_at=t0,
        producing_sha="sha1",
        producing_run_id="run1",
    )
    assert r1.status == "published"
    manifest_dir = root / "official" / "snapshots" / r1.snapshot_id
    assert (manifest_dir / "bootstrap_static.json.gz").is_file()
    assert (manifest_dir / "fixtures_all.json.gz").is_file()
    assert not any(p.name.startswith("element_summary_") for p in manifest_dir.iterdir())

    # Unchanged semantic hash (volatile traffic changed) advances last_verified_at only
    b_volatile = _sample_bootstrap(total_players=11_111_111, transfers_in=777)
    t1 = t0 + timedelta(hours=1)
    r_unchanged = stage_and_publish_official_snapshot(
        root,
        season="2026-27",
        processed_dir=processed,
        bootstrap=b_volatile,
        fixtures=f,
        element_summaries=s,
        observed_at=t1,
        validated_at=t1,
        producing_sha="sha2",
        producing_run_id="run2",
    )
    assert r_unchanged.status == "unchanged_verified"
    assert r_unchanged.snapshot_id == r1.snapshot_id

    # Stale overlapping writer rejected monotonically
    b_stale = _sample_bootstrap(chance=0, news="Old")
    r_stale = stage_and_publish_official_snapshot(
        root,
        season="2026-27",
        processed_dir=processed,
        bootstrap=b_stale,
        fixtures=f,
        element_summaries=s,
        observed_at=t0 - timedelta(minutes=5),
        validated_at=t0 - timedelta(minutes=5),
        producing_sha="sha0",
        producing_run_id="run0",
    )
    assert r_stale.status == "rejected_stale_writer"

    # Publish 3 more distinct snapshots -> retains only max_retained=3
    last_id = r1.snapshot_id
    for idx, chance in enumerate((75, 50, 25), start=2):
        ts = t0 + timedelta(hours=idx)
        res = stage_and_publish_official_snapshot(
            root,
            season="2026-27",
            processed_dir=processed,
            bootstrap=_sample_bootstrap(chance=chance),
            fixtures=f,
            element_summaries=s,
            observed_at=ts,
            validated_at=ts,
            producing_sha=f"sha{idx}",
            producing_run_id=f"run{idx}",
            max_retained=3,
        )
        assert res.status == "published"
        last_id = res.snapshot_id
    retained = sorted(p.name for p in (root / "official" / "snapshots").iterdir() if p.is_dir())
    assert len(retained) == 3
    assert last_id in retained

    # Independent planner prep pointer does not modify latest_official.json
    official_before = (root / "official" / "latest_official.json").read_text(encoding="utf-8")
    prep_ptr = publish_planner_prep(
        root,
        official_snapshot_id=last_id,
        prep_sha="prep123",
        payload={"alerts": []},
        generated_at=t0 + timedelta(hours=5),
    )
    assert prep_ptr.is_file()
    assert (root / "official" / "latest_official.json").read_text(encoding="utf-8") == official_before

    # Consumer validation accepts valid snapshot, rejects wrong season & corrupt hash
    loaded = validate_snapshot_for_consumer(root, last_id, expected_season="2026-27")
    assert loaded["schema_version"] == SCHEMA_VERSION
    with pytest.raises(SnapshotValidationError, match="season"):
        validate_snapshot_for_consumer(root, last_id, expected_season="2025-26")

    corrupt_file = root / "official" / "snapshots" / last_id / "players.parquet"
    corrupt_file.write_bytes(b"corrupted")
    with pytest.raises(SnapshotValidationError, match="hash"):
        validate_snapshot_for_consumer(root, last_id, expected_season="2026-27")


def test_pruning_never_removes_inflight_staging_directory(tmp_path: Path) -> None:
    root = tmp_path / "live"
    processed = tmp_path / "processed"
    _write_official_parquets(processed)
    staging = root / "official" / "snapshots" / ".staging-inflight-123"
    staging.mkdir(parents=True)
    t0 = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
    for idx, chance in enumerate((100, 75, 50, 25)):
        ts = t0 + timedelta(hours=idx)
        stage_and_publish_official_snapshot(
            root,
            season="2026-27",
            processed_dir=processed,
            bootstrap=_sample_bootstrap(chance=chance),
            fixtures=_sample_fixtures(),
            element_summaries=_sample_summaries(),
            observed_at=ts,
            validated_at=ts,
            producing_sha=f"sha{idx}",
            producing_run_id=f"run{idx}",
            max_retained=3,
        )
    assert staging.is_dir()

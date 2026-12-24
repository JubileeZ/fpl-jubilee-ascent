"""Tests for shared-observation admission, blinded audit scoring, and session audit/rollback (2C.1, 2C.3–2C.5)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
import hashlib
import json
from pathlib import Path

from features.availability_evidence import SourceEntry, SourceRegistry
from features.live_review_audit import (
    SessionAuditStore,
    admit_shared_observations_for_receipt,
    allows_paired_rival_change,
    score_blinded_audit,
)


def _registry() -> SourceRegistry:
    entry_t1 = SourceEntry(
        source_id="arsenal_official",
        tier=1,
        kind="official_club",
        publisher="Arsenal FC",
        author=None,
        allowed_hosts=("www.arsenal.com",),
        club_scope=("ARS",),
        competition_scope=("PL",),
        valid_from=date(2026, 1, 1),
        valid_to=None,
    )
    entry_lineup = SourceEntry(
        source_id="premier_league_lineup",
        tier=1,
        kind="official_lineup",
        publisher="Premier League",
        author=None,
        allowed_hosts=("www.premierleague.com",),
        club_scope="all",
        competition_scope=("PL",),
        valid_from=date(2026, 1, 1),
        valid_to=None,
    )
    return SourceRegistry(
        source_policy_version="1.0",
        sources={"arsenal_official": entry_t1, "premier_league_lineup": entry_lineup},
        digest="0" * 64,
    )


def test_admit_shared_observations_and_one_sided_rival_boundary() -> None:
    now = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
    deadline = now + timedelta(hours=4)
    reg = _registry()

    obs_valid = {
        "observation_id": "o1",
        "player_id": 10,
        "source_name": "arsenal_official",
        "source_url": "https://www.arsenal.com/news/1",
        "origin_id": "presser_1",
        "published_at": (now - timedelta(hours=2)).isoformat(),
        "stated_at": (now - timedelta(hours=3)).isoformat(),
        "status": "active",
        "conflict": False,
        "expires_at": (now + timedelta(days=2)).isoformat(),
    }
    obs_stale = {**obs_valid, "observation_id": "o_stale", "published_at": (now - timedelta(hours=80)).isoformat(), "stated_at": (now - timedelta(hours=80)).isoformat()}
    obs_conflict = {**obs_valid, "observation_id": "o_conflict", "conflict": True}
    obs_withdrawn = {**obs_valid, "observation_id": "o_withdrawn", "status": "withdrawn"}
    obs_dup_origin = {**obs_valid, "observation_id": "o_dup"}
    obs_unknown_src = {**obs_valid, "observation_id": "o_bad_src", "source_name": "random_blog", "origin_id": "blog_1"}

    res = admit_shared_observations_for_receipt(
        [obs_valid, obs_stale, obs_conflict, obs_withdrawn, obs_dup_origin, obs_unknown_src],
        registry=reg,
        evaluated_at=now,
        deadline_at=deadline,
    )
    assert [o["observation_id"] for o in res.admitted] == ["o1"]
    assert set(res.quarantined_ids) == {"o_stale", "o_conflict", "o_bad_src"}
    assert res.excluded_ids == ["o_withdrawn"]
    assert res.deduplicated_ids == ["o_dup"]

    # One-sided evidence boundary (2C.3)
    assert allows_paired_rival_change(source_kind="beat_reporter", is_single_slot_gkp=False) is False
    assert allows_paired_rival_change(source_kind="official_club", is_single_slot_gkp=False) is False
    assert allows_paired_rival_change(source_kind="official_lineup", is_single_slot_gkp=False) is True
    assert allows_paired_rival_change(source_kind="official_club", is_single_slot_gkp=True) is True


def test_blinded_audit_verdict_reverts_on_role_loss_regression_or_protected_drop() -> None:
    scoring_key = [
        {"player_id": 1, "gw": 18, "in_v2": True, "in_legacy": False, "weight": 1.0},
        {"player_id": 2, "gw": 18, "in_v2": True, "in_legacy": False, "weight": 1.0},
        {"player_id": 3, "gw": 18, "in_v2": False, "in_legacy": True, "weight": 1.0},
        {"player_id": 4, "gw": 18, "in_v2": False, "in_legacy": False, "weight": 4.0},
    ]
    adjudications = [
        {"player_id": 1, "gw": 18, "label": "discoverable_gain"},
        {"player_id": 2, "gw": 18, "label": "discoverable_gain"},
        {"player_id": 3, "gw": 18, "label": "discoverable_loss"},
        {"player_id": 4, "gw": 18, "label": "unresolved"},
    ]
    # Even with more total gains (2 vs 0), missing a role loss triggers immediate revert (2C.5).
    regressed = score_blinded_audit(
        adjudications,
        scoring_key,
        protected_expected_ids={10},
        protected_reviewed_ids={10},
    )
    assert regressed.v2_gain_hits == 2.0
    assert regressed.v2_loss_hits == 0.0
    assert regressed.legacy_loss_hits == 1.0
    assert regressed.unresolved_weight == 4.0
    assert regressed.verdict == "revert"


    # Protected drop also triggers immediate revert
    protected_drop = score_blinded_audit(
        [{"player_id": 1, "gw": 18, "label": "discoverable_gain"}],
        [{"player_id": 1, "gw": 18, "in_v2": True, "in_legacy": False, "weight": 1.0}],
        protected_expected_ids={10, 11},
        protected_reviewed_ids={10},
    )
    assert protected_drop.protected_coverage_complete is False
    assert protected_drop.verdict == "revert"

    # Clean win with 100% protected coverage passes
    clean = score_blinded_audit(
        [{"player_id": 1, "gw": 18, "label": "discoverable_gain"}, {"player_id": 3, "gw": 18, "label": "discoverable_loss"}],
        [
            {"player_id": 1, "gw": 18, "in_v2": True, "in_legacy": False, "weight": 1.0},
            {"player_id": 3, "gw": 18, "in_v2": True, "in_legacy": True, "weight": 1.0},
        ],
        protected_expected_ids={10},
        protected_reviewed_ids={10},
    )
    assert clean.verdict == "go"

    # Tied unresolved weight (unresolved_w == total_advantage) holds for audit extension
    tied_unresolved = score_blinded_audit(
        [
            {"player_id": 1, "gw": 18, "label": "discoverable_gain"},
            {"player_id": 2, "gw": 18, "label": "unresolved"},
        ],
        [
            {"player_id": 1, "gw": 18, "in_v2": True, "in_legacy": False, "weight": 1.0},
            {"player_id": 2, "gw": 18, "in_v2": False, "in_legacy": False, "weight": 1.0},
        ],
        protected_expected_ids={10},
        protected_reviewed_ids={10},
    )
    assert tied_unresolved.verdict == "hold"


def test_session_audit_append_only_rev1_max_one_rerun_and_rollback(tmp_path: Path) -> None:
    store = SessionAuditStore(tmp_path / "audit", gw=18)
    store.record_rev0(
        queue_policy="v2",
        hydration_digest={"official_snapshot_id": "s1", "hydration_status": "fresh"},
        unresolved_protected_ids=[],
        receipt_bytes=b'{"rev":0}',
        override_csv_text="player_id,gameweek_id,fixture_id,xmins\n10,18,180,90.0\n",
        solve_payload={"first_action": "hold"},
    )
    # Unchanged override CSV skips rerun
    same_rev = store.record_rev1(
        receipt_bytes=b'{"rev":1,"same":true}',
        override_csv_text="player_id,gameweek_id,fixture_id,xmins\n10,18,180,90.0\n",
    )
    assert same_rev["rerun_allowed"] is False

    # Changed override CSV permits exactly one rerun
    store2 = SessionAuditStore(tmp_path / "audit2", gw=18)
    store2.record_rev0(
        queue_policy="v2",
        hydration_digest={"official_snapshot_id": "s1", "hydration_status": "fresh"},
        unresolved_protected_ids=[],
        receipt_bytes=b'{"rev":0}',
        override_csv_text="player_id,gameweek_id,fixture_id,xmins\n10,18,180,90.0\n",
        solve_payload={"first_action": "hold"},
    )
    changed_rev = store2.record_rev1(
        receipt_bytes=b'{"rev":1,"changed":true}',
        override_csv_text="player_id,gameweek_id,fixture_id,xmins\n10,18,180,0.0\n",
        solve_payload={"first_action": "sell_10"},
    )
    assert changed_rev["rerun_allowed"] is True
    store2.audit_path.unlink()
    assert store2.mark_evidence_expired_post_solve() is True
    rebuilt = json.loads(store2.audit_path.read_bytes())
    assert rebuilt["rev1"] == changed_rev
    assert rebuilt["reruns_executed"] == 1

    # Rollback restores rev0 cleanly without overwriting it
    restored = store2.rollback_to_rev0()
    assert restored["solve"]["first_action"] == "hold"
    assert "10,18,180,90.0" in restored["override_csv"]

    # Append-only guard forbids overwriting rev0 or rev1
    import pytest
    with pytest.raises(FileExistsError, match="append-only"):
        store2.record_rev0(
            queue_policy="v2",
            hydration_digest={},
            unresolved_protected_ids=[],
            receipt_bytes=b"{}",
            override_csv_text="",
            solve_payload={},
        )
    with pytest.raises(FileExistsError, match="append-only"):
        store2.record_rev1(receipt_bytes=b"{}", override_csv_text="")


def test_compiler_fixture_diagnostics_records_external_zero_and_exclusion() -> None:
    import pandas as pd
    from features.minutes_compiler import compile_deterministic_minutes

    players = pd.DataFrame([
        {
            "id": 10,
            "club_id": 1,
            "position_id": 3,
            "status": "a",
            "chance_of_playing_next_round": 100.0,
            "news": "",
            "web_name": "AvailableZero",
        },
        {
            "id": 11,
            "club_id": 1,
            "position_id": 3,
            "status": "i",
            "chance_of_playing_next_round": 0.0,
            "news": "Injured",
            "web_name": "RuledOut",
        },
    ])
    fixtures = pd.DataFrame([
        {
            "id": 180,
            "gameweek_id": 18,
            "home_club_id": 1,
            "away_club_id": 2,
            "kickoff_time": "2026-12-26T15:00:00Z",
            "finished": False,
        }
    ])
    result = compile_deterministic_minutes(
        receipt={"target_gw": 18, "horizon": 1, "resolutions": [], "reviews": []},
        players_df=players,
        fixtures_df=fixtures,
        perfs_df=pd.DataFrame(),
        clubs_df=None,
        target_gw=18,
        horizon=1,
        reference_date=date(2026, 12, 23),
        base_csv_map={(10, 18, 180): 0.0, (11, 18, 180): 85.0},
        verify=False,
    )
    diag_zero = result.fixture_diagnostics[(10, 18, 180)]
    assert diag_zero["external_cell_state"] == "explicit_zero"
    assert diag_zero["fallback_reason"] == "external_zero_fallback"
    diag_excl = result.fixture_diagnostics[(11, 18, 180)]
    assert diag_excl["external_cell_state"] == "positive"
    assert diag_excl["fallback_reason"] == "protected_exclusion_wins"


def test_audit_cli_restores_original_csv_bytes(tmp_path: Path) -> None:
    from commands.sync_live_data import main

    report = tmp_path / "report.json"
    report.write_text(json.dumps({"target_gw": 18, "queue_policy": "v2"}), encoding="utf-8")
    receipt = tmp_path / "receipt.json"
    receipt.write_text(json.dumps({"target_gw": 18, "revision": 0}), encoding="utf-8")
    solution = tmp_path / "solution.json"
    solution.write_text("{}", encoding="utf-8")
    csv = tmp_path / "minutes.csv"
    original = b"ID,xMins\r\n1,90\r\n"
    csv.write_bytes(original)
    proof = tmp_path / "proof.json"
    proof.write_text(json.dumps({"target_gw": 18, "override_csv_sha256": hashlib.sha256(original).hexdigest(),
                                 "solution_sha256": hashlib.sha256(solution.read_bytes()).hexdigest()}), encoding="utf-8")
    root = tmp_path / "audit"
    assert main(["record-audit", "--scouting-report", str(report), "--receipt", str(receipt),
                 "--override-csv", str(csv), "--solution", str(solution), "--solve-proof", str(proof),
                 "--audit-root", str(root)]) == 0
    restored = tmp_path / "restored"
    session_id = hashlib.sha256(report.read_bytes()).hexdigest()
    assert main(["restore-rev0", "--gw", "18", "--session-id", session_id,
                 "--output-dir", str(restored), "--audit-root", str(root)]) == 0
    assert (restored / "xmins_override.csv").read_bytes() == original

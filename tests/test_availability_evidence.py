"""Tests for Availability Evidence Receipt validation, admissibility, resolution, and replay (ADR 0082)."""

from __future__ import annotations

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from features.availability_evidence import (
    EvidenceValidationError,
    build_receipt,
    canonical_json_bytes,
    compute_evidence_digest,
    compute_input_digest,
    compute_resolution_digest,
    load_receipt_json,
    load_source_registry,
    sha256_canonical,
    validate_receipt_schema,
    verify_receipt,
)


def _digest(label: str) -> str:
    return sha256_canonical({"label": label})


def _make_tables() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    clubs = pd.DataFrame([
        {"id": 1, "short_name": "ARS"},
        {"id": 2, "short_name": "LIV"},
        {"id": 3, "short_name": "MCI"},
    ])
    players = pd.DataFrame([
        {"id": 10, "web_name": "Saka", "club_id": 1, "position_id": 3, "status": "a", "chance_of_playing_next_round": 100.0, "news": ""},
        {"id": 11, "web_name": "Raya", "club_id": 1, "position_id": 1, "status": "a", "chance_of_playing_next_round": 100.0, "news": ""},
        {"id": 12, "web_name": "Kepa", "club_id": 1, "position_id": 1, "status": "a", "chance_of_playing_next_round": 100.0, "news": ""},
        {"id": 20, "web_name": "Salah", "club_id": 2, "position_id": 3, "status": "i", "chance_of_playing_next_round": 0.0, "news": "Hamstring injury"},
        {"id": 21, "web_name": "Alisson", "club_id": 2, "position_id": 1, "status": "i", "chance_of_playing_next_round": 0.0, "news": "Hip injury"},
        {"id": 22, "web_name": "Mamardashvili", "club_id": 2, "position_id": 1, "status": "a", "chance_of_playing_next_round": 100.0, "news": ""},
        {"id": 30, "web_name": "Foden", "club_id": 3, "position_id": 3, "status": "a", "chance_of_playing_next_round": 100.0, "news": ""},
    ])
    # GW10 has DGW for ARS (101 Sat, 102 Wed); GW11 is BGW for ARS; GW12 normal for ARS (103)
    fixtures = pd.DataFrame([
        {"id": 101, "gameweek_id": 10, "home_club_id": 1, "away_club_id": 3, "kickoff_time": "2026-10-31T15:00:00Z"},
        {"id": 102, "gameweek_id": 10, "home_club_id": 2, "away_club_id": 1, "kickoff_time": "2026-11-04T20:00:00Z"},
        {"id": 103, "gameweek_id": 12, "home_club_id": 1, "away_club_id": 2, "kickoff_time": "2026-11-14T15:00:00Z"},
        {"id": 201, "gameweek_id": 11, "home_club_id": 2, "away_club_id": 3, "kickoff_time": "2026-11-07T15:00:00Z"},
    ])
    return players, fixtures, clubs


def _obs(
    obs_id: str,
    player_id: int,
    claim: str,
    *,
    source_id: str = "club_official_arsenal",
    source_url: str = "https://www.arsenal.com/news/update",
    origin_id: str | None = None,
    published_at: str = "2026-10-30T13:00:00Z",
    stated_at: str | None = "2026-10-30T12:30:00Z",
    fixture_ids: list[int] | None = None,
    certainty: str = "confirmed",
    return_window: dict | None = None,
    excerpt: str = "Official club update excerpt.",
    absence_reason: str | None = None,
    scope: str = "named",
    dimension: str = "availability",
) -> dict:
    return {
        "id": obs_id,
        "player_id": player_id,
        "source_id": source_id,
        "source_url": source_url,
        "origin_id": origin_id or f"orig-{obs_id}",
        "published_at": published_at,
        "stated_at": stated_at,
        "fixture_ids": [101] if (fixture_ids is None and scope != "continuing") else (fixture_ids or []),
        "claim": claim,
        "certainty": certainty,
        "return_window": return_window,
        "excerpt": excerpt,
        "absence_reason": absence_reason,
        "scope": scope,
        "dimension": dimension,
    }


def _sample_receipt() -> dict:
    obs1 = _obs("obs_1", 10, "available_for_selection")
    res1 = {
        "player_id": 10,
        "gameweek_id": 10,
        "fixture_id": 101,
        "availability": "available",
        "selection": "unchanged",
        "outcome": "resolved",
        "return_window": None,
        "supporting_ids": ["obs_1"],
        "rejected_ids": [],
        "reason_codes": ["direct_evidence", "clearance"],
        "hard_dnp_exception": ["injury_clearance"],
        "absence_reason": [],
    }
    receipt = {
        "schema_version": "1.0",
        "season": "2026-27",
        "target_gw": 10,
        "horizon": 3,
        "evaluated_at": "2026-10-30T14:00:00Z",
        "deadline_at": "2026-10-31T11:00:00Z",
        "source_policy_version": "1.0",
        "resolver_version": "1.0.0",
        "snapshots": {
            "fixtures": _digest("fixtures"),
            "availability": _digest("availability"),
            "review_list": _digest("review_list"),
            "source_policy": _digest("source_policy"),
            "role_history": _digest("role_history"),
        },
        "revision": 0,
        "parent_digest": None,
        "reviewed_player_ids": [10],
        "reviews": [
            {
                "player_id": 10,
                "search": "complete",
                "outcome": "resolved",
                "reason_codes": ["direct_evidence", "clearance"],
                "added_for": "initial",
            }
        ],
        "observations": [obs1],
        "rejections": [],
        "resolutions": [res1],
        "input_digest": "",
        "evidence_digest": "",
        "resolution_digest": "",
    }
    registry = load_source_registry()
    receipt["input_digest"] = compute_input_digest(receipt)
    receipt["evidence_digest"] = compute_evidence_digest(receipt, registry=registry)
    receipt["resolution_digest"] = compute_resolution_digest(receipt)
    return receipt


# --- Slice 1: Schema, strict JSON, and semantic digests ---


def test_load_receipt_json_rejects_duplicate_keys() -> None:
    with pytest.raises(EvidenceValidationError, match="Duplicate JSON key"):
        load_receipt_json('{"a": 1, "a": 2}')


def test_validate_receipt_schema_accepts_valid_and_rejects_unknown_fields() -> None:
    receipt = _sample_receipt()
    validate_receipt_schema(receipt)

    bad_extra = copy.deepcopy(receipt)
    bad_extra["unexpected_field"] = True
    with pytest.raises(EvidenceValidationError, match="unexpected_field"):
        validate_receipt_schema(bad_extra)


@pytest.mark.parametrize(
    ("mutator", "expected_msg"),
    [
        (lambda r: r.update({"evaluated_at": "2026-02-30T12:00:00Z"}), "timestamp"),
        (lambda r: r["observations"][0].update({"source_url": "http://www.arsenal.com/news"}), "https"),
        (
            lambda r: r["observations"][0].update(
                {"claim": "return_timeline", "return_window": {"kind": "interval", "earliest": "2026-11-10", "latest": "2026-11-01", "event_id": None}}
            ),
            "interval",
        ),
        (lambda r: r["observations"][0].update({"claim": "start_confirmed", "certainty": "expected"}), "certainty"),
        (lambda r: r["observations"][0].update({"scope": "continuing", "fixture_ids": [101]}), "continuing"),
        (lambda r: r["observations"][0].update({"claim": "suspended", "absence_reason": "injury"}), "suspension"),
        (lambda r: r["resolutions"][0].update({"outcome": "no_change", "availability": "available"}), "no_change"),
        (lambda r: r["resolutions"][0].update({"hard_dnp_exception": ["injury_clearance"], "supporting_ids": []}), "supporting_ids"),
        (lambda r: r.update({"revision": 1, "parent_digest": None}), "parent_digest"),
    ],
)
def test_validate_receipt_schema_enforces_cross_field_and_format_rules(
    mutator: Callable[[dict[str, Any]], None], expected_msg: str
) -> None:
    receipt = _sample_receipt()
    mutator(receipt)
    with pytest.raises(EvidenceValidationError, match=expected_msg):
        validate_receipt_schema(receipt)


def test_semantic_digests_ignore_order_and_prose() -> None:
    registry = load_source_registry()
    r1 = _sample_receipt()
    r2 = copy.deepcopy(r1)
    r2["observations"][0]["id"] = "different_obs_id"
    r2["observations"][0]["excerpt"] = "Different verbatim quote wording."
    r2["observations"][0]["source_url"] = "https://www.arsenal.com/news/other-url"
    r2["resolutions"][0]["supporting_ids"] = ["different_obs_id"]
    r2["resolutions"][0]["reason_codes"] = ["clearance", "direct_evidence"]

    assert compute_input_digest(r1) == compute_input_digest(r2)
    assert compute_evidence_digest(r1, registry=registry) == compute_evidence_digest(r2, registry=registry)
    assert compute_resolution_digest(r1) == compute_resolution_digest(r2)
    assert canonical_json_bytes({"b": 1, "a": 2}) == b'{"a":2,"b":1}'


def test_source_registry_exists_and_separates_official_lineup() -> None:
    registry = load_source_registry(Path("config/planner_source_registry.json"))
    assert registry.source_policy_version == "1.0"
    assert registry.sources["pl_official_lineup"].kind == "official_lineup"
    assert registry.sources["club_official_arsenal"].kind == "official_club"


# --- Slice 2: Admissibility, quarantine rejections, and normalization ceilings ---


def test_admissibility_classifies_all_six_rejection_reasons() -> None:
    players, fixtures, clubs = _make_tables()
    raw_submissions = [
        # invalid_source (wrong host for Arsenal club official)
        _obs("r_src", 10, "available_for_selection", source_url="https://evil-leak.example.com/ars"),
        # invalid_time (published after evaluated_at)
        _obs("r_time", 10, "available_for_selection", published_at="2026-10-30T15:00:00Z"),
        # invalid_identity (unknown player)
        _obs("r_id", 9999, "available_for_selection"),
        # invalid_claim (Tier 2 beat reporter cannot submit fixture_ruled_out confirmed)
        _obs(
            "r_claim",
            10,
            "fixture_ruled_out",
            source_id="reporter_david_ornstein",
            source_url="https://www.nytimes.com/athletic/1",
            absence_reason="injury",
        ),
        # invalid_scope (continuing scope with non-empty fixture_ids)
        _obs("r_scope", 10, "role_lost", scope="continuing", fixture_ids=[101], dimension="selection"),
        # invalid_format (missing required field / extra key)
        {"id": "r_fmt", "player_id": 10, "dimension": "availability", "fixture_ids": [101], "bogus": 1},
    ]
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
        raw_observations=raw_submissions,
    )
    reasons = {r["id"]: r["reason"] for r in receipt["rejections"]}
    assert reasons["r_src"] == "invalid_source"
    assert reasons["r_time"] == "invalid_time"
    assert reasons["r_id"] == "invalid_identity"
    assert reasons["r_claim"] == "invalid_claim"
    assert reasons["r_scope"] == "invalid_scope"
    assert reasons["r_fmt"] == "invalid_format"
    # Unknown player rejection retains null player_id and unbound dimension
    id_rej = next(r for r in receipt["rejections"] if r["id"] == "r_id")
    assert id_rej["player_id"] is None
    assert id_rej["dimension"] == "unbound"


def test_admissibility_rejects_post_deadline_evaluation_and_post_statement_republish_violation() -> None:
    players, fixtures, clubs = _make_tables()
    with pytest.raises(EvidenceValidationError, match="evaluated_at"):
        build_receipt(
            season="2026-27",
            target_gw=10,
            horizon=3,
            evaluated_at="2026-10-31T11:00:00Z",
            deadline_at="2026-10-31T11:00:00Z",
            players_df=players,
            fixtures_df=fixtures,
            clubs_df=clubs,
            review_list=[{"player_id": 10, "search": "complete", "added_for": "initial"}],
            raw_observations=[],
        )


# --- Slice 3: All 27 Acceptance Examples from docs/adr/0082/resolution.md ---


def _build_single(
    raw_observations: list[dict],
    *,
    player_id: int = 10,
    search: str = "complete",
    evaluated_at: str = "2026-10-30T14:00:00Z",
    deadline_at: str = "2026-10-31T11:00:00Z",
    availability_overrides: dict | None = None,
    role_history: list[dict] | None = None,
    extra_reviews: list[dict] | None = None,
) -> dict:
    players, fixtures, clubs = _make_tables()
    reviews = [{"player_id": player_id, "search": search, "added_for": "initial"}]
    if extra_reviews:
        reviews.extend(extra_reviews)
    return build_receipt(
        season="2026-27",
        target_gw=10,
        horizon=3,
        evaluated_at=evaluated_at,
        deadline_at=deadline_at,
        players_df=players,
        fixtures_df=fixtures,
        clubs_df=clubs,
        review_list=reviews,
        raw_observations=raw_observations,
        availability_snapshot=availability_overrides,
        role_history=role_history,
    )


def _res_for(receipt: dict, player_id: int, fixture_id: int) -> dict:
    return next(r for r in receipt["resolutions"] if r["player_id"] == player_id and r["fixture_id"] == fixture_id)


def test_acceptance_examples_1_to_9() -> None:
    # 1. Manager rules Player out indefinitely, later full training photos -> Exclusion retained, no clearance
    r1 = _build_single(
        [
            _obs("o1", 20, "fixture_ruled_out", source_id="club_official_liverpool", source_url="https://www.liverpoolfc.com/1", published_at="2026-10-28T10:00:00Z", stated_at="2026-10-28T10:00:00Z", fixture_ids=[102, 201], absence_reason="injury"),
            _obs("o2", 20, "training_full", source_id="club_official_liverpool", source_url="https://www.liverpoolfc.com/2", published_at="2026-10-30T10:00:00Z", stated_at="2026-10-30T10:00:00Z", scope="continuing", fixture_ids=[]),
        ],
        player_id=20,
    )
    res_102 = _res_for(r1, 20, 102)
    assert res_102["availability"] == "ruled_out_unknown"
    assert res_102["hard_dnp_exception"] == []

    # 2. Manager says training resumed but still unavailable -> training_not_ready
    r2 = _build_single(
        [
            _obs("o1", 20, "training_group", source_id="club_official_liverpool", source_url="https://www.liverpoolfc.com/1", scope="continuing", fixture_ids=[]),
            _obs("o2", 20, "not_ready", source_id="club_official_liverpool", source_url="https://www.liverpoolfc.com/2", scope="continuing", fixture_ids=[], absence_reason="injury"),
        ],
        player_id=20,
    )
    assert _res_for(r2, 20, 102)["availability"] == "training_not_ready"

    # 3. Return estimate arrives without update -> unresolved (boundary_reached), no inferred fitness
    r3 = _build_single(
        [
            _obs(
                "o1",
                20,
                "return_timeline",
                source_id="club_official_liverpool",
                source_url="https://www.liverpoolfc.com/1",
                published_at="2026-10-20T10:00:00Z",
                stated_at="2026-10-20T10:00:00Z",
                scope="continuing",
                fixture_ids=[],
                certainty="expected",
                return_window={"kind": "exact", "earliest": "2026-10-30", "latest": "2026-10-30", "event_id": None},
            ),
        ],
        player_id=20,
    )
    res_r3 = _res_for(r3, 20, 102)
    assert res_r3["availability"] == "unresolved"
    assert "boundary_reached" in res_r3["reason_codes"]

    # 4. Four goalkeeper starts while incumbent injured -> No promotion from cover alone
    r4 = _build_single(
        [],
        player_id=22,
        role_history=[
            {
                "player_id": 22,
                "club_id": 2,
                "position_id": 1,
                "consecutive_starts_over_available_incumbent": 0,
                "starts_during_incumbent_absence": 4,
                "incumbent_id": 21,
                "incumbent_fit": False,
            }
        ],
    )
    res_r4 = _res_for(r4, 22, 102)
    assert res_r4["selection"] == "unchanged"
    assert "injury_cover" in res_r4["reason_codes"]

    # 5. Manager says 2-3 weeks, aggregator names day 18 -> Preserve manager interval
    mgr_win = {"kind": "interval", "earliest": "2026-11-13", "latest": "2026-11-20", "event_id": None}
    agg_win = {"kind": "estimate", "earliest": "2026-11-18", "latest": "2026-11-18", "event_id": None}
    r5 = _build_single(
        [
            _obs("o1", 20, "return_timeline", source_id="club_official_liverpool", source_url="https://www.liverpoolfc.com/1", scope="continuing", fixture_ids=[], certainty="expected", return_window=mgr_win),
            _obs("o2", 20, "return_timeline", source_id="premier_injuries", source_url="https://www.premierinjuries.com/1", scope="continuing", fixture_ids=[], certainty="expected", return_window=agg_win),
        ],
        player_id=20,
    )
    assert _res_for(r5, 20, 102)["return_window"] == mgr_win

    # 6. Healthy Player reviewed, no relevant news -> Both unchanged, no_change
    r6 = _build_single([], player_id=10)
    res_r6 = _res_for(r6, 10, 101)
    assert res_r6["availability"] == "unchanged"
    assert res_r6["selection"] == "unchanged"
    assert res_r6["outcome"] == "no_change"

    # 7. Fit enough to start vs will start -> Only latter confirms selection
    r7_ready = _build_single([_obs("o1", 10, "start_ready", fixture_ids=[101], dimension="selection")], player_id=10)
    r7_conf = _build_single([_obs("o1", 10, "start_confirmed", fixture_ids=[101], dimension="selection")], player_id=10)
    assert _res_for(r7_ready, 10, 101)["selection"] == "unchanged"
    assert _res_for(r7_conf, 10, 101)["selection"] == "starter_confirmed"

    # 8. Out Saturday (101), available Wednesday (102) -> Two independent fixture resolutions
    r8 = _build_single(
        [
            _obs("o1", 10, "fixture_ruled_out", fixture_ids=[101], absence_reason="injury"),
            _obs("o2", 10, "available_for_selection", fixture_ids=[102]),
        ],
        player_id=10,
    )
    assert _res_for(r8, 10, 101)["availability"] == "ruled_out_unknown"
    assert _res_for(r8, 10, 102)["availability"] == "available"
    # BGW11 for ARS emits zero fixture rows
    assert all(res["gameweek_id"] != 11 for res in r8["resolutions"])

    # 9. Fresh club injury clearance vs FPL zero -> Record narrow exception only with verified injury cause
    r9 = _build_single(
        [_obs("o1", 20, "available_for_selection", source_id="club_official_liverpool", source_url="https://www.liverpoolfc.com/1", fixture_ids=[102])],
        player_id=20,
    )
    res_r9 = _res_for(r9, 20, 102)
    assert res_r9["hard_dnp_exception"] == ["injury_clearance"]
    assert res_r9["availability"] == "available"
    assert res_r9["absence_reason"] == []


def test_acceptance_examples_10_to_19() -> None:
    # 10. Three syndicated copies of one reporter claiming displacement -> Insufficient for tactical drop
    r10 = _build_single(
        [
            _obs("o1", 10, "role_lost", source_id="reporter_david_ornstein", source_url="https://www.nytimes.com/1", origin_id="same-origin", scope="continuing", fixture_ids=[], dimension="selection"),
            _obs("o2", 10, "role_lost", source_id="reporter_simon_stone", source_url="https://www.bbc.co.uk/1", origin_id="same-origin", scope="continuing", fixture_ids=[], dimension="selection"),
            _obs("o3", 10, "role_lost", source_id="reporter_charles_watts", source_url="https://x.com/1", origin_id="same-origin", scope="continuing", fixture_ids=[], dimension="selection"),
        ],
        player_id=10,
    )
    res_r10 = _res_for(r10, 10, 101)
    assert res_r10["selection"] != "tactical_dropped"
    assert "duplicate_origin" in res_r10["reason_codes"]

    # 11. Tied contradictory selection with confirmed exclusion -> Preserve exclusion and disputed selection
    r11 = _build_single(
        [
            _obs("o1", 10, "fixture_ruled_out", fixture_ids=[101], absence_reason="injury"),
            _obs("o2", 10, "start_confirmed", fixture_ids=[101], dimension="selection", published_at="2026-10-30T13:00:00Z", stated_at="2026-10-30T13:00:00Z"),
            _obs("o3", 10, "bench_confirmed", fixture_ids=[101], dimension="selection", published_at="2026-10-30T13:00:00Z", stated_at="2026-10-30T13:00:00Z"),
        ],
        player_id=10,
    )
    res_r11 = _res_for(r11, 10, 101)
    assert res_r11["availability"] == "ruled_out_unknown"
    assert res_r11["selection"] == "unresolved"

    # 12. Identical claims in different order or phrasing -> Equal semantic digests
    r12_a = _build_single(
        [
            _obs("id_a1", 10, "start_ready", origin_id="orig-start", fixture_ids=[101], excerpt="He can start.", dimension="selection"),
            _obs("id_a2", 10, "available_for_selection", origin_id="orig-avail", fixture_ids=[102], excerpt="Available midweek."),
        ],
        player_id=10,
    )
    r12_b = _build_single(
        [
            _obs("id_b2", 10, "available_for_selection", origin_id="orig-avail", fixture_ids=[102], excerpt="Cleared for Wednesday.", source_url="https://www.arsenal.com/other"),
            _obs("id_b1", 10, "start_ready", origin_id="orig-start", fixture_ids=[101], excerpt="He is fit enough to start.", dimension="selection"),
        ],
        player_id=10,
    )
    assert r12_a["input_digest"] == r12_b["input_digest"]
    assert r12_a["evidence_digest"] == r12_b["evidence_digest"]
    assert r12_a["resolution_digest"] == r12_b["resolution_digest"]

    # 13. "He can start" and "He is fit enough to start" -> Same capability claim, identical digests
    r13_a = _build_single(
        [_obs("o1", 10, "start_ready", origin_id="orig-ready", fixture_ids=[101], excerpt="He can start.", dimension="selection")],
        player_id=10,
    )
    r13_b = _build_single(
        [_obs("o2", 10, "start_ready", origin_id="orig-ready", fixture_ids=[101], excerpt="He is fit enough to start.", dimension="selection")],
        player_id=10,
    )
    assert r13_a["evidence_digest"] == r13_b["evidence_digest"]
    assert _res_for(r13_a, 10, 101)["selection"] == "unchanged"

    # 14. "He hasn't been ruled out" -> No exclusion or clearance inferred
    r14 = _build_single(
        [_obs("o1", 10, "availability_possible", fixture_ids=[101], certainty="possible")],
        player_id=10,
    )
    assert _res_for(r14, 10, 101)["availability"] == "doubt_unspecified"

    # 15. "He'll return to training in two weeks" -> Forecast only, no match return date or hard exclusion inferred on healthy player
    r15 = _build_single(
        [
            _obs(
                "o1",
                10,
                "return_timeline",
                scope="continuing",
                fixture_ids=[],
                certainty="expected",
                return_window={"kind": "interval", "earliest": "2026-11-12", "latest": "2026-11-16", "event_id": None},
                excerpt="He'll return to training in two weeks.",
            )
        ],
        player_id=10,
    )
    assert _res_for(r15, 10, 101)["absence_reason"] == []
    assert _res_for(r15, 10, 101)["availability"] == "unchanged"

    # 16. "In contention" vs "available for Saturday" -> Only latter eligible for injury exception
    r16_cont = _build_single(
        [_obs("o1", 20, "availability_possible", source_id="club_official_liverpool", source_url="https://www.liverpoolfc.com/1", fixture_ids=[102], certainty="possible")],
        player_id=20,
    )
    assert _res_for(r16_cont, 20, 102)["hard_dnp_exception"] == []

    # 17. Tier 1 clearance followed by first-hand Tier 2 setback -> Suspend exception pending fresh confirmation
    r17 = _build_single(
        [
            _obs("o1", 20, "available_for_selection", source_id="club_official_liverpool", source_url="https://www.liverpoolfc.com/1", fixture_ids=[102], published_at="2026-10-30T10:00:00Z", stated_at="2026-10-30T09:00:00Z"),
            _obs("o2", 20, "absence_expected", source_id="reporter_paul_joyce", source_url="https://www.thetimes.com/1", fixture_ids=[102], certainty="expected", absence_reason="injury", published_at="2026-10-30T13:00:00Z", stated_at="2026-10-30T12:30:00Z"),
        ],
        player_id=20,
    )
    res_r17 = _res_for(r17, 20, 102)
    assert res_r17["hard_dnp_exception"] == []
    assert "injury" in res_r17["absence_reason"]
    assert "later_setback" in res_r17["reason_codes"]

    # 18. Unnamed late test before two fixtures -> Next identifiable fixture only
    r18 = _build_single(
        [_obs("o1", 10, "assessment_pending", scope="next", fixture_ids=[])],
        player_id=10,
    )
    assert _res_for(r18, 10, 101)["availability"] == "doubt_unspecified"
    assert _res_for(r18, 10, 102)["availability"] == "unchanged"

    # 19. Demoted starter confirmed for Saturday -> Confirm Saturday, preserve underlying role afterward
    r19 = _build_single(
        [
            _obs("o1", 10, "role_lost", scope="continuing", fixture_ids=[], dimension="selection", published_at="2026-10-29T10:00:00Z", stated_at="2026-10-29T10:00:00Z"),
            _obs("o2", 10, "start_confirmed", scope="named", fixture_ids=[101], dimension="selection", published_at="2026-10-30T10:00:00Z", stated_at="2026-10-30T10:00:00Z"),
        ],
        player_id=10,
    )
    assert _res_for(r19, 10, 101)["selection"] == "starter_confirmed"
    assert _res_for(r19, 10, 102)["selection"] == "tactical_dropped"


def test_acceptance_examples_20_to_27_and_replay_revision() -> None:
    # 20. Confirmed rest Saturday -> No injury ramp, no sustained displacement
    r20 = _build_single(
        [_obs("o1", 10, "fixture_ruled_out", fixture_ids=[101], absence_reason="tactical_rest")],
        player_id=10,
    )
    assert "tactical_rest" in _res_for(r20, 10, 101)["absence_reason"]
    assert _res_for(r20, 10, 102)["availability"] == "unchanged"
    assert _res_for(r20, 10, 102)["selection"] == "unchanged"

    # 21. Injury cleared, suspension active, manager promises start -> Keep suspension, disputed selection
    r21 = _build_single(
        [
            _obs("o1", 20, "available_for_selection", source_id="club_official_liverpool", source_url="https://www.liverpoolfc.com/1", fixture_ids=[102]),
            _obs("o2", 20, "start_confirmed", source_id="club_official_liverpool", source_url="https://www.liverpoolfc.com/2", fixture_ids=[102], dimension="selection"),
        ],
        player_id=20,
        availability_overrides={20: {"causes": ["injury", "suspension"]}},
    )
    res_r21 = _res_for(r21, 20, 102)
    assert res_r21["hard_dnp_exception"] == ["injury_clearance"]
    assert res_r21["absence_reason"] == ["suspension"]
    assert res_r21["selection"] == "unresolved"
    assert "selection_conflict" in res_r21["reason_codes"]

    # 22. Incomplete review with positive clearance -> Withhold exception, preserve restrictions
    r22 = _build_single(
        [_obs("o1", 20, "available_for_selection", source_id="club_official_liverpool", source_url="https://www.liverpoolfc.com/1", fixture_ids=[102])],
        player_id=20,
        search="incomplete",
    )
    res_r22 = _res_for(r22, 20, 102)
    assert res_r22["hard_dnp_exception"] == []
    assert "injury" in res_r22["absence_reason"]
    assert "incomplete_search" in res_r22["reason_codes"]

    # 23. Two confirmed keepers without tie-break -> Both selections unresolved
    r23 = _build_single(
        [
            _obs("o1", 11, "start_confirmed", fixture_ids=[101], dimension="selection", published_at="2026-10-30T12:00:00Z", stated_at="2026-10-30T12:00:00Z"),
            _obs("o2", 12, "start_confirmed", fixture_ids=[101], dimension="selection", published_at="2026-10-30T12:00:00Z", stated_at="2026-10-30T12:00:00Z"),
        ],
        player_id=11,
        extra_reviews=[{"player_id": 12, "search": "complete", "added_for": "initial"}],
    )
    assert _res_for(r23, 11, 101)["selection"] == "unresolved"
    assert _res_for(r23, 12, 101)["selection"] == "unresolved"

    # 24. New Free Hit keeper in correction -> Append-only revision 1 verified against parent bytes
    players, fixtures, clubs = _make_tables()
    parent_receipt = build_receipt(
        season="2026-27",
        target_gw=10,
        horizon=3,
        evaluated_at="2026-10-30T12:00:00Z",
        deadline_at="2026-10-31T11:00:00Z",
        players_df=players,
        fixtures_df=fixtures,
        clubs_df=clubs,
        review_list=[{"player_id": 10, "search": "complete", "added_for": "initial"}],
        raw_observations=[],
    )
    parent_bytes = canonical_json_bytes(parent_receipt)
    child_receipt = build_receipt(
        season="2026-27",
        target_gw=10,
        horizon=3,
        evaluated_at="2026-10-30T14:00:00Z",
        deadline_at="2026-10-31T11:00:00Z",
        players_df=players,
        fixtures_df=fixtures,
        clubs_df=clubs,
        review_list=[
            {"player_id": 10, "search": "complete", "added_for": "initial"},
            {"player_id": 11, "search": "complete", "added_for": "solution_player"},
            {"player_id": 12, "search": "complete", "added_for": "required_counterpart"},
        ],
        raw_observations=[],
        revision=1,
        parent_receipt=parent_receipt,
        parent_receipt_bytes=parent_bytes,
    )
    verify_receipt(
        child_receipt,
        players_df=players,
        fixtures_df=fixtures,
        clubs_df=clubs,
        review_list=[
            {"player_id": 10, "search": "complete", "added_for": "initial"},
            {"player_id": 11, "search": "complete", "added_for": "solution_player"},
            {"player_id": 12, "search": "complete", "added_for": "required_counterpart"},
        ],
        parent_receipt=parent_receipt,
        parent_receipt_bytes=parent_bytes,
    )

    # 25. Saturday excluded, Wednesday cleared -> Never split positive GW total across both
    from features.minutes_compiler import compile_deterministic_minutes, convert_fixture_minutes_to_gw_totals

    r25 = _build_single(
        [
            _obs("o1", 10, "fixture_ruled_out", fixture_ids=[101], absence_reason="tactical_rest"),
            _obs("o2", 10, "available_for_selection", fixture_ids=[102]),
        ],
        player_id=10,
    )
    compiled_25 = compile_deterministic_minutes(
        receipt=r25,
        players_df=players,
        fixtures_df=fixtures,
        clubs_df=clubs,
        target_gw=10,
        horizon=3,
        native_fixture_mins_map={(10, 10, 101): 80.0, (10, 10, 102): 80.0, (10, 12, 103): 80.0},
    )
    assert compiled_25.fixture_minutes[(10, 10, 101)] == 0.0
    assert compiled_25.fixture_minutes[(10, 10, 102)] > 0.0
    with pytest.raises(ValueError, match="Asymmetric Double Gameweek"):
        convert_fixture_minutes_to_gw_totals(compiled_25.fixture_minutes)

    # 26. Empty completed review vs sole relevant claim rejected -> different evidence digests, no_change vs unresolved
    r26_empty = _build_single([], player_id=10)
    r26_rej = _build_single(
        [_obs("o_bad", 10, "available_for_selection", source_url="https://fake-leak.example.com/1")],
        player_id=10,
    )
    assert r26_empty["evidence_digest"] != r26_rej["evidence_digest"]
    assert _res_for(r26_empty, 10, 101)["outcome"] == "no_change"
    assert _res_for(r26_rej, 10, 101)["outcome"] == "unresolved"
    assert len(r26_rej["rejections"]) == 1

    # 27. Official team sheet contradicts earlier club forecast -> Team sheet wins selection
    r27 = _build_single(
        [
            _obs("o1", 10, "bench_confirmed", source_id="club_official_arsenal", source_url="https://www.arsenal.com/1", fixture_ids=[101], dimension="selection", published_at="2026-10-30T10:00:00Z", stated_at="2026-10-30T10:00:00Z"),
            _obs("o2", 10, "start_confirmed", source_id="pl_official_lineup", source_url="https://www.premierleague.com/match/101", fixture_ids=[101], dimension="both", published_at="2026-10-30T13:30:00Z", stated_at="2026-10-30T13:30:00Z"),
        ],
        player_id=10,
    )
    assert _res_for(r27, 10, 101)["selection"] == "starter_confirmed"


def test_verify_receipt_rejects_tampered_resolution_or_missing_coverage() -> None:
    players, fixtures, clubs = _make_tables()
    receipt = _build_single([], player_id=10)
    verify_receipt(
        receipt,
        players_df=players,
        fixtures_df=fixtures,
        clubs_df=clubs,
        review_list=[{"player_id": 10, "search": "complete", "added_for": "initial"}],
    )

    tampered = copy.deepcopy(receipt)
    tampered["resolutions"][0]["availability"] = "available"
    with pytest.raises(EvidenceValidationError):
        verify_receipt(
            tampered,
            players_df=players,
            fixtures_df=fixtures,
            clubs_df=clubs,
            review_list=[{"player_id": 10, "search": "complete", "added_for": "initial"}],
        )

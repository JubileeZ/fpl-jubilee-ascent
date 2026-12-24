import json
from pathlib import Path

import pandas as pd
import pytest

from commands import transfer_scouting

from features.shadow_queue import build_queue


def test_protected_pair_cannot_lose_reserved_place_to_value_pick() -> None:
    players = [
        {"player_id": 1, "club_id": 3, "signal": "more_minutes", "counterpart_ids": [2]},
        {"player_id": 2, "club_id": 3, "signal": "fewer_minutes", "counterpart_ids": [1]},
    ]
    market = pd.DataFrame({"projected_points": {2: 1, 3: 40}})
    result = build_queue(players, market, pd.DataFrame(), {1}, budget=1)
    assert result["unresolved_protected_ids"] == []
    assert result["selected_ids"] == [1]
    assert result["overflow"] == [2, 3]
    assert result["rows"][0]["paired_review_deferred"] is True


def test_protected_checks_and_zero_points_role_pair_fit_before_value() -> None:
    discovery = [
        {"player_id": 1, "club_id": 1, "signal": "sustained_gain", "counterpart_ids": [2]},
        {"player_id": 2, "club_id": 1, "signal": None},
        {"player_id": 3, "club_id": 2, "signal": None},
        {"player_id": 4, "club_id": 2, "signal": None},
    ]
    market = pd.DataFrame({"projected_points": {1: 0, 2: 0, 3: 50}})
    result = build_queue(discovery, market, pd.DataFrame(), {4, 9}, budget=3)
    assert result["selected_ids"] == [4, 1, 2]
    assert result["unresolved_protected_ids"] == [9]
    assert result["overflow"] == [3]

    result = build_queue(discovery, market, pd.DataFrame(), {4}, budget=2)
    assert result["selected_ids"] == [4, 3]
    assert result["overflow"] == [1, 2]


def test_queue_breaks_role_ties_by_impact_then_evidence_age_then_id() -> None:
    discovery = [
        {"player_id": pid, "club_id": 1, "signal": "more_minutes", "evidence_at": observed}
        for pid, observed in (
            (5, "2026-12-04"), (4, "2026-12-02"), (3, "2026-12-02"),
            (2, "2026-12-01"), (1, "2026-12-05"),
        )
    ]
    market = pd.DataFrame({"projected_points": {5: 1, 4: 1, 3: 1, 1: 0}})
    impacts = pd.DataFrame({"impact": {1: 2, 2: 3, 3: 1, 4: 1, 5: 1}})
    result = build_queue(discovery, market, impacts, set(), budget=3)
    assert result["selected_ids"] == [1, 3, 4]
    assert result["overflow"] == [5]
    assert result["rows"][1]["exclusion_reason"] == "ineligible"


def test_queue_exposes_minutes_proxy_and_all_deferred_protected_categories() -> None:
    market = pd.DataFrame({
        "projected_points": {1: 40, 2: 15}, "next_minutes": {1: 90, 2: 45}, "next_gw": {1: 5, 2: 3},
    })
    discovery = [
        {"player_id": 3, "club_id": 1},
        {"player_id": 4, "club_id": 1},
    ]
    result = build_queue(
        discovery, market, pd.DataFrame(), {3, 4}, budget=1,
        protected_reasons={3: ["squad_injury"], 4: ["squad_injury", "squad_rotation_risk"]},
    )
    assert result["selected_ids"] == [3, 4]
    assert result["overflow"] == [2, 1]
    assert result["deferred_protected_by_category"] == {}
    rows = {row["player_id"]: row for row in result["rows"]}
    assert rows[2]["priority"] == "minutes_sensitivity"
    assert rows[2]["minutes_sensitivity_proxy_xpts"] == 1.0
    assert rows[4]["protected_reasons"] == ["squad_injury", "squad_rotation_risk"]


def test_shadow_adds_v2_without_changing_production_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    players = pd.DataFrame([{
        "id": pid, "club_id": 1, "position_id": 1, "now_cost": 45, "status": "a",
        "chance_of_playing_next_round": 100, "web_name": "Keeper",
    } for pid in (16, 17)])
    tables = {
        "players": players,
        "user_picks": pd.DataFrame({"player_id": range(1, 16)}),
        "gameweeks": pd.DataFrame({"id": [11], "deadline_time": [pd.Timestamp("2099-01-01", tz="UTC")]}),
        "fixtures": pd.DataFrame(
            columns=["id", "gameweek_id", "home_club_id", "away_club_id", "finished", "kickoff_time"],
        ),
    }
    for name, frame in tables.items():
        frame.to_parquet(tmp_path / f"{name}.parquet")
    points = pd.DataFrame({
        "player_id": [16, 17], "gameweek_id": [11, 11], "fixture_id": [11, 11],
        "projected_points": [4.0, 4.0], "projected_minutes": [90.0, 90.0],
    })

    class Projector:
        def predict(self, features: pd.DataFrame, horizon: int) -> pd.DataFrame:
            return points

    monkeypatch.setattr(transfer_scouting, "ROOT", tmp_path)
    monkeypatch.setattr(transfer_scouting, "get_model", lambda _: Projector())
    monkeypatch.setattr(transfer_scouting, "build_features", lambda *_args, **_kwargs: points)
    monkeypatch.setattr(
        transfer_scouting, "load_fit_history", lambda *_: pd.DataFrame(columns=["player_id", "gameweek_id"]),
    )
    monkeypatch.setattr(transfer_scouting, "synthesize_xmins_override", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(transfer_scouting, "select_scouting_targets", lambda *_args, **_kwargs: {
        "squad_flagged": [], "squad_rotation_risk": [], "market_flagged_by_tier": {},
    })
    before = {path: path.read_bytes() for path in tmp_path.glob("*.parquet")}
    production = transfer_scouting.build_shortlists(tmp_path, 11, 2, "test", None, None, False)
    shadow = transfer_scouting.build_shortlists(tmp_path, 11, 2, "test", None, None, True, shadow_budget=0)
    assert "shadow" not in production
    assert production["candidate"] == shadow["candidate"]
    assert shadow["shadow"]["baseline"][0]["player_id"] == 16
    assert shadow["shadow"]["v2"]["selected_ids"] == []
    assert shadow["shadow"]["v2"]["overflow"] == [16, 17]
    event_file = tmp_path / "role.json"
    event_file.write_text(json.dumps([
        {
            "player_id": pid, "kind": "rotation", "source": "https://example.test/selection",
            "published_at": published, "first_gw": 11, "last_gw": 11, "detail": "Selection update",
            "minutes_impact": minutes,
        }
        for pid, published, minutes in ((16, "2025-01-01T00:00Z", 1), (17, "2025-01-02T00:00Z", 90))
    ]), encoding="utf-8")
    with_events = transfer_scouting.build_shortlists(tmp_path, 11, 2, "test", None, event_file, True, shadow_budget=1)
    assert with_events["shadow"]["v2"]["selected_ids"] == [17]
    assert with_events["shadow"]["v2"]["rows"][1]["supplied_event_impact_proxy_xpts"] == 4.0
    live = transfer_scouting.build_shortlists(
        tmp_path, 11, 2, "test", None, event_file, False, queue_policy="v2", live_budget=0,
        material_player_ids=frozenset({17}),
    )
    assert [row["player_id"] for row in live["candidate"]] == [17]
    assert live["candidate"][0]["protected_reasons"] == ["material_transfer_decision"]
    assert {path: path.read_bytes() for path in tmp_path.glob("*.parquet")} == before


def test_adaptive_live_queue_no_padding_pair_overflow_and_public_fact_reuse() -> None:
    discovery = [
        {"player_id": 1, "club_id": 1, "signal": "more_minutes", "counterpart_ids": [2]},
        {"player_id": 2, "club_id": 1, "signal": None},
        {"player_id": 3, "club_id": 2, "signal": None, "evidence_at": "2026-12-23T10:00:00Z"},
        {"player_id": 4, "club_id": 3, "signal": None},
    ]
    market = pd.DataFrame({
        "projected_points": {1: 0, 2: 0, 3: 50, 4: 40},
        "next_minutes": {1: 10, 2: 80, 3: 90, 4: 90},
        "next_gw": {1: 0, 2: 2, 3: 7, 4: 6},
    })
    # Protected player 4 is outside discretionary budget=1; P1 pair (1, 2) gets +1 atomic soft overflow;
    # P3 player 3 has fresh evidence so is NOT padded into the live queue.
    result = build_queue(
        discovery,
        market,
        pd.DataFrame(),
        {4},
        budget=1,
        discretionary_after_protected=True,
        pad_value=False,
        allow_p1_pair_overflow=True,
        public_observations={1: {"status": "active", "conflict": False}, 2: {"status": "active", "conflict": False}},
    )
    assert result["selected_ids"] == [4, 1, 2]
    assert result["unresolved_protected_ids"] == []
    assert 3 in result["overflow"]
    rows = {row["player_id"]: row for row in result["rows"]}
    assert rows[1]["search_status"] == "reused_public_fact"
    assert rows[2]["search_status"] == "reused_public_fact"
    assert result["search_accounting"] == {
        "queue_places": 3,
        "reused_public_facts": 2,
        "estimated_club_searches": 1,
    }

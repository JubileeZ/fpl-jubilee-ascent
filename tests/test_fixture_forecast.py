from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json

import pytest
import pandas as pd

from backtesting.role_persistence_replay import replay_role_persistence_origin
from features.role_persistence import RoleContext, RolePlayer
from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model
from projections.fixture_forecast import FixtureForecast, build_fixture_forecast
from test_bundle_292_minutes_goals import _fixture_frames


def test_champion_forecast_produces_a_versioned_fixture_handoff() -> None:
    history, features = _fixture_frames()
    model = GlmDefL10SupK8Model()
    model.fit(history)
    options = {
        "issued_at": datetime(2025, 12, 27, 12, tzinfo=UTC),
        "snapshot_id": "pre-deadline-gw-16",
        "input_hash": sha256(b"snapshot").hexdigest(),
    }
    handoff = build_fixture_forecast(model, features, 6, **options)
    assert handoff.scope == "champion"
    assert handoff.schema_version == 1
    assert handoff.model_version == "glm_def_l10_sup_k8@1"
    assert handoff.issued_at == "2025-12-27T12:00:00+00:00"
    assert handoff.snapshot_id == options["snapshot_id"]
    assert handoff.input_hash == options["input_hash"]
    assert len(handoff.config_hash) == 64
    assert FixtureForecast.from_json(handoff.to_json()) == handoff
    assert build_fixture_forecast(model, features, 6, **options).to_json() == handoff.to_json()

    double = [row for row in handoff.rows if row.player_id == 1 and row.gameweek_id == 18]
    assert [row.fixture_id for row in double] == [218, 219]
    assert all(row.club_id == 1 and row.forecast_horizon == 2 and row.applied_decay == 0.70 for row in double)
    assert sum((double[0].p_start, double[0].p_sub_in, double[0].p_dnp)) == pytest.approx(1.0)
    assert double[0].p_60 == pytest.approx(double[0].p_start * 0.8)
    assert double[0].expected_minutes == pytest.approx(
        double[0].p_start * double[0].xmins_if_start + double[0].p_sub_in * double[0].xmins_if_sub_in
    )
    payload = json.loads(handoff.to_json())
    payload["rows"][0]["p_start"] = 1.1
    with pytest.raises(ValueError, match="probability"):
        FixtureForecast.from_json(json.dumps(payload))
def test_research_handoff_keeps_issuance_cohort_at_supported_return() -> None:
    from features.role_persistence import RoleAssessment
    from models.learned_start_challenger import RolePersistenceConfig

    history, features = _fixture_frames()
    issued_at = datetime(2025, 12, 27, 12, tzinfo=UTC)
    context = RoleContext("research-gw-16", issued_at, issued_at, issued_at + timedelta(hours=1), "v2")
    roles = {
        1: RoleAssessment(
            1, 1, "temporary_cover", "expected_incumbent_return", reviewed=True,
            support_return_gameweek=18, role_episode_id="contest-1", admitted_phase2_evidence=True,
            context=context,
        )
    }
    research = GlmDefL10SupK8Model(role_persistence=RolePersistenceConfig(0.90, roles))
    research.fit(history)
    identity = dict(issued_at=issued_at, snapshot_id="research-gw-16",
                    input_hash=sha256(b"research snapshot").hexdigest())
    handoff = build_fixture_forecast(research, features, 6, **identity)
    assert handoff.scope == "research"
    assert FixtureForecast.from_json(handoff.to_json()) == handoff
    row = next(row for row in handoff.rows if row.player_id == 1 and row.fixture_id == 218)
    assert row.issuance_role_classification == "temporary_cover"
    assert row.role_classification == "disputed"
    assert row.fallback_reason == "incumbent_return_boundary"
    assert row.evidence_status == "admissible"
    assert row.role_episode_id == "contest-1"
    assert row.reviewed
    assert row.applied_decay == 0.70
    assert handoff.configured_decay == 0.90
    assert handoff.evidence_hash
    early = {**identity, "issued_at": issued_at - timedelta(seconds=1)}
    with pytest.raises(ValueError, match="before issuance"):
        build_fixture_forecast(research, features, 6, **early)
    with pytest.raises(ValueError, match="forecast snapshot"):
        build_fixture_forecast(research, features, 6, **{**identity, "snapshot_id": "different"})
    with pytest.raises(ValueError, match="configured forecast decay"):
        replace(handoff, configured_decay=0.87)


def test_development_origin_replays_all_arms_from_the_same_admitted_inputs() -> None:
    history, features = _fixture_frames()
    issued_at = datetime(2025, 12, 27, 12, tzinfo=UTC)
    history["kickoff_time"] = pd.Timestamp(issued_at - timedelta(days=3))
    history["finalized_at"] = pd.Timestamp(issued_at - timedelta(days=2))
    context = RoleContext("replay-gw16", issued_at, issued_at, issued_at + timedelta(hours=1), "v2")
    roster = [
        RolePlayer(int(pid), int(club), int(position), issued_at - timedelta(days=100))
        for pid, club, position in features[["player_id", "club_id", "position_id"]]
        .drop_duplicates().itertuples(index=False, name=None)
    ]
    arms, enriched = replay_role_persistence_origin(
        "2025-26", features, history, context, roster, (), issued_at=issued_at, horizon=6,
        input_hash=sha256(b"same causal features and history").hexdigest(), phase2_rate=0.90,
    )
    assert list(arms) == [0.70, 0.80, 0.90, 0.95]
    assert enriched is None
    assert len({arm.input_hash for arm in arms.values()}) == 1
    assert len({arm.config_hash for arm in arms.values()}) == 4
    benchmark = arms[0.70]
    expected = [(row.player_id, row.fixture_id, row.p_start) for row in benchmark.rows]
    for arm in list(arms.values())[1:]:
        assert [(row.player_id, row.fixture_id, row.p_start) for row in arm.rows] == expected
        assert all(row.role_classification == "unresolved" for row in arm.rows)

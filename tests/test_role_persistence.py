from datetime import UTC, datetime, timedelta

import pytest

from features.role_persistence import RoleContext, RoleFixture, RolePlayer, classify_roles

NOW = datetime(2025, 3, 20, tzinfo=UTC)
CONTEXT = RoleContext("pin", NOW, NOW, NOW + timedelta(days=1), "v2")


@pytest.mark.parametrize(
    ("starts", "cohort"),
    [
        ([0, 0, 1, 0, 1, 1, 1, 1, 0, 0], "emerging_starter"),
        ([1, 1, 1, 1, 0, 0, 1, 0, 0, 0], "potential_demotion"),
        ([0, 0, 1, 0, 1, 1, 1, 1, 0, None], "unresolved"),
    ],
)
def test_statistical_alert_requires_ten_known_current_spell_starts(
    starts: list[int | None], cohort: str
) -> None:
    player = RolePlayer(1, 2, 3, NOW - timedelta(days=40))
    fixtures = [
        RoleFixture(i, 2, 1 + i // 2, NOW - timedelta(days=20 - i), NOW, {1: start})
        for i, start in enumerate(starts, 1)
    ]
    result = classify_roles([player], fixtures, CONTEXT)[1]
    assert result.cohort == cohort
    assert result.reviewed is False


@pytest.mark.parametrize(("fitness", "cohorts"), [
    ("fit_selectable", ("confirmed_promotion", "confirmed_demotion")),
    ("unavailable", ("temporary_cover", "unresolved")),
    ("unknown", ("unresolved", "unresolved")),
])
def test_three_starts_require_positive_direct_competitor_fitness(
    fitness: str, cohorts: tuple[str, str]
) -> None:
    from features.role_persistence import RoleContest

    arrived = NOW - timedelta(days=40)
    players = [RolePlayer(1, 2, 1, arrived), RolePlayer(2, 2, 1, arrived)]
    fixtures = [
        RoleFixture(i, 2, i, NOW - timedelta(days=20 - i), NOW, {1: 1, 2: 0})
        for i in range(1, 4)
    ]
    contest = RoleContest(1, 2, 2, arrived, NOW, {1: fitness, 2: fitness, 3: fitness})
    result = classify_roles(players, fixtures, CONTEXT, contests=[contest])
    assert (result[1].cohort, result[2].cohort) == cohorts
    assert result[1].counterpart_id == 2
    assert result[2].counterpart_id == 1


@pytest.mark.parametrize("status", ["active", "withdrawn"])
def test_phase2_manager_statement_uses_admission_and_applies_both_sides(status: str) -> None:
    from pathlib import Path

    from features.availability_evidence import load_source_registry

    arrived = NOW - timedelta(days=5)
    players = [
        RolePlayer(pid, 2, 1, arrived, new_club=True, review_status="complete", club_code="ARS")
        for pid in (1, 2)
    ]
    fact = {
        "observation_id": "statement", "origin_id": "manager-news", "source_name": "club_official_arsenal",
        "source_url": "https://www.arsenal.com/news/press-conference",
        "published_at": NOW.isoformat(), "stated_at": NOW.isoformat(), "status": status,
        "player_id": 1, "club_id": 2, "counterpart_id": 2, "manager_statement": True,
        "claim": "start_confirmed", "scope": "continuing", "certainty": "confirmed",
    }
    result = classify_roles(
        players, [], CONTEXT, observations=[fact],
        registry=load_source_registry(Path("config/planner_source_registry.json")),
    )
    if status == "active":
        assert result[1].cohort == "confirmed_promotion"
        assert result[2].cohort == "confirmed_demotion"
        assert result[1].admitted_phase2_evidence
    else:
        assert result[1].cohort == result[2].cohort == "new_signing"
        assert not result[1].admitted_phase2_evidence


def test_returning_incumbent_disputes_roles_and_neither_automatically_resumes() -> None:
    from features.role_persistence import RoleContest

    arrived = NOW - timedelta(days=40)
    players = [RolePlayer(pid, 2, 1, arrived) for pid in (1, 2)]
    fixtures = [
        RoleFixture(i, 2, i, NOW - timedelta(days=20 - i), NOW, {1: 1, 2: 0})
        for i in range(1, 4)
    ]
    contest = RoleContest(
        1, 2, 2, arrived, NOW, {1: "unavailable", 2: "unavailable", 3: "unavailable"},
        incumbent_returned_at=NOW, support_return_gameweek=4,
    )
    result = classify_roles(players, fixtures, CONTEXT, contests=[contest])
    assert [result[pid].cohort for pid in (1, 2)] == ["disputed", "disputed"]
    assert result[1].support_return_gameweek is None


@pytest.mark.parametrize(("later_starts", "expected"), [
    ([(None, None), (None, None)], "confirmed_promotion"),
    ([(None, None), (None, None), (None, None)], "unresolved"),
    ([(0, 1)], "unresolved"),
])
def test_tactical_support_expiry_uses_completed_fixtures(
    later_starts: list[tuple[int | None, int | None]], expected: str,
) -> None:
    from features.role_persistence import RoleContest

    arrived = NOW - timedelta(days=40)
    players = [RolePlayer(pid, 2, 1, arrived) for pid in (1, 2)]
    starts = [(1, 0)] * 3 + later_starts
    fixtures = [
        RoleFixture(i, 2, i // 2 + 1, NOW - timedelta(days=20 - i), NOW, {1: a, 2: b})
        for i, (a, b) in enumerate(starts, 1)
    ]
    contest = RoleContest(1, 2, 2, arrived, NOW, dict.fromkeys((1, 2, 3), "fit_selectable"))
    result = classify_roles(players, fixtures, CONTEXT, contests=[contest])
    assert result[1].cohort == expected


def test_repeat_spell_does_not_include_pre_arrival_fixtures() -> None:
    player = RolePlayer(1, 2, 3, NOW - timedelta(days=5), new_club=True)
    fixtures = [
        RoleFixture(i, 2, i // 2 + 1, NOW - timedelta(days=11 - i), NOW, {1: int(i > 5)})
        for i in range(1, 11)
    ]
    result = classify_roles([player], fixtures, CONTEXT)[1]
    assert result.cohort == "new_signing"
    assert len(result.fixtures) == 5


def test_verified_fitness_after_cover_opens_a_dispute() -> None:
    from features.role_persistence import RoleContest

    arrived = NOW - timedelta(days=40)
    players = [RolePlayer(pid, 2, 1, arrived) for pid in (1, 2)]
    fixtures = [
        RoleFixture(i, 2, i, NOW - timedelta(days=20 - i), NOW, {1: 1, 2: 0})
        for i in range(1, 4)
    ]
    contest = RoleContest(1, 2, 2, arrived, NOW, {1: "unavailable", 2: "unavailable", 3: "fit_selectable"})
    result = classify_roles(players, fixtures, CONTEXT, contests=[contest])
    assert [result[pid].cohort for pid in (1, 2)] == ["disputed", "disputed"]

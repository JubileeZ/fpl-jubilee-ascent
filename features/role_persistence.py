"""Point-in-time start role classification for experimental forecast persistence."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Literal

from features.availability_evidence import SourceRegistry
from features.live_review_audit import admit_shared_observations_for_receipt
from features.live_snapshot import ensure_utc

RoleAlert = Literal["emerging_starter", "potential_demotion"]
SelectionFitness = Literal["fit_selectable", "unavailable", "unknown", "conflict"]
RoleCohort = Literal[
    "incumbent", "emerging_starter", "potential_demotion", "confirmed_promotion",
    "confirmed_demotion", "temporary_cover", "disputed", "new_signing", "unresolved",
]


@dataclass(frozen=True)
class RoleContext:
    snapshot_id: str
    observed_at: datetime
    evaluated_at: datetime
    deadline_at: datetime
    queue_policy: str

    def __post_init__(self) -> None:
        if not self.snapshot_id or not self.observed_at <= self.evaluated_at < self.deadline_at:
            raise ValueError("Role evidence requires a snapshot observed by evaluation before the deadline")


@dataclass(frozen=True)
class RoleFixture:
    """Completed fixture from the pinned schedule. Missing starts are unknown."""

    fixture_id: int
    club_id: int
    gameweek_id: int
    kickoff: datetime
    completed_at: datetime
    starts: Mapping[int, int | None]


@dataclass(frozen=True)
class RolePlayer:
    """Membership confirmed as of the pinned snapshot with a current spell boundary."""

    player_id: int
    club_id: int
    position_id: int
    spell_start: datetime | None
    new_club: bool = False
    manager_start: datetime | None = None
    review_status: Literal["complete", "incomplete", "failed", "unreviewed"] = "unreviewed"
    club_code: str | None = None


@dataclass(frozen=True)
class RoleContest:
    """Dated positive evidence of direct competition, with per-fixture fitness facts."""

    challenger_id: int
    incumbent_id: int
    club_id: int
    effective_at: datetime
    observed_at: datetime
    incumbent_fitness: Mapping[int, SelectionFitness]
    challenger_fitness: Mapping[int, SelectionFitness] | None = None
    incumbent_returned_at: datetime | None = None
    support_return_gameweek: int | None = None
    review_status: Literal["complete", "incomplete", "failed"] = "complete"
    role_episode_id: str | None = None


@dataclass(frozen=True)
class RoleAssessment:
    player_id: int
    club_id: int
    cohort: RoleCohort
    reason: str
    alert: RoleAlert | None = None
    reviewed: bool = False
    counterpart_id: int | None = None
    support_return_gameweek: int | None = None
    position_id: int | None = None
    search_status: str = "unreviewed"
    context: RoleContext | None = None
    fixtures: tuple[RoleFixture, ...] = ()
    contests: tuple[RoleContest, ...] = ()
    role_episode_id: str | None = None
    admitted_phase2_evidence: bool = False
    observations: tuple[Mapping[str, Any], ...] = ()


def _screen(player: RolePlayer, fixtures: tuple[RoleFixture, ...]) -> tuple[RoleCohort, str]:
    if player.spell_start is None:
        return "unresolved", "Current club spell is unknown."
    if len(fixtures) < 10:
        if player.new_club:
            return "new_signing", "Current club role has been reset."
        return "unresolved", "Fewer than ten completed fixtures in the current spell."
    counts = Counter(fixture.fixture_id for fixture in fixtures)
    starts = [fixture.starts.get(player.player_id) for fixture in fixtures]
    if len(counts) != 10 or any(start not in (0, 1) for start in starts):
        return "unresolved", "Incomplete or conflicting start history."
    known = [start for start in starts if start is not None]
    if sum(known[:4]) <= 1 and sum(known[4:]) >= 4:
        return "emerging_starter", "At most one earlier start and at least four recent starts."
    if sum(known[:6]) >= 4 and sum(known[6:]) <= 1:
        return "potential_demotion", "At least four earlier starts and at most one recent start."
    return "incumbent", "Sustained start thresholds were not met."


def _selection_roles(
    contest: RoleContest, games: tuple[RoleFixture, ...],
) -> tuple[RoleCohort, RoleCohort, str]:
    incumbent = contest.incumbent_id
    challenger = contest.challenger_id
    if len({game.fixture_id for game in games}) != len(games):
        return "unresolved", "unresolved", "Conflicting fixture history in direct competition."
    if contest.review_status != "complete":
        return "unresolved", "unresolved", "Direct competition review is incomplete."

    streak = 0
    winner = 0
    confirmed = 0
    unsupported = 0
    cover_unsupported = 0
    cover_seen = False
    current_cover = False
    returned = contest.incumbent_returned_at is not None
    for game in games:
        returning = contest.incumbent_returned_at
        if returning is not None and game.kickoff >= returning:
            current_cover = False
        starts = (game.starts.get(challenger), game.starts.get(incumbent))
        incumbent_fit = contest.incumbent_fitness.get(game.fixture_id)
        challenger_fit = (contest.challenger_fitness or {}).get(game.fixture_id)
        if (
            "conflict" in (incumbent_fit, challenger_fit) or starts == (1, 1)
            or (starts[0] == 1 and challenger_fit == "unavailable")
            or (starts[1] == 1 and incumbent_fit == "unavailable")
        ):
            streak = winner = confirmed = 0
            current_cover = False
            continue
        if cover_seen and incumbent_fit == "fit_selectable":
            returned = True
            current_cover = False
        support = 0
        if starts == (1, 0):
            if incumbent_fit == "fit_selectable":
                support = challenger
                current_cover = False
            elif incumbent_fit == "unavailable":
                confirmed = 0
                cover_seen = current_cover = True
                cover_unsupported = 0
        elif starts == (0, 1):
            current_cover = False
            if challenger_fit == "fit_selectable":
                support = incumbent
        if incumbent_fit != "unavailable" or starts != (1, 0):
            cover_unsupported += 1
            if cover_unsupported >= 3:
                current_cover = False
        if (confirmed == challenger and starts == (0, 1)) or (confirmed == incumbent and starts == (1, 0)):
            confirmed = 0
        if support:
            streak = streak + 1 if support == winner else 1
            if streak >= 3:
                confirmed = support
            if support == confirmed:
                unsupported = 0
        else:
            streak = 0
            if confirmed:
                unsupported += 1
                if unsupported >= 3:
                    confirmed = 0
        winner = support

    if confirmed == challenger:
        return "confirmed_promotion", "confirmed_demotion", "Selected ahead of a known-fit direct competitor."
    if confirmed == incumbent:
        return "confirmed_demotion", "confirmed_promotion", "Selected ahead of a known-fit direct competitor."
    if cover_seen and returned:
        return "disputed", "disputed", "Incumbent returned and selection remains disputed."
    if current_cover:
        return "temporary_cover", "unresolved", "Replacement starts coincide with verified incumbent absence."
    return "unresolved", "unresolved", "No current verified tactical change."


def _manager_roles(
    observations: Iterable[Mapping[str, Any]], registry: SourceRegistry,
    roster: Mapping[int, RolePlayer], fixtures: Mapping[int, list[RoleFixture]], context: RoleContext,
) -> dict[int, list[tuple[int, RoleCohort, Mapping[str, Any]]]]:
    eligible: list[dict[str, Any]] = []
    for raw in observations:
        observation_id = raw.get("observation_id") or raw.get("id")
        source_name = raw.get("source_name") or raw.get("source_id")
        if not (
            raw.get("manager_statement") is True and raw.get("scope") == "continuing"
            and raw.get("certainty") == "confirmed" and raw.get("claim") in {"start_confirmed", "role_lost"}
            and observation_id and raw.get("origin_id")
            and raw.get("status", "active") == "active"
            and raw.get("effective_status", "active") == "active"
        ):
            continue
        try:
            if raw.get("observed_at") and not (
                ensure_utc(str(raw.get("published_at")))
                <= ensure_utc(raw["observed_at"]) <= context.evaluated_at
            ):
                continue
        except (TypeError, ValueError, AttributeError):
            continue
        eligible.append({**raw, "observation_id": observation_id, "source_name": source_name})
    admitted = admit_shared_observations_for_receipt(
        sorted(eligible, key=lambda raw: (str(raw.get("published_at")), str(raw["observation_id"])), reverse=True),
        registry=registry, evaluated_at=context.evaluated_at, deadline_at=context.deadline_at,
    )
    outcomes: dict[int, list[tuple[int, RoleCohort, Mapping[str, Any]]]] = {}
    for raw in admitted.admitted:
        player_id, rival_id = raw.get("player_id"), raw.get("counterpart_id")
        if not isinstance(player_id, int) or not isinstance(rival_id, int):
            continue
        player = roster.get(player_id)
        rival = roster.get(rival_id)
        if player is None or rival is None or player == rival:
            continue
        effective_at = ensure_utc(raw.get("stated_at") or raw["published_at"])
        if player.review_status != "complete" or any(
            member.club_id != raw.get("club_id") or member.spell_start is None
            or effective_at < member.spell_start
            or (member.manager_start is not None and effective_at < member.manager_start)
            for member in (player, rival)
        ):
            continue
        source = registry.sources[raw["source_name"]]
        if (
            source.tier not in (1, 2) or source.kind not in {"official_club", "beat_reporter"}
            or "PL" not in source.competition_scope
            or (source.club_scope != "all" and (player.club_code is None or player.club_code not in source.club_scope))
        ):
            continue
        winner, loser = (player, rival) if raw["claim"] == "start_confirmed" else (rival, player)
        later = [game for game in fixtures.get(player.club_id, ()) if game.kickoff >= effective_at]
        if len({game.fixture_id for game in later}) != len(later):
            continue
        unsupported = 0
        invalidated = False
        for game in later:
            starts = (game.starts.get(winner.player_id), game.starts.get(loser.player_id))
            if starts in {(0, 1), (1, 1)}:
                invalidated = True
                break
            unsupported = 0 if starts == (1, 0) else unsupported + 1
            if unsupported >= 3:
                invalidated = True
                break
        if invalidated:
            continue
        outcomes.setdefault(winner.player_id, []).append((loser.player_id, "confirmed_promotion", raw))
        outcomes.setdefault(loser.player_id, []).append((winner.player_id, "confirmed_demotion", raw))
    return outcomes


def classify_roles(
    players: Iterable[RolePlayer], fixtures: Iterable[RoleFixture], context: RoleContext,
    *, contests: Iterable[RoleContest] = (), observations: Iterable[Mapping[str, Any]] = (),
    registry: SourceRegistry | None = None,
) -> dict[int, RoleAssessment]:
    """Screen the issue-time roster against the complete pinned club fixture schedule.

    A contest supplies independently verified direct competition and fitness facts.
    Phase 2 observations may supply explicit, continuing manager statements with
    dated provenance. Selection and availability fields remain forecast inputs
    outside this classifier.
    """
    by_club: dict[int, list[RoleFixture]] = {}
    for fixture in sorted(fixtures, key=lambda row: (row.kickoff, row.fixture_id)):
        if fixture.kickoff < fixture.completed_at <= context.observed_at:
            by_club.setdefault(fixture.club_id, []).append(fixture)

    roster: dict[int, RolePlayer] = {}
    for player in players:
        if player.player_id in roster:
            raise ValueError(f"Duplicate issue-time player ID {player.player_id}")
        roster[player.player_id] = player
    assessments: dict[int, RoleAssessment] = {}
    for player in sorted(roster.values(), key=lambda row: row.player_id):
        window = tuple(
            fixture for fixture in by_club.get(player.club_id, ())
            if player.spell_start is not None and fixture.kickoff >= player.spell_start
        )[-10:]
        cohort, reason = _screen(player, window)
        alert = cohort if cohort in ("emerging_starter", "potential_demotion") else None
        assessments[player.player_id] = RoleAssessment(
            player.player_id, player.club_id, cohort, reason, alert=alert,
            reviewed=player.review_status != "unreviewed", position_id=player.position_id,
            search_status=player.review_status, context=context, fixtures=window,
        )

    pair_results: dict[int, list[tuple[int, RoleCohort, str, RoleContest]]] = {}
    ordered_contests = sorted(
        contests,
        key=lambda contest: (
            contest.challenger_id, contest.incumbent_id, contest.observed_at,
            contest.effective_at, contest.role_episode_id or "",
        ),
        reverse=True,
    )
    for contest in ordered_contests:
        challenger = roster.get(contest.challenger_id)
        incumbent = roster.get(contest.incumbent_id)
        if challenger is None or incumbent is None or challenger == incumbent:
            continue
        if not contest.effective_at <= contest.observed_at <= context.evaluated_at:
            continue
        if contest.incumbent_returned_at is not None:
            if not contest.effective_at <= contest.incumbent_returned_at <= contest.observed_at:
                continue
        pair = (challenger, incumbent)
        if any(
            player.club_id != contest.club_id or player.spell_start is None
            or contest.effective_at < player.spell_start
            or (player.manager_start is not None and contest.effective_at < player.manager_start)
            for player in pair
        ):
            continue
        games = tuple(
            game for game in by_club.get(contest.club_id, ())
            if game.kickoff >= contest.effective_at
        )
        gain, loss, reason = _selection_roles(contest, games)
        pair_results.setdefault(challenger.player_id, []).append((incumbent.player_id, gain, reason, contest))
        pair_results.setdefault(incumbent.player_id, []).append((challenger.player_id, loss, reason, contest))

    contested = {
        player_id for player_id, outcomes in pair_results.items()
        if any(outcome[:2] != outcomes[0][:2] for outcome in outcomes)
    }
    for player_id, outcomes in pair_results.items():
        opponent, cohort, reason, contest = outcomes[0]
        if player_id in contested or opponent in contested:
            opponent, cohort, reason = None, "unresolved", "Conflicting direct competition evidence."
        assessments[player_id] = replace(
            assessments[player_id], cohort=cohort, reason=reason, counterpart_id=opponent,
            support_return_gameweek=contest.support_return_gameweek if cohort == "temporary_cover" else None,
            reviewed=True, search_status=contest.review_status,
            contests=tuple(outcome[3] for outcome in outcomes),
            role_episode_id=contest.role_episode_id if opponent is not None else None,
        )

    if registry is not None:
        manager_results = _manager_roles(observations, registry, roster, by_club, context)
        contradictions = {
            player_id for player_id, outcomes in manager_results.items()
            if any(outcome[:2] != outcomes[0][:2] for outcome in outcomes)
            or (
                assessments[player_id].cohort in {"confirmed_promotion", "confirmed_demotion"}
                and (assessments[player_id].counterpart_id, assessments[player_id].cohort) != outcomes[0][:2]
            )
        }
        for player_id, outcomes in manager_results.items():
            player = assessments[player_id]
            opponent, cohort, raw = outcomes[0]
            reason = "Manager explicitly confirmed the continuing role."
            conflict = player_id in contradictions or opponent in contradictions
            assessments[player_id] = replace(
                player,
                cohort="unresolved" if conflict else cohort,
                reason="Conflicting tactical role evidence." if conflict else reason,
                counterpart_id=None if conflict else opponent,
                support_return_gameweek=None,
                reviewed=True, search_status="complete",
                role_episode_id=None if conflict else player.role_episode_id or str(raw["origin_id"]),
                admitted_phase2_evidence=not conflict,
                observations=tuple(outcome[2] for outcome in outcomes),
            )
    return assessments

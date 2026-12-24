"""Build matched Phase 3 forecasts from one admitted development origin."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

import pandas as pd

from backtesting.role_persistence_evaluation import require_development_season
from features.availability_evidence import SourceRegistry
from features.builder import history_before_target
from features.role_persistence import RoleContest, RoleContext, RoleFixture, RolePlayer, classify_roles
from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model
from models.learned_start_challenger import ROLE_PERSISTENCE_RATES, RolePersistenceConfig
from projections.fixture_forecast import FixtureForecast, build_fixture_forecast


def replay_role_persistence_origin(
    season: str,
    features: pd.DataFrame,
    history: pd.DataFrame,
    context: RoleContext,
    players: Iterable[RolePlayer],
    fixtures: Iterable[RoleFixture],
    *,
    issued_at: datetime,
    input_hash: str,
    horizon: int,
    contests: Iterable[RoleContest] = (),
    observations: Iterable[Mapping[str, Any]] = (),
    registry: SourceRegistry | None = None,
    phase2_rate: float | None = None,
) -> tuple[dict[float, FixtureForecast], FixtureForecast | None]:
    """Fit once on admitted, finalized history. Return A/B per rate and optional C."""
    require_development_season(season)
    if not 1 <= horizon <= 10 or phase2_rate is not None and phase2_rate not in ROLE_PERSISTENCE_RATES[1:]:
        raise ValueError("invalid Phase 3 replay horizon or enrichment rate")
    if issued_at.utcoffset() is None or not context.evaluated_at <= issued_at < context.deadline_at:
        raise ValueError("replay issuance requires an admitted pre-deadline context")
    if not f"{season[:4]}-07-01" <= issued_at.date().isoformat() < f"{int(season[:4]) + 1}-07-01":
        raise ValueError("replay issuance is outside the development season")
    issue = features.attrs["issue_gameweek"]
    prior = history_before_target(history, issue, issued_at, require_kickoff_time=True)
    if not prior.empty:
        if "finalized_at" not in prior:
            raise ValueError("replay history requires fixture finalization timestamps")
        finalized = pd.to_datetime(prior["finalized_at"], utc=True, errors="raise")
        if finalized.isna().any():
            raise ValueError("replay history has missing finalization timestamps")
        prior = prior.loc[finalized.le(issued_at)]

    roster, club_fixtures, competitions = tuple(players), tuple(fixtures), tuple(contests)
    python_roles = classify_roles(roster, club_fixtures, context, contests=competitions)
    if set(features["player_id"]) - python_roles.keys():
        raise ValueError("role replay requires the complete eligible forecast roster")
    model = GlmDefL10SupK8Model()
    model.fit(prior)

    def forecast(config: RolePersistenceConfig | None) -> FixtureForecast:
        model.role_persistence = config
        return build_fixture_forecast(
            model, features, horizon, issued_at=issued_at, snapshot_id=context.snapshot_id, input_hash=input_hash,
        )

    benchmark, *rates = ROLE_PERSISTENCE_RATES
    arms = {benchmark: forecast(None)}
    arms.update((rate, forecast(RolePersistenceConfig(rate, python_roles))) for rate in rates)
    enriched = None
    if phase2_rate is not None:
        roles = classify_roles(
            roster, club_fixtures, context, contests=competitions, observations=observations, registry=registry,
        )
        if any(role.admitted_phase2_evidence for role in roles.values()):
            enriched = forecast(RolePersistenceConfig(phase2_rate, roles))
    return arms, enriched

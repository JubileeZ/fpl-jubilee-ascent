"""Versioned fixture-level Layer 1 handoff for team reconciliation."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from hashlib import sha256
import json
import math
import re
from typing import Literal, get_args

import pandas as pd

from features.live_snapshot import canonical_json_bytes
from features.role_persistence import RoleCohort
from models import get_default_model_name
from models.base import resolve_asof_target_gw
from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model
from models.learned_start_challenger import ROLE_PERSISTENCE_RATES, FixtureRoleDecay, role_decay
from models.participation_state_hybrid import _validate_oracle_state_columns

SCHEMA_VERSION = 1
MODEL_VERSION = "glm_def_l10_sup_k8@1"
_KEY = ["player_id", "fixture_id", "gameweek_id"]
_BENCHMARK = FixtureRoleDecay("incumbent", "benchmark", "champion_benchmark")


def _utc_issuance(issued_at: datetime) -> str:
    if issued_at.utcoffset() is None:
        raise ValueError("forecast issuance requires a timestamp with a UTC offset")
    return issued_at.astimezone(UTC).isoformat()


@dataclass(frozen=True)
class FixtureForecastRow:
    player_id: int
    club_id: int
    fixture_id: int
    gameweek_id: int
    position_id: int
    forecast_horizon: int
    p_start: float
    p_sub_in: float
    p_dnp: float
    xmins_if_start: float
    xmins_if_sub_in: float
    expected_minutes: float
    p_60: float
    projected_points: float
    role_classification: RoleCohort
    issuance_role_classification: RoleCohort
    evidence_status: str
    fallback_reason: str | None
    applied_decay: float
    reviewed: bool
    role_episode_id: str | None

    def __post_init__(self) -> None:
        ids = (self.player_id, self.club_id, self.fixture_id, self.gameweek_id, self.position_id)
        if any(type(value) is not int or value <= 0 for value in ids):
            raise ValueError("forecast IDs must be positive integers")
        if type(self.forecast_horizon) is not int or self.forecast_horizon < 0:
            raise ValueError("forecast horizon must be a non-negative integer")
        states = (self.p_start, self.p_sub_in, self.p_dnp)
        if any(not 0 <= p <= 1 for p in (*states, self.p_60)) or not math.isclose(
            sum(states), 1.0, abs_tol=1e-9, rel_tol=0.0
        ):
            raise ValueError("invalid participation probability distribution")
        if self.p_60 > self.p_start + self.p_sub_in + 1e-9:
            raise ValueError("60-minute probability exceeds appearance probability")
        minutes = (self.xmins_if_start, self.xmins_if_sub_in, self.expected_minutes)
        if any(not math.isfinite(value) or value < 0.0 for value in minutes):
            raise ValueError("forecast minutes must be finite and non-negative")
        if not math.isfinite(self.projected_points):
            raise ValueError("projected points must be finite")
        roles = get_args(RoleCohort)
        if (
            self.applied_decay not in ROLE_PERSISTENCE_RATES
            or self.role_classification not in roles
            or self.issuance_role_classification not in roles
        ):
            raise ValueError("invalid forecast role or applied decay")
        if self.evidence_status not in ("benchmark", "reviewed", "unreviewed", "admissible"):
            raise ValueError("invalid forecast evidence status")
        if type(self.reviewed) is not bool or self.evidence_status == "reviewed" and not self.reviewed:
            raise ValueError("invalid forecast review status")
        if self.role_episode_id is not None and (
            not isinstance(self.role_episode_id, str) or not self.role_episode_id.strip()
        ):
            raise ValueError("role episode ID must be a non-empty string when present")
        if self.fallback_reason is not None and (
            not isinstance(self.fallback_reason, str) or not self.fallback_reason.strip()
        ):
            raise ValueError("fallback reason must be a non-empty string when present")


@dataclass(frozen=True)
class FixtureForecast:
    schema_version: int
    model_version: str
    scope: Literal["champion", "research"]
    issued_at: str
    issue_gameweek: int
    snapshot_id: str
    input_hash: str
    config_hash: str
    rows: tuple[FixtureForecastRow, ...]
    configured_decay: float = _BENCHMARK.applied_decay
    evidence_hash: str | None = None

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != SCHEMA_VERSION:
            raise ValueError("unsupported fixture forecast schema version")
        if not isinstance(self.model_version, str) or not self.model_version.strip():
            raise ValueError("fixture forecast requires a model version")
        if self.scope not in ("champion", "research"):
            raise ValueError("invalid fixture forecast scope")
        if self.issued_at != _utc_issuance(datetime.fromisoformat(self.issued_at)):
            raise ValueError("forecast issuance must use canonical UTC format")
        if not isinstance(self.snapshot_id, str) or not self.snapshot_id.strip():
            raise ValueError("fixture forecast requires an input snapshot identity")
        if any(not re.fullmatch("[0-9a-f]{64}", value) for value in (self.input_hash, self.config_hash)):
            raise ValueError("fixture forecast requires SHA-256 input and configuration hashes")
        if self.evidence_hash is not None and not re.fullmatch("[0-9a-f]{64}", self.evidence_hash):
            raise ValueError("fixture forecast evidence hash requires a SHA-256 digest")
        if self.configured_decay not in ROLE_PERSISTENCE_RATES or (
            self.scope == "champion" and self.configured_decay != _BENCHMARK.applied_decay
        ):
            raise ValueError("invalid configured forecast decay")
        if type(self.issue_gameweek) is not int or self.issue_gameweek <= 0:
            raise ValueError("forecast issue Gameweek must be a positive integer")
        keys: set[tuple[int, int]] = set()
        for row in self.rows:
            key = (row.player_id, row.fixture_id)
            if key in keys or row.gameweek_id - self.issue_gameweek != row.forecast_horizon:
                raise ValueError("duplicate player-fixture or invalid forecast clock")
            if row.applied_decay not in (_BENCHMARK.applied_decay, self.configured_decay):
                raise ValueError("fixture applied decay differs from the configured rate")
            keys.add(key)

    def to_json(self) -> bytes:
        return canonical_json_bytes(asdict(self))

    @classmethod
    def from_json(cls, payload: str | bytes) -> FixtureForecast:
        raw = json.loads(payload)
        if not isinstance(raw, dict) or not isinstance(raw.get("rows"), list):
            raise ValueError("fixture forecast must be an object with a row list")
        try:
            return cls(**{**raw, "rows": tuple(FixtureForecastRow(**row) for row in raw["rows"])})
        except TypeError as exc:
            raise ValueError("invalid fixture forecast fields") from exc


def build_fixture_forecast(
    model: GlmDefL10SupK8Model,
    features_df: pd.DataFrame,
    horizon: int,
    *,
    issued_at: datetime,
    snapshot_id: str,
    input_hash: str,
) -> FixtureForecast:
    """Bind fitted fixture predictions to a common feature/history digest and a separate role-evidence digest."""
    issued = _utc_issuance(issued_at)
    if "issue_gameweek" not in features_df.attrs:
        raise ValueError("fixture forecast requires an explicit issue Gameweek")
    if _validate_oracle_state_columns(features_df):
        raise ValueError("fixture forecast requires native participation inputs")
    config = model.role_persistence
    if config is not None:
        for assessment in config.assessments.values():
            context = assessment.context
            if context is None or context.snapshot_id != snapshot_id or not (
                context.evaluated_at <= issued_at < context.deadline_at
            ):
                raise ValueError("role assessments must come from the forecast snapshot before issuance")
    issue = resolve_asof_target_gw(features_df, pd.DataFrame())
    if not (
        model.name == get_default_model_name()
        and type(model) is GlmDefL10SupK8Model
        and (model.ridge_lam, model.l2_club, model.support_k) == (
            GlmDefL10SupK8Model.ridge_lam, GlmDefL10SupK8Model.l2_club, GlmDefL10SupK8Model.support_k
        )
    ):
        raise ValueError("fixture forecast requires the incumbent model and settings")
    scope = "champion" if config is None else "research"
    predictions = model.predict(features_df, horizon)
    evidence_hash = sha256(json.dumps(
        [asdict(assessment) for _, assessment in sorted(config.assessments.items())],
        default=_evidence_json_value, sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest() if config is not None else None
    config_hash = sha256(canonical_json_bytes({
        "model_version": MODEL_VERSION,
        "role_decay": config.rate if config is not None else _BENCHMARK.applied_decay,
        "scope": scope,
        "horizon": horizon,
        "ridge_lam": model.ridge_lam,
        "l2_club": model.l2_club,
        "support_k": model.support_k,
    })).hexdigest()
    details = predictions.attrs.get("role_persistence_details", {})
    real = predictions.loc[predictions["fixture_id"].ge(0)] if not predictions.empty else pd.DataFrame()
    rows: list[FixtureForecastRow] = []
    if not real.empty:
        real = real.merge(
            features_df[[*_KEY, "club_id", "position_id"]], on=_KEY, how="left", validate="one_to_one"
        )
        if real[["club_id", "position_id"]].isna().to_numpy().any():
            raise ValueError("fixture forecast requires a source club and position for each prediction")
        for entry in real.sort_values(["gameweek_id", "fixture_id", "player_id"]).to_dict(orient="records"):
            pid, club, fixture, gw = map(int, (entry["player_id"], entry["club_id"], entry["fixture_id"], entry["gameweek_id"]))
            detail = details.get((pid, fixture))
            if detail is None:
                detail = _BENCHMARK if config is None else role_decay(
                    config, player_id=pid, club_id=club, gameweek=gw, adjustment=None, minutes_override=False
                )
            assessment = config.assessments.get(pid) if config is not None else None
            issuance_role = assessment.cohort if assessment is not None and assessment.club_id == club else (
                detail.role_classification
            )
            rows.append(FixtureForecastRow(
                player_id=pid, club_id=club, fixture_id=fixture, gameweek_id=gw, position_id=int(entry["position_id"]),
                forecast_horizon=gw - issue, p_start=float(entry["p_start"]), p_sub_in=float(entry["p_sub_in"]),
                p_dnp=float(entry["p_dnp"]), xmins_if_start=float(entry["xmins_if_start"]),
                xmins_if_sub_in=float(entry["xmins_if_sub_in"]), expected_minutes=float(entry["projected_minutes"]),
                p_60=float(entry["p_start"] * entry["p_60_if_start"] + entry["p_sub_in"] * entry["p_60_if_sub_in"]),
                projected_points=float(entry["projected_points"]), role_classification=detail.role_classification,
                issuance_role_classification=issuance_role,
                evidence_status=detail.evidence_status, fallback_reason=detail.fallback_reason,
                applied_decay=detail.applied_decay, reviewed=detail.reviewed, role_episode_id=detail.role_episode_id,
            ))
    return FixtureForecast(
        SCHEMA_VERSION, MODEL_VERSION, scope, issued, issue, snapshot_id, input_hash, config_hash, tuple(rows),
        config.rate if config is not None else _BENCHMARK.applied_decay, evidence_hash,
    )


def _evidence_json_value(value: object) -> str:
    if isinstance(value, datetime):
        return _utc_issuance(value)
    raise TypeError(f"unsupported role evidence value {type(value).__name__}")

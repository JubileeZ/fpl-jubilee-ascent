"""Serving implementation of the frozen issue-292 minutes and goals bundle."""

from __future__ import annotations

import math
from typing import NamedTuple, cast

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from scipy.optimize import brentq

from models.base import resolve_asof_target_gw
from models.def_xg_shrink_challenger import DefXgShrinkChallengerModel
from models.face_value_challenger import FaceValueChallengerModel
from models.learned_start_challenger import (
    blend_states,
    learned_start_probabilities,
    target_start_probabilities,
)
from models.participation_state_hybrid import _validate_oracle_state_columns

_KEYS = ("player_id", "gameweek_id", "fixture_id")
_HISTORY_COLUMNS = (*_KEYS, "minutes", "expected_goals")
_OUTFIELD = (2, 3, 4)
_BANDS = (0, 1, 2)
_DECAY = 0.95
_LOWER_HAZARD = 1e-6
_UPPER_HAZARD = 20.0
FloatArray = NDArray[np.float64]


class _XgEstimate(NamedTuple):
    hazard: float
    positive_amounts: tuple[float, ...]
    single_mean_xg_per90: float

    def fixture_xg(self, minutes: float) -> tuple[float, float]:
        exposure = min(minutes, 90.0) / 90.0
        band = sum(minutes > edge for edge in (30.0, 60.0))
        return (
            -math.expm1(-self.hazard * exposure) * self.positive_amounts[band],
            self.single_mean_xg_per90 * exposure,
        )


def _fit_hazard(
    positive_exposure: FloatArray,
    positive_weight: FloatArray,
    negative_exposure: float,
    prior_positive: float = 0.0,
    prior_negative: float = 0.0,
) -> float:
    """Solve the bounded weighted Bernoulli likelihood through its score."""

    def derivative(hazard: float) -> float:
        positive_term = np.dot(
            positive_weight, positive_exposure / np.expm1(hazard * positive_exposure)
        )
        return float(
            positive_term
            + prior_positive / math.expm1(hazard)
            - negative_exposure
            - prior_negative
        )

    if derivative(_LOWER_HAZARD) <= 0.0:
        return _LOWER_HAZARD
    if derivative(_UPPER_HAZARD) >= 0.0:
        return _UPPER_HAZARD
    return cast(float, brentq(derivative, _LOWER_HAZARD, _UPPER_HAZARD, full_output=False))


def _prepare_history(history: pd.DataFrame) -> pd.DataFrame:
    if history.empty:
        return pd.DataFrame(columns=list(_HISTORY_COLUMNS))
    prepared = history.loc[:, list(_HISTORY_COLUMNS)].apply(
        pd.to_numeric, errors="coerce"
    )
    identities = prepared.loc[:, list(_KEYS)].to_numpy(dtype=float)
    if not (
        np.isfinite(identities).all()
        and (identities > 0.0).all()
        and (identities == np.floor(identities)).all()
    ):
        raise ValueError("EXT-38 requires positive integer player-fixture history keys")
    if prepared.duplicated(list(_KEYS)).any():
        raise ValueError("EXT-38 requires unique player-fixture history keys")
    minutes = prepared["minutes"]
    xg = prepared["expected_goals"]
    valid = np.isfinite(minutes) & minutes.gt(0.0) & np.isfinite(xg) & xg.ge(0.0)
    return prepared.loc[valid].copy()


def _fit_position(pool: pd.DataFrame, k: float) -> dict[int, _XgEstimate]:
    positives = cast(pd.DataFrame, pool[pool["expected_goals"].gt(0.0)])
    if positives.empty:
        return {}

    hazard = _fit_hazard(
        positives["exposure"].to_numpy(dtype=np.float64),
        positives["weight"].to_numpy(dtype=np.float64),
        float(pool.loc[pool["expected_goals"].eq(0.0), "weighted_exposure"].sum()),
    )
    prior_positive = k * -math.expm1(-hazard)
    prior_negative = k - prior_positive
    prior_rate = float(pool["weighted_xg"].sum() / pool["weighted_exposure"].sum())
    pooled_mean = float(positives["weighted_xg"].sum() / positives["weight"].sum())
    by_band = cast(pd.DataFrame, positives.groupby("duration_band")[["weighted_xg", "weight"]].sum())
    prior_amount = (
        (by_band["weighted_xg"] / by_band["weight"]).reindex(_BANDS).fillna(pooled_mean)
    )

    estimates: dict[int, _XgEstimate] = {}
    for player_id, rows in pool.groupby("player_id"):
        player_positive = cast(pd.DataFrame, rows[rows["expected_goals"].gt(0.0)])
        fitted_hazard = _fit_hazard(
            player_positive["exposure"].to_numpy(dtype=np.float64),
            player_positive["weight"].to_numpy(dtype=np.float64),
            float(rows.loc[rows["expected_goals"].eq(0.0), "weighted_exposure"].sum()),
            prior_positive,
            prior_negative,
        )
        band_totals = cast(
            pd.DataFrame, player_positive.groupby("duration_band")[["weighted_xg", "weight"]].sum(),
        )
        player_bands = band_totals.reindex(_BANDS, fill_value=0.0)
        amounts = (player_bands["weighted_xg"] + k * prior_amount) / (
            player_bands["weight"] + k
        )
        single_mean = (rows["weighted_xg"].sum() + k * prior_rate) / (
            rows["weighted_exposure"].sum() + k
        )
        estimates[int(cast(int, player_id))] = _XgEstimate(
            fitted_hazard, tuple(map(float, amounts)), float(single_mean)
        )
    return estimates


class Bundle292MinutesGoalsModel(DefXgShrinkChallengerModel):
    """Combine 0.70 start-probability decay with the fixed EXT-38 xG correction.

    Source prototype SHA-256: 377a1cd096bd3f17b723d4b2c3f175d9d93b38cc644c3c4c409b4a1976747c69.
    Keep xG correction inside the state scorer, after the Champion's DEF rate
    shrinkage. Estimate the correction and start probabilities from causal history.
    """

    def __init__(self) -> None:
        super().__init__()
        self._two_part_history = pd.DataFrame()
        self._estimates: dict[int, _XgEstimate] = {}
        self._custom_p_target: dict[tuple[int, int], float] = {}

    @property
    def name(self) -> str:
        return "bundle_292_minutes_goals"

    def fit(self, history_df: pd.DataFrame) -> None:
        two_part_history = _prepare_history(history_df)
        super().fit(history_df)
        self._two_part_history = two_part_history

    def _state_probabilities(self, row: pd.Series) -> tuple[float, float, float]:
        fixture = cast(int | float | None, row.get("fixture_id"))
        if self._custom_p_target and fixture is not None and not pd.isna(fixture):
            target = self._custom_p_target.get((int(cast(int, row["player_id"])), int(fixture)))
            if target is not None:
                return blend_states(*FaceValueChallengerModel._state_probabilities(row), target)
        return super()._state_probabilities(row)

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        use_custom_start = not features_df.empty and not _validate_oracle_state_columns(features_df)
        issue = resolve_asof_target_gw(features_df, self._raw_history)
        if use_custom_start:
            self._custom_p_target = target_start_probabilities(
                features_df,
                learned_start_probabilities(self._raw_history, features_df),
                target_gw=issue,
                decay=0.70,
            )
        try:
            self._fit_fixture_xg(features_df, issue)
            return super().predict(features_df, horizon)
        finally:
            self._custom_p_target = {}

    def _fit_fixture_xg(self, features_df: pd.DataFrame, issue: int) -> None:
        self._estimates = {}
        roster = cast(pd.DataFrame, features_df[["player_id", "position_id"]].drop_duplicates())
        if roster["player_id"].duplicated().any():
            raise ValueError("EXT-38 requires one issue-time position per player")
        if self._two_part_history.empty:
            return

        prior = self._two_part_history.loc[self._two_part_history["gameweek_id"].lt(issue)].copy()
        prior["position_id"] = prior["player_id"].map(roster.set_index("player_id")["position_id"])
        prior = prior[prior["position_id"].isin(_OUTFIELD)].copy()
        duration = prior["minutes"].clip(upper=90.0)
        prior["exposure"] = duration / 90.0
        prior["weight"] = _DECAY ** (issue - 1 - prior["gameweek_id"])
        prior["duration_band"] = duration.gt(30.0).astype(int) + duration.gt(60.0)
        prior["weighted_exposure"] = prior["weight"] * prior["exposure"]
        prior["weighted_xg"] = prior["weight"] * prior["expected_goals"]
        for position, group in prior.groupby("position_id"):
            self._estimates.update(_fit_position(group, 16.0 if position == 2 else 8.0))

    def _project_event_components(
        self,
        row: pd.Series,
        position: str,
        expected_minutes: float,
        *,
        clean_sheet_minutes: float,
        p_sixty_mins: float,
    ) -> dict[str, float]:
        estimate = self._estimates.get(int(cast(int, row["player_id"])))
        xg_per90 = cast(float | None, row.get("per90_xg", 0.0))
        base_rate = float(xg_per90) if xg_per90 is not None and pd.notna(xg_per90) else 0.0
        exposure = expected_minutes / 90.0
        if estimate is not None and exposure > 0.0 and base_rate > 0.0:
            two_part, matched_xg = estimate.fixture_xg(expected_minutes)
            adjusted_rate = max(0.0, base_rate + (two_part - matched_xg) / exposure)
            if adjusted_rate != base_rate:
                row = row.copy()
                row["per90_xg"] = adjusted_rate
        return super()._project_event_components(
            row,
            position,
            expected_minutes,
            clean_sheet_minutes=clean_sheet_minutes,
            p_sixty_mins=p_sixty_mins,
        )

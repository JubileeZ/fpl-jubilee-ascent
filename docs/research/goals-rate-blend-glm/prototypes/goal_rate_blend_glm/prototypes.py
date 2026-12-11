"""One pooled blended-target Goals GLM candidate, isolated from the serving registry."""

from __future__ import annotations

from typing import cast

import numpy as np
import pandas as pd

from models.base import BaseModel, resolve_asof_target_gw
from models.def_xg_shrink_challenger import _RATIO_CLIP, shrunk_xg_rates
from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model
from models.multi_feature_assist_challenger import (
    _attach_club,
    _club_asof,
    _club_fixture_table,
    _poisson_ridge,
)
from models.participation_state_hybrid import _validate_oracle_state_columns

_MODEL_NAME = "goal_rate_blend_l10"
_HISTORY_COLUMNS = (
    "player_id", "fixture_id", "gameweek_id", "opponent_club_id", "was_home", "minutes",
    "expected_goals", "goals_scored", "threat",
)
_DECAY = 0.95
_PSEUDO_MINUTES = 360.0
_FINISHING_K = 1800.0
_RIDGE_LAMBDA = 10.0
_RATE_FLOOR = 0.01
_MULTIPLIER_CLIP = (0.25, 4.0)
_MIN_TRAIN_GWS = 3
_MIN_TRAIN_ROWS = 200
_GOALKEEPER = 1
_DEFENDER = 2
_MIDFIELDER = 3
_OUTFIELD_POSITIONS = (2, 3, 4)
_DEF_XG_SHRINK = {2: 2400.0}
_EXT38_BANDS = (0, 1, 2)
_BAND_EDGES = (30.0, 60.0)


def _duration_band(minutes: float) -> int:
    return int(minutes > _BAND_EDGES[0]) + int(minutes > _BAND_EDGES[1])


def _finishing_offsets(prior: pd.DataFrame, players: np.ndarray) -> pd.Series:
    if prior.empty:
        return pd.Series(0.0, index=pd.Index(players, name="player_id"), dtype=float)
    played = prior.loc[prior["minutes"].gt(0.0)].copy()
    if played.empty:
        return pd.Series(0.0, index=pd.Index(players, name="player_id"), dtype=float)
    played["residual"] = played["goals_scored"] - played["expected_goals"]
    pooled = played.groupby("player_id").agg(residual=("residual", "sum"), minutes=("minutes", "sum"))
    offsets = pooled["residual"] * 90.0 / (pooled["minutes"] + _FINISHING_K)
    return offsets.reindex(players).fillna(0.0)


def _xg_rates_asof(prior: pd.DataFrame, positions: pd.Series, players: np.ndarray) -> pd.Series:
    idx = pd.Index(players, name="player_id")
    played = prior.loc[prior["minutes"].gt(0.0)].copy()
    if played.empty:
        return pd.Series(0.0, index=idx, dtype=float)
    played["position"] = played["player_id"].map(positions).fillna(_MIDFIELDER)
    by_pos = cast(pd.DataFrame, played.groupby("position")[["expected_goals", "minutes"]].sum())
    pos_rates = (by_pos["expected_goals"] / by_pos["minutes"].clip(lower=1.0) * 90.0).to_dict()
    fallback = positions.reindex(idx).fillna(_MIDFIELDER).map(pos_rates).fillna(0.0)
    shrunk = shrunk_xg_rates(played, positions, _DEF_XG_SHRINK)
    return shrunk.reindex(idx).fillna(fallback)


def _threat_rates_asof(prior: pd.DataFrame, positions: pd.Series, players: np.ndarray) -> pd.Series:
    idx = pd.Index(players, name="player_id")
    played = prior.loc[prior["minutes"].gt(0.0)].copy()
    if played.empty:
        return pd.Series(0.0, index=idx, dtype=float)
    played["threat"] = played["threat"].clip(lower=0.0)
    played["position"] = played["player_id"].map(positions).fillna(_MIDFIELDER)
    by_position = cast(pd.DataFrame, played.groupby("position")[["threat", "minutes"]].sum())
    position_rates = (by_position["threat"] / by_position["minutes"].clip(lower=1.0) * 90.0).to_dict()
    last_gw = played.groupby("player_id")["gameweek_id"].transform("max")
    weight = _DECAY ** np.maximum(0.0, last_gw - played["gameweek_id"])
    sums = cast(
        pd.DataFrame,
        pd.DataFrame(
            {
                "threat": played["threat"] * weight,
                "minutes": played["minutes"] * weight,
                "player_id": played["player_id"],
            }
        ).groupby("player_id").sum(),
    )
    player_positions = positions.reindex(idx).fillna(_MIDFIELDER)
    prior_rate = player_positions.map(position_rates).fillna(0.0)
    weighted_minutes = sums["minutes"].reindex(idx).fillna(0.0)
    weighted_threat = sums["threat"].reindex(idx).fillna(0.0)
    return (weighted_threat + prior_rate / 90.0 * _PSEUDO_MINUTES) / (
        weighted_minutes + _PSEUDO_MINUTES
    ) * 90.0


def _design(frame: pd.DataFrame) -> np.ndarray:
    position = frame["position"].to_numpy(dtype=int)
    threat = np.log(frame["threat_rate"].to_numpy(dtype=float).clip(min=0.0) + 1.0)
    is_def = (position == _DEFENDER).astype(float)
    is_fwd = (position == 4).astype(float)
    band_0 = (frame["duration_band"].to_numpy(dtype=int) == 0).astype(float)
    band_1 = (frame["duration_band"].to_numpy(dtype=int) == 1).astype(float)
    log_opp_def = np.log(frame["opp_def"].to_numpy(dtype=float).clip(min=1e-6))
    log_team_att = np.log(frame["team_att"].to_numpy(dtype=float).clip(min=1e-6))
    return np.column_stack(
        [
            threat,
            is_def,
            is_fwd,
            threat * is_def,
            threat * is_fwd,
            band_0,
            band_1,
            is_def * band_0,
            is_def * band_1,
            is_fwd * band_0,
            is_fwd * band_1,
            log_opp_def,
            log_team_att,
            frame["home"].to_numpy(dtype=float),
        ]
    )


class GoalRateBlendGLMPrototype(GlmDefL10SupK8Model):
    """Champion with a blended-target, position/threat/minute-band Goals GLM."""

    def __init__(self) -> None:
        super().__init__()
        self._goal_history = pd.DataFrame()
        self._goal_beta: np.ndarray | None = None
        self._goal_mu: np.ndarray | None = None
        self._goal_sd: np.ndarray | None = None
        self._goal_multipliers: dict[tuple[int, int, int], float] = {}
        self._goal_glm_active = False

    @property
    def name(self) -> str:
        return _MODEL_NAME

    def fit(self, history_df: pd.DataFrame) -> None:
        super().fit(history_df)
        if history_df.empty or not set(_HISTORY_COLUMNS).issubset(history_df.columns):
            self._goal_history = pd.DataFrame()
            return
        history = history_df.loc[:, list(_HISTORY_COLUMNS)].copy()
        numeric = [column for column in _HISTORY_COLUMNS if column != "was_home"]
        history[numeric] = history[numeric].apply(pd.to_numeric, errors="coerce")
        history = history.replace([np.inf, -np.inf], np.nan)
        keys = ["player_id", "fixture_id", "gameweek_id", "opponent_club_id"]
        valid = history[keys].fillna(0).gt(0).all(axis=1)
        history = history.loc[valid].drop_duplicates(subset=["player_id", "fixture_id"], keep="last").copy()
        for col in ("minutes", "expected_goals", "goals_scored", "threat"):
            history[col] = history[col].fillna(0.0).clip(lower=0.0)
        history["was_home"] = history["was_home"].astype(bool)
        self._goal_history = history.reset_index(drop=True)

    def _goal_training_rows(self, features_df: pd.DataFrame, issue: int) -> pd.DataFrame:
        if self._goal_history.empty:
            return pd.DataFrame()
        hist = self._goal_history.loc[self._goal_history["gameweek_id"].lt(issue)]
        if hist.empty or hist["gameweek_id"].nunique() < _MIN_TRAIN_GWS:
            return pd.DataFrame()
        positions = cast(
            pd.Series,
            features_df.drop_duplicates("player_id").set_index("player_id")["position_id"],
        )
        club_fx = _club_fixture_table(hist.loc[hist["minutes"].gt(0.0)])
        if club_fx.empty:
            return pd.DataFrame()
        club_of = club_fx.drop_duplicates(["fixture_id", "opp"]).set_index(["fixture_id", "opp"])["club"]
        rows: list[pd.DataFrame] = []
        for gw in sorted(hist["gameweek_id"].unique()):
            prior = hist.loc[hist["gameweek_id"].lt(gw)]
            if int(gw) < 2 or prior.empty:
                continue
            target = hist.loc[
                hist["gameweek_id"].eq(gw) & hist["minutes"].gt(0.0)
            ].copy()
            target["position"] = target["player_id"].map(positions).fillna(_MIDFIELDER).astype(int)
            target = target.loc[target["position"].isin(_OUTFIELD_POSITIONS)]
            if target.empty:
                continue

            player_ids = target["player_id"].to_numpy(dtype=int)
            xg_prior = _xg_rates_asof(prior, positions, player_ids)
            finishing = _finishing_offsets(prior, player_ids)
            base_rate = (xg_prior.to_numpy(dtype=float) + finishing.to_numpy(dtype=float)).clip(
                min=_RATE_FLOOR
            )
            threat_rate = _threat_rates_asof(prior, positions, player_ids).to_numpy(dtype=float)
            clubs, league = _club_asof(club_fx, int(gw))
            own = club_of.reindex(
                pd.MultiIndex.from_arrays([target["fixture_id"], target["opponent_club_id"]])
            ).to_numpy()
            context = _attach_club(
                pd.DataFrame(
                    {
                        "position": target["position"].to_numpy(dtype=int),
                        "threat_rate": threat_rate,
                        "duration_band": target["minutes"].map(_duration_band).to_numpy(dtype=int),
                        "home": target["was_home"].astype(float).to_numpy(dtype=float),
                        "minutes": target["minutes"].to_numpy(dtype=float),
                        "y": (
                            0.5 * target["goals_scored"].clip(lower=0.0)
                            + 0.5 * target["expected_goals"].clip(lower=0.0)
                        ).to_numpy(dtype=float),
                        "base_rate": base_rate,
                    }
                ),
                own,
                target["opponent_club_id"].to_numpy(),
                clubs,
                league,
            )
            rows.append(context)
        return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()

    def _fit_goal_glm(self, features_df: pd.DataFrame, issue: int) -> bool:
        self._goal_beta = self._goal_mu = self._goal_sd = None
        train = self._goal_training_rows(features_df, issue)
        if train.empty or len(train) < _MIN_TRAIN_ROWS:
            return False
        design = _design(train)
        mean = design.mean(axis=0)
        raw_sd = design.std(axis=0)
        scale = np.where(raw_sd > 1e-9, raw_sd, 1.0)
        exposure = train["minutes"].to_numpy(dtype=float) / 90.0
        offset = np.log(exposure.clip(min=1e-9)) + np.log(train["base_rate"].to_numpy(dtype=float))
        beta = _poisson_ridge(
            (design - mean) / scale,
            train["y"].to_numpy(dtype=float),
            offset,
            _RIDGE_LAMBDA,
        )
        if not np.all(np.isfinite(beta)):
            return False
        self._goal_beta, self._goal_mu, self._goal_sd = beta, mean, scale
        return True

    def _predict_goal_multipliers(self, features_df: pd.DataFrame, issue: int) -> dict[tuple[int, int, int], float]:
        if self._goal_beta is None or self._goal_mu is None or self._goal_sd is None:
            return {}
        hist = self._goal_history.loc[self._goal_history["gameweek_id"].lt(issue)]
        club_fx = _club_fixture_table(hist.loc[hist["minutes"].gt(0.0)])
        if club_fx.empty:
            return {}
        clubs, league = _club_asof(club_fx, issue)
        fx = features_df.loc[
            features_df["fixture_id"].ge(0) & features_df["position_id"].isin(_OUTFIELD_POSITIONS)
        ].drop_duplicates(["player_id", "fixture_id"])
        if fx.empty:
            return {}
        ids = fx["player_id"].to_numpy(dtype=int)
        repeated = pd.concat([fx.assign(duration_band=band) for band in _EXT38_BANDS], ignore_index=True)
        context = _attach_club(
            pd.DataFrame(
                {
                    "player_id": np.tile(ids, len(_EXT38_BANDS)),
                    "fixture_id": np.tile(fx["fixture_id"].to_numpy(dtype=int), len(_EXT38_BANDS)),
                    "position": np.tile(fx["position_id"].to_numpy(dtype=int), len(_EXT38_BANDS)),
                    "threat_rate": np.tile(
                        cast(pd.Series, pd.to_numeric(fx["per90_threat"], errors="coerce"))
                        .fillna(0.0)
                        .to_numpy(dtype=float),
                        len(_EXT38_BANDS),
                    ),
                    "duration_band": repeated["duration_band"].to_numpy(dtype=int),
                    "home": np.tile(fx["is_home"].astype(float).to_numpy(dtype=float), len(_EXT38_BANDS)),
                }
            ),
            np.tile(fx["club_id"].to_numpy(dtype=int), len(_EXT38_BANDS)),
            np.tile(fx["opponent_id"].to_numpy(dtype=int), len(_EXT38_BANDS)),
            clubs,
            league,
        )
        design = _design(context)
        multipliers = np.clip(
            np.exp(self._goal_beta[0] + ((design - self._goal_mu) / self._goal_sd) @ self._goal_beta[1:]),
            *_MULTIPLIER_CLIP,
        )
        return {
            (int(pid), int(fid), int(band)): float(multiplier)
            for pid, fid, band, multiplier in zip(
                context["player_id"], context["fixture_id"], context["duration_band"], multipliers, strict=True
            )
        }

    def _scale_oop_def_xg(self, features_df: pd.DataFrame, issue: int) -> pd.DataFrame:
        if not self._goal_glm_active:
            return super()._scale_oop_def_xg(features_df, issue)
        xg_hist = cast(pd.DataFrame, self._xg_hist)
        hist = xg_hist.loc[xg_hist["gameweek_id"].lt(int(issue))]
        if hist.empty or features_df.empty:
            return features_df
        positions = cast(
            pd.Series,
            features_df.drop_duplicates("player_id").set_index("player_id")["position_id"],
        )
        old_rates = shrunk_xg_rates(hist, positions, {})
        new_rates = shrunk_xg_rates(hist, positions, _DEF_XG_SHRINK)
        ratio = (new_rates / old_rates.where(old_rates.gt(1e-9))).fillna(1.0).clip(*_RATIO_CLIP)
        scaled = features_df.copy()
        scaled["per90_xg"] = scaled["per90_xg"] * scaled["player_id"].map(ratio).fillna(1.0).to_numpy()
        return scaled

    def _fit_fixture_xg(self, features_df: pd.DataFrame, issue: int) -> None:
        if self._goal_glm_active:
            self._estimates = {}
            return
        super()._fit_fixture_xg(features_df, issue)

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        if features_df.empty:
            return super().predict(features_df, horizon)
        issue = resolve_asof_target_gw(features_df, self._raw_history)
        fitted = not _validate_oracle_state_columns(features_df) and self._fit_goal_glm(features_df, issue)
        self._goal_multipliers = self._predict_goal_multipliers(features_df, issue) if fitted else {}
        self._goal_glm_active = bool(self._goal_multipliers)
        try:
            return super().predict(features_df, horizon)
        finally:
            self._goal_glm_active = False
            self._goal_multipliers = {}
            self._goal_beta = self._goal_mu = self._goal_sd = None

    def _project_event_components(
        self,
        row: pd.Series,
        position: str,
        expected_minutes: float,
        *,
        clean_sheet_minutes: float,
        p_sixty_mins: float,
    ) -> dict[str, float]:
        components = super()._project_event_components(
            row,
            position,
            expected_minutes,
            clean_sheet_minutes=clean_sheet_minutes,
            p_sixty_mins=p_sixty_mins,
        )
        fixture = row.get("fixture_id")
        if not self._goal_glm_active or position == "GK" or fixture is None or pd.isna(fixture):
            return components
        band = _duration_band(expected_minutes)
        multiplier = self._goal_multipliers.get((int(cast(int, row["player_id"])), int(cast(int, fixture)), band))
        if multiplier is None:
            return components
        old_xp = float(components["xp_goals"])
        row_scaled = row.copy()
        row_scaled["attack_multiplier"] = multiplier
        scaled = super()._project_event_components(
            row_scaled,
            position,
            expected_minutes,
            clean_sheet_minutes=clean_sheet_minutes,
            p_sixty_mins=p_sixty_mins,
        )
        new_xp = float(scaled["xp_goals"])
        components["projected_points"] = float(components["projected_points"]) + (new_xp - old_xp)
        components["xp_goals"] = new_xp
        return components


PROTOTYPES: dict[str, type[BaseModel]] = {_MODEL_NAME: GoalRateBlendGLMPrototype}
FEATURES: dict[str, tuple[str, ...]] = {
    _MODEL_NAME: (
        "features.player_id",
        "features.fixture_id",
        "features.gameweek_id",
        "features.position_id",
        "features.club_id",
        "features.opponent_id",
        "features.is_home",
        "features.per90_xg",
        "features.per90_threat",
        "features.attack_multiplier",
        *(f"history.{col}" for col in _HISTORY_COLUMNS),
        "local.base_rate",
        "local.club",
        "local.duration_band",
        "local.home",
        "local.opp",
        "local.opp_def",
        "local.position",
        "local.residual",
        "local.team_att",
        "local.threat_rate",
        "local.y",
        "local.projected_points",
        "local.xp_goals",
    )
}
COMPONENTS: dict[str, str] = {_MODEL_NAME: "xp_goals"}

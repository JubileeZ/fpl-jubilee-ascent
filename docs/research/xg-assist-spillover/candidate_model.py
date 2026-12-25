"""Isolated GlmDefL10SupK8Model candidate prototypes for xG -> FPL assists spillover.

Strictly non-locked hypotheses derived from the causal Gates 1-5 screen:
- xg_ast_spill_full: additive causal per-position ridge spillover gamma_pos * g_state
  added to xp_assists inside _project_event_components (propagates to xp_bonus and projected_points).
- xg_ast_spill_half: dampened 0.5 * gamma_pos * g_state spillover.
- xg_ast_glm_l10: causal Official-assist Ridge Poisson GLM (lambda=10) adding xG, threat,
  and outfield position indicators on top of Champion assist covariates.

All variants keep GKP unchanged, fall back to exact Champion behavior with fewer than
3 prior completed gameweeks, preserve p_start and Oracle state pass-through, and clear
temporary per-predict state in finally blocks.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from models.base import resolve_asof_target_gw
from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model
from models.multi_feature_assist_challenger import _club_asof, _club_fixture_table, _poisson_ridge
from models.native_scoring_context import native_scoring_row
from models.scoring_matrix import event_points

_DECAY = 0.95
_PSEUDO_MINUTES = 360.0
_MIN_TRAIN_GWS = 3
_MIN_TRAIN_ROWS = 200
_SPILL_RIDGE = 20.0
_SPILL_MAX_GAMMA = 0.50
_RIDGE_LAMBDA = 10.0
_RATE_FLOOR = 0.01
_CLUB_FLOOR = 0.10
_MULT_CLIP = (0.25, 4.0)
_OUT_RATE_CEIL = 2.50
_OUTFIELD_POS_IDS: tuple[int, ...] = (2, 3, 4)
_POS_CODE_TO_ID: dict[str, int] = {"D": 2, "M": 3, "F": 4}
_GOAL_PTS_WEIGHTS: dict[int, float] = {2: 6.0, 3: 5.0, 4: 4.0}
_SPILL_HIST_COLS: tuple[str, ...] = (
    "player_id",
    "gameweek_id",
    "minutes",
    "expected_goals",
    "expected_assists",
    "assists",
)
_GLM_HIST_COLS: tuple[str, ...] = (
    "player_id",
    "fixture_id",
    "gameweek_id",
    "opponent_club_id",
    "was_home",
    "minutes",
    "expected_goals",
    "expected_assists",
    "assists",
    "creativity",
    "threat",
)
_GLM_PLAYER_SUMS: tuple[str, ...] = ("expected_assists", "creativity", "expected_goals", "threat")


def _position_map(features_df: pd.DataFrame) -> pd.Series:
    return (
        features_df.drop_duplicates("player_id")
        .set_index("player_id")["position_id"]
        .astype(int)
    )


def _player_asof_glm(prior: pd.DataFrame, positions: pd.Series, players: np.ndarray) -> pd.DataFrame:
    """Recency-weighted per-90 attacking rates shrunk toward position mean."""
    played = prior.loc[prior["minutes"] > 0.0].copy()
    player_pos = positions.reindex(players).fillna(3).astype(int)
    out = pd.DataFrame({"position": player_pos}, index=player_pos.index)
    if played.empty:
        for col in _GLM_PLAYER_SUMS:
            out[col] = 0.0
        return out

    played_pos = played["player_id"].map(positions).fillna(3).astype(int)
    by_pos = played.groupby(played_pos)[[*_GLM_PLAYER_SUMS, "minutes"]].sum()
    last_gw = played.groupby("player_id")["gameweek_id"].transform("max")
    weight = _DECAY ** np.maximum(0.0, last_gw - played["gameweek_id"])
    sums = (
        played.loc[:, list(_GLM_PLAYER_SUMS)]
        .mul(weight, axis=0)
        .assign(minutes=played["minutes"] * weight, player_id=played["player_id"])
        .groupby("player_id")
        .sum()
    )
    denom = sums["minutes"].reindex(out.index).fillna(0.0) + _PSEUDO_MINUTES
    for col in _GLM_PLAYER_SUMS:
        pos_rates = (by_pos[col] / by_pos["minutes"].clip(lower=1.0) * 90.0).to_dict()
        pos_prior = player_pos.map(pos_rates).fillna(0.0)
        num = sums[col].reindex(out.index).fillna(0.0) + pos_prior / 90.0 * _PSEUDO_MINUTES
        out[col] = (num / denom.clip(lower=1e-9) * 90.0).clip(lower=0.0)
    return out


def _attach_club_ratios(
    frame: pd.DataFrame,
    own: np.ndarray,
    opp: np.ndarray,
    clubs: pd.DataFrame,
    league: float,
) -> pd.DataFrame:
    safe_league = league if np.isfinite(league) and league > 0.0 else 1.35
    return frame.assign(
        team_att=(pd.Series(own).map(clubs["att"]).fillna(safe_league).to_numpy(dtype=float) / safe_league),
        opp_def=(pd.Series(opp).map(clubs["def"]).fillna(safe_league).to_numpy(dtype=float) / safe_league),
    )


def _glm_design(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    xa = np.clip(frame["expected_assists"].to_numpy(dtype=float), _RATE_FLOOR, None)
    cre = np.clip(frame["creativity"].to_numpy(dtype=float), 0.0, None)
    xg = np.clip(frame["expected_goals"].to_numpy(dtype=float), _RATE_FLOOR, None)
    thr = np.clip(frame["threat"].to_numpy(dtype=float), 0.0, None)
    opp_def = np.clip(frame["opp_def"].to_numpy(dtype=float), _CLUB_FLOOR, None)
    team_att = np.clip(frame["team_att"].to_numpy(dtype=float), _CLUB_FLOOR, None)
    home = frame["home"].to_numpy(dtype=float)
    pos = frame["position"].to_numpy(dtype=int)
    log_base = np.log(xa)
    z = np.column_stack(
        [
            log_base,
            np.log(cre + 1.0),
            np.log(xg),
            np.log(thr + 1.0),
            np.log(opp_def),
            np.log(team_att),
            home,
            (pos == 2).astype(float),
            (pos == 4).astype(float),
        ]
    )
    return log_base, np.nan_to_num(z, nan=0.0, posinf=0.0, neginf=0.0)


class _XgAstSpillBase(GlmDefL10SupK8Model):
    """Causal per-position ridge spillover from expected goals into FPL assists."""

    spill_scale: float = 1.0

    def __init__(self) -> None:
        super().__init__()
        self._spill_scale = float(type(self).spill_scale)
        self._ast_hist = pd.DataFrame(columns=list(_SPILL_HIST_COLS))
        self._spill_gamma: dict[int, float] = {}

    def fit(self, history_df: pd.DataFrame) -> None:
        super().fit(history_df)
        if history_df.empty or not set(_SPILL_HIST_COLS).issubset(history_df.columns):
            self._ast_hist = pd.DataFrame(columns=list(_SPILL_HIST_COLS))
            return
        hist = history_df.loc[:, list(_SPILL_HIST_COLS)].apply(pd.to_numeric, errors="coerce").fillna(0.0)
        hist = hist.replace([np.inf, -np.inf], 0.0)
        self._ast_hist = hist.loc[hist["minutes"] > 0.0].reset_index(drop=True)

    def _fit_spill_gamma(self, features_df: pd.DataFrame, issue: int) -> dict[int, float]:
        if self._ast_hist.empty or features_df.empty:
            return {}
        hist = self._ast_hist.loc[self._ast_hist["gameweek_id"] < int(issue)]
        if hist.empty or int(hist["gameweek_id"].nunique()) < _MIN_TRAIN_GWS:
            return {}
        positions = _position_map(features_df)
        hist_pos = hist["player_id"].map(positions)
        gammas: dict[int, float] = {}
        for pos_id in _OUTFIELD_POS_IDS:
            sub = hist.loc[hist_pos == pos_id]
            if sub.empty:
                continue
            xg = np.clip(sub["expected_goals"].to_numpy(dtype=float), 0.0, None)
            excess_a = (sub["assists"] - sub["expected_assists"]).to_numpy(dtype=float)
            denom = float(np.sum(xg * xg)) + _SPILL_RIDGE
            gamma_raw = float(np.sum(xg * excess_a)) / denom
            gammas[pos_id] = max(0.0, min(_SPILL_MAX_GAMMA, gamma_raw)) * self._spill_scale
        return gammas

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
        pos_id = _POS_CODE_TO_ID.get(position)
        if pos_id is None or not self._spill_gamma:
            return components
        gamma = self._spill_gamma.get(pos_id, 0.0)
        if gamma <= 0.0:
            return components
        g_state = max(0.0, float(components["xp_goals"]) / _GOAL_PTS_WEIGHTS[pos_id])
        delta_assists = gamma * g_state
        if delta_assists <= 0.0:
            return components
        old_pts = float(components["xp_assists"])
        new_assists = max(0.0, old_pts / 3.0 + delta_assists)
        new_pts = event_points("assists", position, new_assists, rules_version=native_scoring_row(row))
        components["projected_points"] += new_pts - old_pts
        components["xp_assists"] = new_pts
        components["xbps"] += 9.0 * delta_assists
        return components

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        if features_df.empty or self._ast_hist.empty:
            return super().predict(features_df, horizon)
        issue = resolve_asof_target_gw(features_df, self._raw_history)
        self._spill_gamma = self._fit_spill_gamma(features_df, issue)
        try:
            return super().predict(features_df, horizon)
        finally:
            self._spill_gamma = {}


class XgAstSpillFull(_XgAstSpillBase):
    spill_scale: float = 1.0

    @property
    def name(self) -> str:
        return "xg_ast_spill_full"


class XgAstSpillHalf(_XgAstSpillBase):
    spill_scale: float = 0.5

    @property
    def name(self) -> str:
        return "xg_ast_spill_half"


class XgAstGlmL10(GlmDefL10SupK8Model):
    """Causal Official-assist Ridge Poisson GLM adding xG, threat, and position indicators."""

    def __init__(self) -> None:
        super().__init__()
        self._glm_hist = pd.DataFrame(columns=list(_GLM_HIST_COLS))
        self._assist_glm_rates: dict[tuple[int, int], float] = {}

    @property
    def name(self) -> str:
        return "xg_ast_glm_l10"

    def fit(self, history_df: pd.DataFrame) -> None:
        super().fit(history_df)
        if history_df.empty or not set(_GLM_HIST_COLS).issubset(history_df.columns):
            self._glm_hist = pd.DataFrame(columns=list(_GLM_HIST_COLS))
            return
        hist = history_df.loc[:, list(_GLM_HIST_COLS)].copy()
        num_cols = [c for c in _GLM_HIST_COLS if c != "was_home"]
        hist[num_cols] = hist[num_cols].apply(pd.to_numeric, errors="coerce").fillna(0.0)
        hist[num_cols] = hist[num_cols].replace([np.inf, -np.inf], 0.0)
        hist["was_home"] = hist["was_home"].fillna(False).astype(bool)
        self._glm_hist = hist.reset_index(drop=True)

    def _fit_assist_glm_rates(self, features_df: pd.DataFrame, issue: int) -> dict[tuple[int, int], float]:
        if self._glm_hist.empty or features_df.empty:
            return {}
        hist = self._glm_hist.loc[self._glm_hist["gameweek_id"] < int(issue)].copy()
        if hist.empty or int(hist["gameweek_id"].nunique()) < _MIN_TRAIN_GWS:
            return {}
        valid_fx = hist.loc[(hist["fixture_id"] > 0) & (hist["opponent_club_id"] > 0)].copy()
        if valid_fx.empty:
            return {}
        club_fx = _club_fixture_table(valid_fx)
        if club_fx.empty:
            return {}
        club_of = club_fx.set_index(["fixture_id", "opp"])["club"]
        positions = _position_map(features_df)

        train_chunks: list[pd.DataFrame] = []
        for gw in sorted(valid_fx["gameweek_id"].unique()):
            if gw < 2:
                continue
            prior = valid_fx.loc[valid_fx["gameweek_id"] < gw]
            if prior.empty:
                continue
            target = valid_fx.loc[(valid_fx["gameweek_id"] == gw) & (valid_fx["minutes"] > 0.0)]
            if target.empty:
                continue
            clubs, league = _club_asof(club_fx, int(gw))
            own = club_of.reindex(
                pd.MultiIndex.from_arrays([target["fixture_id"], target["opponent_club_id"]])
            ).to_numpy()
            p_rates = (
                _player_asof_glm(prior, positions, target["player_id"].unique())
                .reindex(target["player_id"].to_numpy())
                .reset_index(drop=True)
            )
            chunk = pd.concat(
                [
                    pd.DataFrame(
                        {
                            "minutes": target["minutes"].to_numpy(dtype=float),
                            "y": np.clip(target["assists"].to_numpy(dtype=float), 0.0, None),
                            "home": target["was_home"].astype(bool).to_numpy(dtype=float),
                        }
                    ),
                    p_rates,
                ],
                axis=1,
            )
            chunk = _attach_club_ratios(chunk, own, target["opponent_club_id"].to_numpy(), clubs, league)
            chunk = chunk.loc[chunk["position"].isin(_OUTFIELD_POS_IDS)]
            if not chunk.empty:
                train_chunks.append(chunk)
        if not train_chunks:
            return {}
        train = pd.concat(train_chunks, ignore_index=True)
        if len(train) < _MIN_TRAIN_ROWS:
            return {}

        log_base, z_train = _glm_design(train)
        mu = z_train.mean(axis=0)
        sd = z_train.std(axis=0) + 1e-9
        offset = np.log(np.clip(train["minutes"].to_numpy(dtype=float), 1.0, None) / 90.0) + log_base
        beta = _poisson_ridge((z_train - mu) / sd, train["y"].to_numpy(dtype=float), offset, _RIDGE_LAMBDA)
        if not np.all(np.isfinite(beta)):
            return {}

        fx = features_df.loc[
            (features_df["fixture_id"] >= 0) & (features_df["position_id"].isin(_OUTFIELD_POS_IDS))
        ].drop_duplicates(["player_id", "fixture_id"])
        if fx.empty:
            return {}
        clubs_now, league_now = _club_asof(club_fx, int(issue))
        p_now = (
            _player_asof_glm(valid_fx, positions, fx["player_id"].unique())
            .reindex(fx["player_id"].to_numpy())
            .reset_index(drop=True)
        )
        pred_frame = pd.concat(
            [
                pd.DataFrame(
                    {
                        "player_id": fx["player_id"].to_numpy(dtype=int),
                        "fixture_id": fx["fixture_id"].to_numpy(dtype=int),
                        "home": fx["is_home"].astype(bool).to_numpy(dtype=float),
                    }
                ),
                p_now,
            ],
            axis=1,
        )
        pred_frame = _attach_club_ratios(
            pred_frame,
            fx["club_id"].to_numpy(),
            fx["opponent_id"].to_numpy(),
            clubs_now,
            league_now,
        )
        log_base_p, z_pred = _glm_design(pred_frame)
        mult = np.clip(np.exp(beta[0] + ((z_pred - mu) / sd) @ beta[1:]), *_MULT_CLIP)
        rates = np.clip(np.exp(log_base_p) * mult, 0.0, _OUT_RATE_CEIL)
        return {
            (int(pid), int(fid)): float(rate)
            for pid, fid, rate in zip(pred_frame["player_id"], pred_frame["fixture_id"], rates, strict=True)
            if np.isfinite(rate)
        }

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
        if position not in _POS_CODE_TO_ID or fixture is None or pd.isna(fixture) or not self._assist_glm_rates:
            return components
        rate = self._assist_glm_rates.get((int(row["player_id"]), int(fixture)))
        if rate is None:
            return components
        old_pts = float(components["xp_assists"])
        new_assists = max(0.0, rate * expected_minutes / 90.0)
        new_pts = event_points("assists", position, new_assists, rules_version=native_scoring_row(row))
        components["projected_points"] += new_pts - old_pts
        components["xp_assists"] = new_pts
        components["xbps"] += 9.0 * (new_assists - old_pts / 3.0)
        return components

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        if features_df.empty or self._glm_hist.empty:
            return super().predict(features_df, horizon)
        issue = resolve_asof_target_gw(features_df, self._raw_history)
        self._assist_glm_rates = self._fit_assist_glm_rates(features_df, issue)
        try:
            return super().predict(features_df, horizon)
        finally:
            self._assist_glm_rates = {}


PROTOTYPES: dict[str, type[GlmDefL10SupK8Model]] = {
    "xg_ast_spill_full": XgAstSpillFull,
    "xg_ast_spill_half": XgAstSpillHalf,
    "xg_ast_glm_l10": XgAstGlmL10,
}

_SPILL_FEATURES: tuple[str, ...] = (
    "features.position_id",
    "history.minutes",
    "history.expected_goals",
    "history.expected_assists",
    "history.assists",
    "local.xbps",
)

_GLM_FEATURES: tuple[str, ...] = (
    "features.position_id",
    "features.club_id",
    "features.opponent_id",
    "features.is_home",
    "history.opponent_club_id",
    "history.was_home",
    "history.minutes",
    "history.expected_goals",
    "history.expected_assists",
    "history.assists",
    "history.creativity",
    "history.threat",
    "local.position",
    "local.att",
    "local.def",
    "local.opp",
    "local.club",
    "local.team_att",
    "local.opp_def",
    "local.home",
    "local.y",
    "local.xbps",
)

FEATURES: dict[str, tuple[str, ...]] = {
    "xg_ast_spill_full": _SPILL_FEATURES,
    "xg_ast_spill_half": _SPILL_FEATURES,
    "xg_ast_glm_l10": _GLM_FEATURES,
}

"""Option B Defence baseline: schedule-adjusted on-pitch xGC replacing raw GC for GKP/DEF."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import optimize

from models.base import resolve_asof_target_gw
from models.bundle_310_all3 import Bundle310All3Model

_DEF_POS = (1, 2)
_DECAY = 0.95
_PSEUDO_MINUTES = 360.0
_RATE_FLOOR = 0.05
_DEFAULT_LEAGUE_XG = 1.35
_APPEARANCE_KEY = ("player_id", "fixture_id")
_FIXTURE_FIELDS = (*_APPEARANCE_KEY, "gameweek_id", "opponent_club_id")
_HIST_COLS = (*_FIXTURE_FIELDS, "was_home", "minutes", "expected_goals", "expected_goals_conceded", "goals_conceded")
_PLAYER_CLUB = ("player_id", "club_id")


def _reconstruct_club_history(history_df: pd.DataFrame, cutoff_gw: int) -> pd.DataFrame:
    """Recover completed 2-sided player-fixture rows with own ``club_id`` strictly before ``cutoff_gw``."""
    if history_df.empty or not set(_HIST_COLS).issubset(history_df.columns):
        return pd.DataFrame(columns=[*_HIST_COLS, "club_id"])
    hist = history_df.loc[:, list(_HIST_COLS)].copy()
    hist["was_home"] = hist["was_home"].astype(bool)
    num_cols = [c for c in _HIST_COLS if c != "was_home"]
    hist[num_cols] = hist[num_cols].apply(pd.to_numeric, errors="coerce")
    hist = hist.replace([np.inf, -np.inf], np.nan)

    valid_keys = hist[list(_FIXTURE_FIELDS)].fillna(0).gt(0).all(axis=1)
    hist = hist.loc[valid_keys & hist["gameweek_id"].lt(int(cutoff_gw))].drop_duplicates().reset_index(drop=True)
    if hist.empty:
        return pd.DataFrame(columns=[*_HIST_COLS, "club_id"])

    appearances = hist.groupby(list(_APPEARANCE_KEY))["opponent_club_id"]
    conflicting_sides = appearances.transform("nunique").gt(1)
    conflicting_fixtures = hist.loc[conflicting_sides, "fixture_id"]

    fixtures = hist.groupby("fixture_id")
    sides = fixtures["opponent_club_id"]
    complete = sides.transform("nunique").eq(2) & fixtures["gameweek_id"].transform("nunique").eq(1)
    lower_club = sides.transform("min")
    own_club = sides.transform("max").where(hist["opponent_club_id"].eq(lower_club), lower_club)
    hist = hist.loc[complete & ~hist["fixture_id"].isin(conflicting_fixtures)].assign(club_id=own_club)
    hist = hist.drop_duplicates(subset=list(_APPEARANCE_KEY), keep="last").reset_index(drop=True)
    return hist


class _ClubRatings:
    __slots__ = ("att", "def_", "home_beta", "intercept", "league_mean_xg")

    def __init__(
        self,
        intercept: float,
        home_beta: float,
        att: dict[int, float],
        def_: dict[int, float],
        league_mean_xg: float,
    ) -> None:
        self.intercept = intercept
        self.home_beta = home_beta
        self.att = att
        self.def_ = def_
        self.league_mean_xg = league_mean_xg


def _fit_club_ratings(hist: pd.DataFrame, *, l2_reg: float = 15.0) -> _ClubRatings:
    """Fit Ridge Poisson GLM ``log(mu) = b0 + att[club] + def[opp] + b_home * is_home`` on club xG."""
    if hist.empty:
        return _ClubRatings(math.log(_DEFAULT_LEAGUE_XG), 0.0, {}, {}, _DEFAULT_LEAGUE_XG)

    work = hist.copy()
    work["expected_goals"] = work["expected_goals"].fillna(0.0).clip(lower=0.0)
    club_fx = work.groupby(
        ["fixture_id", "gameweek_id", "club_id", "opponent_club_id", "was_home"], as_index=False
    )["expected_goals"].sum()
    n_fixtures = int(club_fx["fixture_id"].nunique())
    y = club_fx["expected_goals"].to_numpy(dtype=float)
    mean_xg = float(np.mean(y)) if len(y) else _DEFAULT_LEAGUE_XG
    mean_xg = mean_xg if (math.isfinite(mean_xg) and mean_xg > 1e-6) else _DEFAULT_LEAGUE_XG
    if n_fixtures < 2 or len(club_fx) < 4 or float(np.sum(y)) <= 0.0:
        return _ClubRatings(math.log(mean_xg), 0.0, {}, {}, mean_xg)

    clubs = sorted(set(club_fx["club_id"].astype(int)).union(set(club_fx["opponent_club_id"].astype(int))))
    c_map = {cid: idx for idx, cid in enumerate(clubs)}
    c_idx = club_fx["club_id"].astype(int).map(c_map).to_numpy(dtype=int)
    o_idx = club_fx["opponent_club_id"].astype(int).map(c_map).to_numpy(dtype=int)
    is_home = club_fx["was_home"].astype(bool).to_numpy(dtype=float)
    n_clubs = len(clubs)

    def _obj(theta: np.ndarray) -> tuple[float, np.ndarray]:
        b0, b_home = float(theta[0]), float(theta[1])
        att_v, def_v = theta[2 : 2 + n_clubs], theta[2 + n_clubs :]
        eta = np.clip(b0 + b_home * is_home + att_v[c_idx] + def_v[o_idx], -10.0, 4.0)
        mu = np.exp(eta)
        diff = mu - y
        loss = float(np.sum(mu - y * eta) + 0.5 * l2_reg * (np.sum(att_v * att_v) + np.sum(def_v * def_v)))
        g_att = np.bincount(c_idx, weights=diff, minlength=n_clubs).astype(float) + l2_reg * att_v
        g_def = np.bincount(o_idx, weights=diff, minlength=n_clubs).astype(float) + l2_reg * def_v
        return loss, np.concatenate(([float(np.sum(diff)), float(np.sum(diff * is_home))], g_att, g_def))

    theta0 = np.zeros(2 + 2 * n_clubs, dtype=float)
    theta0[0] = math.log(mean_xg)
    theta_hat = optimize.minimize(_obj, theta0, method="L-BFGS-B", jac=True).x
    att_raw, def_raw = theta_hat[2 : 2 + n_clubs], theta_hat[2 + n_clubs :]
    att_mean, def_mean = float(np.mean(att_raw)), float(np.mean(def_raw))
    return _ClubRatings(
        intercept=float(theta_hat[0]) + att_mean + def_mean,
        home_beta=float(theta_hat[1]),
        att={cid: float(att_raw[i] - att_mean) for i, cid in enumerate(clubs)},
        def_={cid: float(def_raw[i] - def_mean) for i, cid in enumerate(clubs)},
        league_mean_xg=mean_xg,
    )


class _ScheduleAdjustedXgcDefenceModel(Bundle310All3Model):
    """Replace GKP/DEF raw GC rate with causal schedule-adjusted on-pitch xGC minus GC shrinkage."""

    variant_name: str = ""
    s_def: float = 0.40
    l2_club: float = 15.0

    def __init__(self) -> None:
        super().__init__()
        self.s_def = float(type(self).s_def)
        self.l2_club = float(type(self).l2_club)
        self._fit_source = pd.DataFrame()

    @property
    def name(self) -> str:
        return self.variant_name

    def fit(self, history_df: pd.DataFrame) -> None:
        super().fit(history_df)
        self._fit_source = history_df

    def _compute_concession_delta(self, issue: int) -> pd.Series:
        hist = _reconstruct_club_history(self._fit_source, issue)
        if hist.empty:
            return pd.Series(dtype=float)

        ratings = _fit_club_ratings(hist, l2_reg=self.l2_club) if self.s_def > 0.0 else None
        played = hist.dropna(subset=["minutes", "expected_goals_conceded", "goals_conceded"]).copy()
        played = played.loc[played["minutes"].gt(0.0)]
        if played.empty:
            return pd.Series(dtype=float)

        if ratings is not None:
            b0 = ratings.intercept
            b_home = ratings.home_beta
            att_map = ratings.att
            league_xg = ratings.league_mean_xg
            opp_att = played["opponent_club_id"].astype(int).map(att_map).fillna(0.0).to_numpy(dtype=float)
            opp_home = np.where(~played["was_home"].to_numpy(dtype=bool), b_home, 0.0)
            opp_xg = np.exp(np.clip(b0 + opp_att + opp_home, -10.0, 4.0))
            opp_delta = opp_xg - league_xg
            adj_xgc = np.clip(
                played["expected_goals_conceded"].to_numpy(dtype=float)
                - self.s_def * opp_delta * (played["minutes"].to_numpy(dtype=float) / 90.0),
                0.0,
                None,
            )
        else:
            adj_xgc = played["expected_goals_conceded"].to_numpy(dtype=float)

        latest_gw = played.groupby(list(_PLAYER_CLUB))["gameweek_id"].transform("max")
        weights = _DECAY ** np.maximum(0.0, latest_gw.to_numpy(dtype=float) - played["gameweek_id"].to_numpy(dtype=float))
        residual = adj_xgc - played["goals_conceded"].to_numpy(dtype=float)
        grouped = pd.DataFrame(
            {
                "player_id": played["player_id"].astype(int),
                "club_id": played["club_id"].astype(int),
                "w_res": residual * weights,
                "w_mins": played["minutes"].to_numpy(dtype=float) * weights,
            }
        ).groupby(list(_PLAYER_CLUB))[["w_res", "w_mins"]].sum()
        return 90.0 * grouped["w_res"] / (_PSEUDO_MINUTES + grouped["w_mins"])

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        if features_df.empty:
            return super().predict(features_df, horizon)

        issue = resolve_asof_target_gw(features_df, self._raw_history)
        concession_delta = self._compute_concession_delta(issue)
        if concession_delta.empty:
            return super().predict(features_df, horizon)

        keys = pd.MultiIndex.from_frame(features_df[list(_PLAYER_CLUB)])
        delta = concession_delta.reindex(keys).fillna(0.0).to_numpy(dtype=float)
        eligible = features_df["position_id"].isin(_DEF_POS)
        features = features_df.copy()
        incoming = pd.to_numeric(features["per90_goals_conceded"], errors="coerce").astype(float)
        adjusted = (incoming + delta).clip(lower=_RATE_FLOOR)
        features["per90_goals_conceded"] = incoming.where(~eligible, adjusted)
        return super().predict(features, horizon)


_GRID = (
    ("def_sxgc_s00", 0.0),
    ("def_sxgc_s20", 0.20),
    ("def_sxgc_s40", 0.40),
)

PROTOTYPES = {
    name: type(name, (_ScheduleAdjustedXgcDefenceModel,), {"variant_name": name, "s_def": s_def})
    for name, s_def in _GRID
}

_MANIFEST = (
    *(f"history.{col}" for col in _HIST_COLS),
    "features.player_id",
    "features.club_id",
    "features.position_id",
    "features.per90_goals_conceded",
    "local.w_res",
    "local.w_mins",
)

FEATURES = {name: _MANIFEST for name in PROTOTYPES}
COMPONENTS = {name: "xp_clean_sheet" for name in PROTOTYPES}

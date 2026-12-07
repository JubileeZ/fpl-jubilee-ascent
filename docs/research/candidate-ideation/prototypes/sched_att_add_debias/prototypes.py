"""Option B Attack baseline: Matchup-Share-consistent additive history de-biasing (non-Row-51)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import optimize

from features.matchup_share import (
    POSITION_DEFAULT_XA_SHARE,
    POSITION_DEFAULT_XG_SHARE,
    _club_fixture_xa,
    _club_fixture_xg,
    _player_contrib,
    _share_maps,
)
from models.base import resolve_asof_target_gw
from models.bundle_310_all3 import Bundle310All3Model

_ATT_POS = (3, 4)
_DECAY = 0.95
_PSEUDO_MINUTES = 360.0
_DEFAULT_LEAGUE_XG = 1.35
_APPEARANCE_KEY = ("player_id", "fixture_id")
_FIXTURE_FIELDS = (*_APPEARANCE_KEY, "gameweek_id", "opponent_club_id")
_HIST_COLS = (*_FIXTURE_FIELDS, "was_home", "minutes", "expected_goals", "expected_assists", "expected_goals_conceded")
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
    return hist.drop_duplicates(subset=list(_APPEARANCE_KEY), keep="last").reset_index(drop=True)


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


def _fit_club_ratings(club_xg: pd.DataFrame, hist_with_club: pd.DataFrame, *, l2_reg: float) -> _ClubRatings:
    """Fit Ridge Poisson GLM ``log(mu) = b0 + att[club] + def[opp] + b_home * is_home`` on club xG."""
    if club_xg.empty:
        return _ClubRatings(math.log(_DEFAULT_LEAGUE_XG), 0.0, {}, {}, _DEFAULT_LEAGUE_XG)

    opp_map = (
        hist_with_club[["fixture_id", "club_id", "opponent_club_id"]]
        .drop_duplicates(subset=["fixture_id", "club_id"])
    )
    club_fx = club_xg.merge(opp_map, on=["fixture_id", "club_id"], how="inner")
    club_fx["expected_goals"] = club_fx["expected_goals"].fillna(0.0).clip(lower=0.0)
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


class _AdditiveAttackScheduleDebiasModel(Bundle310All3Model):
    """Subtract Matchup-Share-consistent additive opponent deltas from MID/FWD xG/xA history."""

    variant_name: str = ""
    s_att: float = 0.40
    l2_club: float = 15.0

    def __init__(self) -> None:
        super().__init__()
        self.s_att = float(type(self).s_att)
        self.l2_club = float(type(self).l2_club)
        self._fit_source = pd.DataFrame()
        self._assist_delta_by_key: dict[tuple[int, int], float] = {}

    @property
    def name(self) -> str:
        return self.variant_name

    def fit(self, history_df: pd.DataFrame) -> None:
        super().fit(history_df)
        self._fit_source = history_df

    def _compute_attack_deltas(self, features_df: pd.DataFrame, issue: int) -> tuple[pd.Series, pd.Series]:
        hist = _reconstruct_club_history(self._fit_source, issue)
        if hist.empty:
            return pd.Series(dtype=float), pd.Series(dtype=float)
        club_xg = _club_fixture_xg(hist)
        if club_xg.empty or float(club_xg["expected_goals"].sum()) <= 0.0:
            return pd.Series(dtype=float), pd.Series(dtype=float)

        ratings = _fit_club_ratings(club_xg, hist, l2_reg=self.l2_club)
        if not ratings.def_:
            return pd.Series(dtype=float), pd.Series(dtype=float)

        club_xa = _club_fixture_xa(hist)
        player_contrib = _player_contrib(hist)
        pos_map = {
            int(pid): int(pos)
            for pid, pos in zip(features_df["player_id"], features_df["position_id"], strict=False)
            if pd.notna(pid) and pd.notna(pos)
        }
        share_xg_map, share_xa_map = _share_maps(player_contrib, club_xg, club_xa, player_positions=pos_map)

        played = hist.dropna(subset=["minutes", "expected_goals", "expected_assists"]).copy()
        played = played.loc[played["minutes"].gt(0.0)]
        if played.empty:
            return pd.Series(dtype=float), pd.Series(dtype=float)

        b0 = ratings.intercept
        b_home = ratings.home_beta
        def_map = ratings.def_
        league_xg = ratings.league_mean_xg

        opp_def = played["opponent_club_id"].astype(int).map(def_map).fillna(0.0).to_numpy(dtype=float)
        att_home = np.where(played["was_home"].to_numpy(dtype=bool), b_home, 0.0)
        opp_xgc = np.exp(np.clip(b0 + opp_def + att_home, -10.0, 4.0))
        opp_delta = opp_xgc - league_xg

        pids = played["player_id"].astype(int).tolist()
        cids = played["club_id"].astype(int).tolist()
        sh_xg = np.array(
            [share_xg_map.get((p, c), POSITION_DEFAULT_XG_SHARE.get(pos_map.get(p, 3), 0.14)) for p, c in zip(pids, cids, strict=True)],
            dtype=float,
        )
        sh_xa = np.array(
            [share_xa_map.get((p, c), POSITION_DEFAULT_XA_SHARE.get(pos_map.get(p, 3), 0.14)) for p, c in zip(pids, cids, strict=True)],
            dtype=float,
        )

        exp_frac = played["minutes"].to_numpy(dtype=float) / 90.0
        xg_raw = played["expected_goals"].to_numpy(dtype=float)
        xa_raw = played["expected_assists"].to_numpy(dtype=float)
        xg_deb = np.clip(xg_raw - self.s_att * sh_xg * opp_delta * exp_frac, 0.0, None)
        xa_deb = np.clip(xa_raw - self.s_att * sh_xa * opp_delta * exp_frac, 0.0, None)

        latest_gw = played.groupby(list(_PLAYER_CLUB))["gameweek_id"].transform("max")
        weights = _DECAY ** np.maximum(0.0, latest_gw.to_numpy(dtype=float) - played["gameweek_id"].to_numpy(dtype=float))
        grouped = pd.DataFrame(
            {
                "player_id": pids,
                "club_id": cids,
                "w_dxg": (xg_deb - xg_raw) * weights,
                "w_dxa": (xa_deb - xa_raw) * weights,
                "w_mins": played["minutes"].to_numpy(dtype=float) * weights,
            }
        ).groupby(list(_PLAYER_CLUB))[["w_dxg", "w_dxa", "w_mins"]].sum()
        denom = _PSEUDO_MINUTES + grouped["w_mins"]
        return 90.0 * grouped["w_dxg"] / denom, 90.0 * grouped["w_dxa"] / denom

    def _fit_assist_rates(self, features_df: pd.DataFrame) -> dict[tuple[int, int], float]:
        rates = super()._fit_assist_rates(features_df)
        if not rates or not self._assist_delta_by_key:
            return rates
        cid_map = (
            features_df[["player_id", "club_id", "position_id"]]
            .drop_duplicates("player_id")
            .set_index("player_id")
        )
        pos_lookup = cid_map["position_id"].to_dict()
        club_lookup = cid_map["club_id"].to_dict()
        adjusted: dict[tuple[int, int], float] = {}
        for (pid, fid), rate in rates.items():
            if int(pos_lookup.get(pid, 3)) in _ATT_POS:
                cid = int(club_lookup.get(pid, 0) or 0)
                delta = self._assist_delta_by_key.get((pid, cid), 0.0)
                adjusted[(pid, fid)] = max(0.0, float(rate) + delta)
            else:
                adjusted[(pid, fid)] = rate
        return adjusted

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        if features_df.empty:
            return super().predict(features_df, horizon)

        issue = resolve_asof_target_gw(features_df, self._raw_history)
        d_xg, d_xa = self._compute_attack_deltas(features_df, issue)
        if d_xg.empty:
            return super().predict(features_df, horizon)

        keys = pd.MultiIndex.from_frame(features_df[list(_PLAYER_CLUB)])
        delta_xg = d_xg.reindex(keys).fillna(0.0).to_numpy(dtype=float)
        delta_xa = d_xa.reindex(keys).fillna(0.0).to_numpy(dtype=float)
        eligible = features_df["position_id"].isin(_ATT_POS)

        features = features_df.copy()
        in_xg = pd.to_numeric(features["per90_xg"], errors="coerce").fillna(0.0).astype(float)
        in_xa = pd.to_numeric(features["per90_xa"], errors="coerce").fillna(0.0).astype(float)
        features["per90_xg"] = in_xg.where(~eligible, (in_xg + delta_xg).clip(lower=0.0))
        features["per90_xa"] = in_xa.where(~eligible, (in_xa + delta_xa).clip(lower=0.0))

        self._assist_delta_by_key = {(int(k[0]), int(k[1])): float(v) for k, v in d_xa.items()}
        try:
            return super().predict(features, horizon)
        finally:
            self._assist_delta_by_key = {}


_GRID = (
    ("att_deb_s20", 0.20),
    ("att_deb_s40", 0.40),
)

PROTOTYPES = {
    name: type(name, (_AdditiveAttackScheduleDebiasModel,), {"variant_name": name, "s_att": s_att})
    for name, s_att in _GRID
}

_MANIFEST = (
    *(f"history.{col}" for col in _HIST_COLS),
    "features.player_id",
    "features.club_id",
    "features.position_id",
    "features.per90_xg",
    "features.per90_xa",
    "local.w_dxg",
    "local.w_dxa",
    "local.w_mins",
)

FEATURES = {name: _MANIFEST for name in PROTOTYPES}
COMPONENTS = {name: "xp_goals" for name in PROTOTYPES}

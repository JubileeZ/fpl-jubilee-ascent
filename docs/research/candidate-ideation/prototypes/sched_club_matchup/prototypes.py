"""Option B Club Rating layer: swap raw Matchup Share opponent deltas for Ridge Poisson Club Ratings."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import optimize

from features.matchup_share import (
    EPS as _MS_EPS,
    MATCHUP_SHARE_K,
    MATCHUP_SHRINK_ATT,
    MATCHUP_SHRINK_DEF,
    POSITION_DEFAULT_XG_SHARE,
    POSITION_PRIOR_WEIGHT,
    _blended_rate,
    _club_fixture_xa,
    _club_fixture_xg,
    _player_contrib,
    _share_maps,
)
from models.base import resolve_asof_target_gw
from models.bundle_310_all3 import Bundle310All3Model

_DEFAULT_LEAGUE_XG = 1.35
_APPEARANCE_KEY = ("player_id", "fixture_id")
_FIXTURE_FIELDS = (*_APPEARANCE_KEY, "gameweek_id", "opponent_club_id")
_HIST_COLS = (*_FIXTURE_FIELDS, "was_home", "minutes", "expected_goals", "expected_assists", "expected_goals_conceded")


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


class _ScheduleAdjustedClubMatchupModel(Bundle310All3Model):
    """Swap raw Matchup Share opponent deltas (xG & GC) for causal Ridge Poisson Club Ratings."""

    variant_name: str = ""
    l2_club: float = 15.0

    def __init__(self) -> None:
        super().__init__()
        self.l2_club = float(type(self).l2_club)
        self._fit_source = pd.DataFrame()

    @property
    def name(self) -> str:
        return self.variant_name

    def fit(self, history_df: pd.DataFrame) -> None:
        super().fit(history_df)
        self._fit_source = history_df

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        if features_df.empty:
            return super().predict(features_df, horizon)

        issue = resolve_asof_target_gw(features_df, self._raw_history)
        hist = _reconstruct_club_history(self._fit_source, issue)
        if hist.empty:
            return super().predict(features_df, horizon)

        club_xg = _club_fixture_xg(hist)
        if club_xg.empty or float(club_xg["expected_goals"].sum()) <= 0.0:
            return super().predict(features_df, horizon)

        club_xa = _club_fixture_xa(hist)
        player_contrib = _player_contrib(hist)
        league_xg = float(club_xg["expected_goals"].mean())
        league_xgc = float(club_xg["expected_goals_conceded"].mean())
        if league_xg <= 0.0 or league_xgc <= 0.0:
            return super().predict(features_df, horizon)

        ratings = _fit_club_ratings(club_xg, hist, l2_reg=self.l2_club)
        if not ratings.att:
            return super().predict(features_df, horizon)

        by_club = {int(cid): grp for cid, grp in club_xg.groupby("club_id")}
        club_xg_tot = club_xg.groupby("club_id")["expected_goals"].sum().to_dict()
        player_positions = {
            int(pid): int(pos)
            for pid, pos in zip(features_df["player_id"], features_df["position_id"], strict=False)
            if pd.notna(pid) and pd.notna(pos)
        }
        share_xg_map, _ = _share_maps(player_contrib, club_xg, club_xa, player_positions=player_positions)

        rate_cache: dict[tuple[int, bool], tuple[float, float]] = {}

        def _raw_rates(cid: int, home_flag: bool) -> tuple[float, float]:
            ck = (cid, home_flag)
            if ck not in rate_cache:
                sub = by_club.get(cid, pd.DataFrame())
                xg_r = _blended_rate(sub, value_col="expected_goals", is_home=home_flag, k=MATCHUP_SHARE_K, league_avg=league_xg)
                xgc_r = _blended_rate(sub, value_col="expected_goals_conceded", is_home=home_flag, k=MATCHUP_SHARE_K, league_avg=league_xgc)
                rate_cache[ck] = (max(xg_r, _MS_EPS), max(xgc_r, _MS_EPS))
            return rate_cache[ck]

        b0 = ratings.intercept
        b_home = ratings.home_beta
        att_map = ratings.att
        def_map = ratings.def_
        adj_lg = ratings.league_mean_xg

        features = features_df.copy()
        xg_vals = pd.to_numeric(features["per90_xg"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
        gc_vals = pd.to_numeric(features["per90_goals_conceded"], errors="coerce").fillna(1.2).to_numpy(dtype=float)
        new_xg = xg_vals.copy()
        new_gc = gc_vals.copy()

        for idx, row in enumerate(features.itertuples(index=False)):
            fid = int(getattr(row, "fixture_id", -1) or -1)
            opp_id = int(getattr(row, "opponent_id", 0) or 0)
            cid = int(getattr(row, "club_id", 0) or 0)
            if fid < 0 or opp_id <= 0 or cid <= 0:
                continue
            is_home = bool(getattr(row, "is_home", False))
            raw_opp_xg, raw_opp_xgc = _raw_rates(opp_id, not is_home)

            adj_opp_xgc = math.exp(max(-10.0, min(4.0, b0 + def_map.get(opp_id, 0.0) + (b_home if is_home else 0.0))))
            adj_opp_xg = math.exp(max(-10.0, min(4.0, b0 + att_map.get(opp_id, 0.0) + (b_home if not is_home else 0.0))))

            pos_id = int(getattr(row, "position_id", 3) or 3)
            prior_xg = POSITION_DEFAULT_XG_SHARE.get(pos_id, 0.14)
            cx = float(club_xg_tot.get(cid, 0.0))
            denom_x = cx + POSITION_PRIOR_WEIGHT
            default_share = (POSITION_PRIOR_WEIGHT * prior_xg) / denom_x if denom_x > _MS_EPS else prior_xg
            share_xg = share_xg_map.get((int(row.player_id), cid), default_share)

            delta_xg = MATCHUP_SHRINK_ATT * share_xg * ((adj_opp_xgc - adj_lg) - (raw_opp_xgc - league_xgc))
            delta_gc = MATCHUP_SHRINK_DEF * ((adj_opp_xg - adj_lg) - (raw_opp_xg - league_xg))
            new_xg[idx] = max(0.0, xg_vals[idx] + delta_xg)
            new_gc[idx] = max(0.05, gc_vals[idx] + delta_gc)

        features["per90_xg"] = new_xg
        features["per90_goals_conceded"] = new_gc
        return super().predict(features, horizon)


_GRID = (
    ("club_ms_l10", 10.0),
    ("club_ms_l15", 15.0),
)

PROTOTYPES = {
    name: type(name, (_ScheduleAdjustedClubMatchupModel,), {"variant_name": name, "l2_club": l2})
    for name, l2 in _GRID
}

_MANIFEST = (
    *(f"history.{col}" for col in _HIST_COLS),
    "features.player_id",
    "features.club_id",
    "features.opponent_id",
    "features.is_home",
    "features.position_id",
    "features.per90_xg",
    "features.per90_goals_conceded",
)

FEATURES = {name: _MANIFEST for name in PROTOTYPES}
COMPONENTS = {name: "xp_goals" for name in PROTOTYPES}

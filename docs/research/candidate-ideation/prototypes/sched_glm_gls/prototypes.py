"""Schedule-adjusted Goals Poisson GLM preserving EXT-20, EXT-38, and penalty isolation."""

from __future__ import annotations

import math
from typing import cast

import numpy as np
import pandas as pd
from scipy import optimize

from features.matchup_share import (
    EPS as _MS_EPS,
    MATCHUP_SHARE_K,
    MATCHUP_SHRINK_ATT,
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
from models.multi_feature_assist_challenger import _poisson_ridge
from models.participation_state_hybrid import _validate_oracle_state_columns

_DECAY = 0.95
_BASE_K = 360.0
_DEF_K = 2400.0
_MIN_TRAIN_GWS = 3
_MIN_TRAIN_ROWS = 200
_RATE_FLOOR = 0.01
_MULT_CLIP = (0.50, 2.00)
_DEFAULT_LEAGUE_XG = 1.35
_OUTFIELD = (2, 3, 4)
_APPEARANCE_KEY = ("player_id", "fixture_id")
_FIXTURE_FIELDS = (*_APPEARANCE_KEY, "gameweek_id", "opponent_club_id")
_HIST_COLS = (*_FIXTURE_FIELDS, "was_home", "minutes", "expected_goals", "expected_assists", "expected_goals_conceded", "threat")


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


def _fit_club_ratings(hist: pd.DataFrame, *, l2_reg: float) -> _ClubRatings:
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


def _player_goals_asof(prior: pd.DataFrame, positions: pd.Series, players: np.ndarray) -> pd.DataFrame:
    """Recency-weighted per-90 xG (DEF K=2400, else K=360) and threat/90 shrunk to position mean."""
    played = prior.loc[prior["minutes"].gt(0.0)].copy()
    player_pos = positions.reindex(players).fillna(3)
    idx = pd.Index(players, name="player_id")
    if played.empty:
        return pd.DataFrame({"base_xg": _RATE_FLOOR, "threat_90": 0.0}, index=idx)

    played["pos"] = played["player_id"].map(positions).fillna(3)
    played["expected_goals"] = played["expected_goals"].fillna(0.0).clip(lower=0.0)
    played["threat"] = played["threat"].fillna(0.0).clip(lower=0.0)
    by_pos = played.groupby("pos")[["expected_goals", "threat", "minutes"]].sum()
    pos_xg_map = (by_pos["expected_goals"] / by_pos["minutes"].clip(lower=1.0) * 90.0).to_dict()
    pos_th_map = (by_pos["threat"] / by_pos["minutes"].clip(lower=1.0) * 90.0).to_dict()

    last = played.groupby("player_id")["gameweek_id"].transform("max")
    weight = _DECAY ** np.maximum(0.0, last - played["gameweek_id"])
    sums = pd.DataFrame(
        {
            "player_id": played["player_id"].astype(int),
            "w_xg": played["expected_goals"] * weight,
            "w_th": played["threat"] * weight,
            "w_mins": played["minutes"] * weight,
        }
    ).groupby("player_id")[["w_xg", "w_th", "w_mins"]].sum()

    k_xg = np.where(player_pos.to_numpy(dtype=int) == 2, _DEF_K, _BASE_K)
    pos_xg = player_pos.map(pos_xg_map).fillna(0.0).to_numpy(dtype=float)
    pos_th = player_pos.map(pos_th_map).fillna(0.0).to_numpy(dtype=float)
    w_xg = sums["w_xg"].reindex(idx).fillna(0.0).to_numpy(dtype=float)
    w_th = sums["w_th"].reindex(idx).fillna(0.0).to_numpy(dtype=float)
    w_mins = sums["w_mins"].reindex(idx).fillna(0.0).to_numpy(dtype=float)
    base_xg = np.clip((w_xg + k_xg * pos_xg / 90.0) / (w_mins + k_xg) * 90.0, _RATE_FLOOR, None)
    threat_90 = np.clip((w_th + _BASE_K * pos_th / 90.0) / (w_mins + _BASE_K) * 90.0, 0.0, None)
    return pd.DataFrame({"base_xg": base_xg, "threat_90": threat_90}, index=idx)


class _ScheduleGoalsGlmModel(Bundle310All3Model):
    """Bundle310All3 with bounded outfield Goals Poisson GLM using Schedule-Adjusted Club Ratings."""

    variant_name: str = ""
    ridge_lam: float = 10.0
    l2_club: float = 15.0

    def __init__(self) -> None:
        super().__init__()
        self.ridge_lam = float(type(self).ridge_lam)
        self.l2_club = float(type(self).l2_club)
        self._fit_source = pd.DataFrame()
        self._gls_glm_mults: dict[tuple[int, int], float] = {}

    @property
    def name(self) -> str:
        return self.variant_name

    def fit(self, history_df: pd.DataFrame) -> None:
        super().fit(history_df)
        self._fit_source = history_df

    def _fit_goals_glm_mults(self, features_df: pd.DataFrame, issue: int) -> tuple[dict[tuple[int, int], float], pd.DataFrame]:
        hist = _reconstruct_club_history(self._fit_source, issue)
        if hist.empty or hist["gameweek_id"].nunique() < _MIN_TRAIN_GWS:
            return {}, pd.DataFrame()

        roster = features_df[["player_id", "position_id"]].drop_duplicates("player_id")
        positions = roster.set_index("player_id")["position_id"]
        hist["pos"] = hist["player_id"].map(positions)
        att_hist = hist.loc[hist["pos"].isin(_OUTFIELD) & hist["minutes"].gt(0.0)].dropna(subset=["expected_goals"])
        if len(att_hist) < _MIN_TRAIN_ROWS:
            return {}, pd.DataFrame()

        train_chunks: list[pd.DataFrame] = []
        for gw in sorted(att_hist["gameweek_id"].unique()):
            if gw < 2:
                continue
            prior_all = hist.loc[hist["gameweek_id"].lt(gw)]
            if prior_all.empty:
                continue
            target = att_hist.loc[att_hist["gameweek_id"].eq(gw)].copy()
            if target.empty:
                continue
            ratings = _fit_club_ratings(prior_all, l2_reg=self.l2_club)
            stats_df = _player_goals_asof(prior_all, positions, target["player_id"].unique())
            mapped = stats_df.reindex(target["player_id"].to_numpy()).reset_index(drop=True)
            opp_def = target["opponent_club_id"].astype(int).map(ratings.def_).fillna(0.0)
            own_att = target["club_id"].astype(int).map(ratings.att).fillna(0.0)
            train_chunks.append(
                pd.DataFrame(
                    {
                        "minutes": target["minutes"].to_numpy(dtype=float),
                        "y": target["expected_goals"].clip(lower=0.0).to_numpy(dtype=float),
                        "base_xg": mapped["base_xg"].to_numpy(dtype=float),
                        "threat_90": mapped["threat_90"].to_numpy(dtype=float),
                        "opp_def": opp_def.to_numpy(dtype=float),
                        "own_att": own_att.to_numpy(dtype=float),
                        "home": target["was_home"].astype(float).to_numpy(dtype=float),
                    }
                )
            )
        if not train_chunks:
            return {}, pd.DataFrame()
        train = pd.concat(train_chunks, ignore_index=True)
        if len(train) < _MIN_TRAIN_ROWS:
            return {}, pd.DataFrame()

        log_base = np.log(train["base_xg"].to_numpy(dtype=float))
        z_train = np.column_stack(
            [
                log_base,
                np.log(train["threat_90"].to_numpy(dtype=float) + 1.0),
                train["opp_def"].to_numpy(dtype=float),
                train["own_att"].to_numpy(dtype=float),
                train["home"].to_numpy(dtype=float),
            ]
        )
        mu = z_train.mean(axis=0)
        sd = z_train.std(axis=0) + 1e-9
        offset = np.log(train["minutes"].to_numpy(dtype=float) / 90.0) + log_base
        beta = _poisson_ridge((z_train - mu) / sd, train["y"].to_numpy(dtype=float), offset, self.ridge_lam)

        fx = features_df.loc[
            features_df["fixture_id"].ge(0) & features_df["position_id"].isin(_OUTFIELD)
        ].drop_duplicates(["player_id", "fixture_id"])
        if fx.empty:
            return {}, pd.DataFrame()

        ratings_now = _fit_club_ratings(hist, l2_reg=self.l2_club)
        stats_now = _player_goals_asof(hist, positions, fx["player_id"].unique())
        mapped_fx = stats_now.reindex(fx["player_id"].to_numpy()).reset_index(drop=True)
        opp_def_fx = fx["opponent_id"].astype(int).map(ratings_now.def_).fillna(0.0).to_numpy(dtype=float)
        own_att_fx = fx["club_id"].astype(int).map(ratings_now.att).fillna(0.0).to_numpy(dtype=float)
        home_fx = fx["is_home"].astype(bool).to_numpy(dtype=float)

        z_pred = np.column_stack(
            [
                np.log(mapped_fx["base_xg"].to_numpy(dtype=float)),
                np.log(mapped_fx["threat_90"].to_numpy(dtype=float) + 1.0),
                opp_def_fx,
                own_att_fx,
                home_fx,
            ]
        )
        mults = np.clip(np.exp(beta[0] + ((z_pred - mu) / sd) @ beta[1:]), *_MULT_CLIP)
        mult_map = {
            (int(pid), int(fid)): float(m)
            for pid, fid, m in zip(fx["player_id"], fx["fixture_id"], mults, strict=True)
        }
        return mult_map, hist

    @staticmethod
    def _strip_raw_matchup_xg(features_df: pd.DataFrame, hist: pd.DataFrame) -> pd.DataFrame:
        """Remove Matchup Share additive xG bump so Goals GLM does not double-count raw opponent xGC."""
        club_xg = _club_fixture_xg(hist)
        if club_xg.empty or float(club_xg["expected_goals"].sum()) <= 0.0:
            return features_df
        club_xa = _club_fixture_xa(hist)
        player_contrib = _player_contrib(hist)
        league_xg = float(club_xg["expected_goals"].mean())
        league_xgc = float(club_xg["expected_goals_conceded"].mean())
        if league_xg <= 0.0 or league_xgc <= 0.0:
            return features_df

        by_club = {int(cid): grp for cid, grp in club_xg.groupby("club_id")}
        club_xg_tot = club_xg.groupby("club_id")["expected_goals"].sum().to_dict()
        pos_map = {
            int(pid): int(pos)
            for pid, pos in zip(features_df["player_id"], features_df["position_id"], strict=False)
            if pd.notna(pid) and pd.notna(pos)
        }
        share_xg_map, _ = _share_maps(player_contrib, club_xg, club_xa, player_positions=pos_map)
        cache: dict[tuple[int, bool], float] = {}

        def _opp_xgc(opp_id: int, opp_home: bool) -> float:
            ck = (opp_id, opp_home)
            if ck not in cache:
                sub = by_club.get(opp_id, pd.DataFrame())
                cache[ck] = max(
                    _blended_rate(sub, value_col="expected_goals_conceded", is_home=opp_home, k=MATCHUP_SHARE_K, league_avg=league_xgc),
                    _MS_EPS,
                )
            return cache[ck]

        out = features_df.copy()
        xg_vals = pd.to_numeric(out["per90_xg"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
        new_xg = xg_vals.copy()
        for idx, row in enumerate(out.itertuples(index=False)):
            fid = int(getattr(row, "fixture_id", -1) or -1)
            opp_id = int(getattr(row, "opponent_id", 0) or 0)
            cid = int(getattr(row, "club_id", 0) or 0)
            pos_id = int(getattr(row, "position_id", 3) or 3)
            if fid < 0 or opp_id <= 0 or cid <= 0 or pos_id not in _OUTFIELD:
                continue
            is_home = bool(getattr(row, "is_home", False))
            opp_xgc = _opp_xgc(opp_id, not is_home)
            prior_xg = POSITION_DEFAULT_XG_SHARE.get(pos_id, 0.14)
            cx = float(club_xg_tot.get(cid, 0.0))
            denom_x = cx + POSITION_PRIOR_WEIGHT
            default_share = (POSITION_PRIOR_WEIGHT * prior_xg) / denom_x if denom_x > _MS_EPS else prior_xg
            share_xg = share_xg_map.get((int(row.player_id), cid), default_share)
            addon_g = MATCHUP_SHRINK_ATT * share_xg * (opp_xgc - league_xgc)
            new_xg[idx] = max(0.0, xg_vals[idx] - addon_g)
        out["per90_xg"] = new_xg
        return out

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
        if position == "GK" or fixture is None or pd.isna(fixture) or not self._gls_glm_mults:
            return components
        mult = self._gls_glm_mults.get((int(cast(int, row["player_id"])), int(fixture)))
        if mult is None:
            return components

        old_xp = float(components["xp_goals"])
        row_scaled = row.copy()
        row_scaled["attack_multiplier"] = mult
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

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        if features_df.empty:
            return super().predict(features_df, horizon)
        use_glm = not _validate_oracle_state_columns(features_df)
        issue = resolve_asof_target_gw(features_df, self._raw_history)
        mults, hist = self._fit_goals_glm_mults(features_df, issue) if use_glm else ({}, pd.DataFrame())
        self._gls_glm_mults = mults
        try:
            adj_features = self._strip_raw_matchup_xg(features_df, hist) if (mults and not hist.empty) else features_df
            return super().predict(adj_features, horizon)
        finally:
            self._gls_glm_mults = {}


_GRID = (
    ("glm_gls_l10", 10.0),
    ("glm_gls_l50", 50.0),
)

PROTOTYPES = {
    name: type(name, (_ScheduleGoalsGlmModel,), {"variant_name": name, "ridge_lam": lam})
    for name, lam in _GRID
}

_MANIFEST = (
    *(f"history.{col}" for col in _HIST_COLS),
    "features.player_id",
    "features.club_id",
    "features.opponent_id",
    "features.is_home",
    "features.position_id",
    "features.per90_xg",
    "features.attack_multiplier",
    "local.pos",
    "local.w_xg",
    "local.w_th",
    "local.w_mins",
    "local.base_xg",
    "local.threat_90",
    "local.y",
    "local.opp_def",
    "local.own_att",
    "local.home",
    "local.minutes",
)

FEATURES = {name: _MANIFEST for name in PROTOTYPES}
COMPONENTS = {name: "xp_goals" for name in PROTOTYPES}

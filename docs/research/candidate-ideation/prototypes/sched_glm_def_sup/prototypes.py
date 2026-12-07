"""Support-weighted Schedule-Adjusted Defence Poisson GLM (GW4+ kickoff)."""

from __future__ import annotations

import math
from typing import cast

import numpy as np
import pandas as pd
from scipy import optimize

from models.base import resolve_asof_target_gw
from models.bundle_310_all3 import Bundle310All3Model
from models.multi_feature_assist_challenger import _poisson_ridge
from models.participation_state_hybrid import _validate_oracle_state_columns

_DECAY = 0.95
_PSEUDO_MINUTES = 360.0
_MIN_TRAIN_GWS = 3
_MIN_TRAIN_ROWS = 200
_RATE_FLOOR = 0.20
_CHAMP_RATE_FLOOR = 0.05
_OUT_FLOOR = 0.15
_OUT_CEIL = 4.50
_MULT_CLIP = (0.35, 2.50)
_DEFAULT_LEAGUE_XG = 1.35
_DEF_POS = (1, 2)
_APPEARANCE_KEY = ("player_id", "fixture_id")
_FIXTURE_FIELDS = (*_APPEARANCE_KEY, "gameweek_id", "opponent_club_id")
_HIST_COLS = (*_FIXTURE_FIELDS, "was_home", "minutes", "expected_goals", "expected_goals_conceded")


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


def _player_xgc_asof(prior: pd.DataFrame, positions: pd.Series, players: np.ndarray) -> pd.Series:
    """Recency-weighted per-90 xGC shrunk toward GKP/DEF position mean."""
    played = prior.loc[prior["minutes"].gt(0.0)].copy()
    player_pos = positions.reindex(players).fillna(2)
    if played.empty:
        return pd.Series(_DEFAULT_LEAGUE_XG, index=player_pos.index, dtype=float)
    played["pos"] = played["player_id"].map(positions).fillna(2)
    played["expected_goals_conceded"] = played["expected_goals_conceded"].fillna(0.0).clip(lower=0.0)
    by_pos = played.groupby("pos")[["expected_goals_conceded", "minutes"]].sum()
    pos_rate_map = (by_pos["expected_goals_conceded"] / by_pos["minutes"].clip(lower=1.0) * 90.0).to_dict()

    last = played.groupby("player_id")["gameweek_id"].transform("max")
    weight = _DECAY ** np.maximum(0.0, last - played["gameweek_id"])
    sums = pd.DataFrame(
        {
            "player_id": played["player_id"].astype(int),
            "w_xgc": played["expected_goals_conceded"] * weight,
            "w_mins": played["minutes"] * weight,
        }
    ).groupby("player_id")[["w_xgc", "w_mins"]].sum()

    idx = pd.Index(players, name="player_id")
    pos_prior = player_pos.map(pos_rate_map).fillna(_DEFAULT_LEAGUE_XG).to_numpy(dtype=float)
    w_xgc = sums["w_xgc"].reindex(idx).fillna(0.0).to_numpy(dtype=float)
    w_mins = sums["w_mins"].reindex(idx).fillna(0.0).to_numpy(dtype=float)
    rates = (w_xgc + _PSEUDO_MINUTES * pos_prior / 90.0) / (w_mins + _PSEUDO_MINUTES) * 90.0
    return pd.Series(np.clip(rates, _RATE_FLOOR, None), index=idx, dtype=float)


class _SupportWeightedDefenceGlmModel(Bundle310All3Model):
    """Bundle310All3 with support-weighted log blend between Defence GLM and Champion rate."""

    variant_name: str = ""
    ridge_lam: float = 10.0
    l2_club: float = 15.0
    support_k: float = 8.0

    def __init__(self) -> None:
        super().__init__()
        self.ridge_lam = float(type(self).ridge_lam)
        self.l2_club = float(type(self).l2_club)
        self.support_k = float(type(self).support_k)
        self._fit_source = pd.DataFrame()
        self._def_glm_rates: dict[tuple[int, int], float] = {}
        self._club_match_counts: dict[int, int] = {}

    @property
    def name(self) -> str:
        return self.variant_name

    def fit(self, history_df: pd.DataFrame) -> None:
        super().fit(history_df)
        self._fit_source = history_df

    def _fit_def_glm_rates(self, features_df: pd.DataFrame, issue: int) -> dict[tuple[int, int], float]:
        self._club_match_counts = {}
        if features_df.empty:
            return {}
        hist = _reconstruct_club_history(self._fit_source, issue)
        if hist.empty or hist["gameweek_id"].nunique() < _MIN_TRAIN_GWS:
            return {}

        roster = features_df[["player_id", "position_id"]].drop_duplicates("player_id")
        positions = roster.set_index("player_id")["position_id"]
        hist["pos"] = hist["player_id"].map(positions)
        def_hist = hist.loc[hist["pos"].isin(_DEF_POS) & hist["minutes"].gt(0.0)].dropna(
            subset=["expected_goals_conceded"]
        )
        if len(def_hist) < _MIN_TRAIN_ROWS:
            return {}

        train_chunks: list[pd.DataFrame] = []
        for gw in sorted(def_hist["gameweek_id"].unique()):
            if gw < 2:
                continue
            prior_all = hist.loc[hist["gameweek_id"].lt(gw)]
            if prior_all.empty:
                continue
            target = def_hist.loc[def_hist["gameweek_id"].eq(gw)].copy()
            if target.empty:
                continue
            ratings = _fit_club_ratings(prior_all, l2_reg=self.l2_club)
            base_map = _player_xgc_asof(prior_all, positions, target["player_id"].unique())
            base_vals = target["player_id"].map(base_map).fillna(_DEFAULT_LEAGUE_XG).clip(lower=_RATE_FLOOR)
            opp_att = target["opponent_club_id"].astype(int).map(ratings.att).fillna(0.0)
            own_def = target["club_id"].astype(int).map(ratings.def_).fillna(0.0)
            train_chunks.append(
                pd.DataFrame(
                    {
                        "minutes": target["minutes"].to_numpy(dtype=float),
                        "y": target["expected_goals_conceded"].clip(lower=0.0).to_numpy(dtype=float),
                        "base_xgc": base_vals.to_numpy(dtype=float),
                        "opp_att": opp_att.to_numpy(dtype=float),
                        "own_def": own_def.to_numpy(dtype=float),
                        "home": target["was_home"].astype(float).to_numpy(dtype=float),
                    }
                )
            )
        if not train_chunks:
            return {}
        train = pd.concat(train_chunks, ignore_index=True)
        if len(train) < _MIN_TRAIN_ROWS:
            return {}

        log_base = np.log(train["base_xgc"].to_numpy(dtype=float))
        z_train = np.column_stack(
            [
                log_base,
                train["opp_att"].to_numpy(dtype=float),
                train["own_def"].to_numpy(dtype=float),
                train["home"].to_numpy(dtype=float),
            ]
        )
        mu = z_train.mean(axis=0)
        sd = z_train.std(axis=0) + 1e-9
        offset = np.log(train["minutes"].to_numpy(dtype=float) / 90.0) + log_base
        beta = _poisson_ridge((z_train - mu) / sd, train["y"].to_numpy(dtype=float), offset, self.ridge_lam)

        fx = features_df.loc[
            features_df["fixture_id"].ge(0) & features_df["position_id"].isin(_DEF_POS)
        ].drop_duplicates(["player_id", "fixture_id"])
        if fx.empty:
            return {}

        ratings_now = _fit_club_ratings(hist, l2_reg=self.l2_club)
        base_now = _player_xgc_asof(hist, positions, fx["player_id"].unique())
        base_fx = fx["player_id"].map(base_now).fillna(_DEFAULT_LEAGUE_XG).clip(lower=_RATE_FLOOR).to_numpy(dtype=float)
        opp_att_fx = fx["opponent_id"].astype(int).map(ratings_now.att).fillna(0.0).to_numpy(dtype=float)
        own_def_fx = fx["club_id"].astype(int).map(ratings_now.def_).fillna(0.0).to_numpy(dtype=float)
        home_fx = fx["is_home"].astype(bool).to_numpy(dtype=float)

        z_pred = np.column_stack([np.log(base_fx), opp_att_fx, own_def_fx, home_fx])
        mult = np.clip(np.exp(beta[0] + ((z_pred - mu) / sd) @ beta[1:]), *_MULT_CLIP)
        rates = np.clip(base_fx * mult, _OUT_FLOOR, _OUT_CEIL)

        counts = hist.assign(club_id_int=hist["club_id"].astype(int)).groupby("club_id_int")["fixture_id"].nunique()
        self._club_match_counts = {int(cid): int(cnt) for cid, cnt in counts.items()}
        return {
            (int(pid), int(fid)): float(rate)
            for pid, fid, rate in zip(fx["player_id"], fx["fixture_id"], rates, strict=True)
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
        fixture = row.get("fixture_id")
        if position in ("GK", "D") and fixture is not None and not pd.isna(fixture) and self._def_glm_rates:
            glm_rate = self._def_glm_rates.get((int(cast(int, row["player_id"])), int(fixture)))
            raw_champ = row.get("per90_goals_conceded")
            try:
                champ_rate_val = float(cast(float | int | str, raw_champ)) if raw_champ is not None else float("nan")
            except (TypeError, ValueError):
                champ_rate_val = float("nan")
            club_id = row.get("club_id")
            opp_id = row.get("opponent_id")
            if (
                glm_rate is not None
                and math.isfinite(glm_rate)
                and glm_rate > 0.0
                and math.isfinite(champ_rate_val)
                and club_id is not None
                and not pd.isna(club_id)
                and opp_id is not None
                and not pd.isna(opp_id)
            ):
                n_min = min(
                    self._club_match_counts.get(int(cast(int, club_id)), 0),
                    self._club_match_counts.get(int(cast(int, opp_id)), 0),
                )
                if n_min > 0:
                    w_pair = n_min / (n_min + self.support_k)
                    champ_rate = max(_CHAMP_RATE_FLOOR, champ_rate_val)
                    blended = math.exp(
                        w_pair * math.log(max(_CHAMP_RATE_FLOOR, glm_rate))
                        + (1.0 - w_pair) * math.log(champ_rate)
                    )
                    row = row.copy()
                    row["per90_goals_conceded"] = min(_OUT_CEIL, max(_OUT_FLOOR, blended))
        return super()._project_event_components(
            row,
            position,
            expected_minutes,
            clean_sheet_minutes=clean_sheet_minutes,
            p_sixty_mins=p_sixty_mins,
        )

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        if features_df.empty:
            return super().predict(features_df, horizon)
        use_glm = not _validate_oracle_state_columns(features_df)
        issue = resolve_asof_target_gw(features_df, self._raw_history)
        self._def_glm_rates = self._fit_def_glm_rates(features_df, issue) if use_glm else {}
        try:
            return super().predict(features_df, horizon)
        finally:
            self._def_glm_rates = {}
            self._club_match_counts = {}


PROTOTYPES = {
    "glm_def_l10_sup_k8": type(
        "glm_def_l10_sup_k8",
        (_SupportWeightedDefenceGlmModel,),
        {"variant_name": "glm_def_l10_sup_k8", "ridge_lam": 10.0, "support_k": 8.0},
    ),
}

_MANIFEST = (
    *(f"history.{col}" for col in _HIST_COLS),
    "features.player_id",
    "features.club_id",
    "features.opponent_id",
    "features.is_home",
    "features.position_id",
    "features.per90_goals_conceded",
    "local.pos",
    "local.w_xgc",
    "local.w_mins",
    "local.y",
    "local.base_xgc",
    "local.opp_att",
    "local.own_def",
    "local.home",
    "local.minutes",
    "local.club_match_counts",
)

FEATURES = {name: _MANIFEST for name in PROTOTYPES}
COMPONENTS = {name: "xp_clean_sheet" for name in PROTOTYPES}

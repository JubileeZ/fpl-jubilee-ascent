"""Assist GLM upgraded to Schedule-Adjusted Ridge Poisson Club Ratings (GW4+ kickoff)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import optimize

from models.base import resolve_asof_target_gw
from models.bundle_310_all3 import Bundle310All3Model
from models.multi_feature_assist_challenger import (
    _GOALKEEPER,
    _MIN_TRAIN_GWS,
    _MIN_TRAIN_ROWS,
    _MULT_CLIP,
    _RIDGE_LAMBDA,
    _design,
    _player_asof,
    _poisson_ridge,
)

_DEFAULT_LEAGUE_XG = 1.35
_HIST_COLS = (
    "player_id",
    "fixture_id",
    "gameweek_id",
    "opponent_club_id",
    "was_home",
    "minutes",
    "expected_goals",
    "expected_assists",
    "creativity",
)


class _ClubRatings:
    __slots__ = ("att", "def_")

    def __init__(self, att: dict[int, float], def_: dict[int, float]) -> None:
        self.att = att
        self.def_ = def_


def _fit_club_ratings(club_fx: pd.DataFrame, *, l2_reg: float) -> _ClubRatings:
    """Fit Ridge Poisson GLM ``log(mu) = b0 + att[club] + def[opp] + b_home * is_home`` on club xG."""
    if club_fx.empty:
        return _ClubRatings({}, {})
    y = club_fx["xg_for"].fillna(0.0).clip(lower=0.0).to_numpy(dtype=float)
    n_fixtures = int(club_fx["fixture_id"].nunique())
    mean_xg = float(np.mean(y)) if len(y) else _DEFAULT_LEAGUE_XG
    mean_xg = mean_xg if (math.isfinite(mean_xg) and mean_xg > 1e-6) else _DEFAULT_LEAGUE_XG
    if n_fixtures < 2 or len(club_fx) < 4 or float(np.sum(y)) <= 0.0:
        return _ClubRatings({}, {})

    clubs = sorted(set(club_fx["club"].astype(int)).union(set(club_fx["opp"].astype(int))))
    c_map = {cid: idx for idx, cid in enumerate(clubs)}
    c_idx = club_fx["club"].astype(int).map(c_map).to_numpy(dtype=int)
    o_idx = club_fx["opp"].astype(int).map(c_map).to_numpy(dtype=int)
    is_home = club_fx["is_home"].astype(bool).to_numpy(dtype=float)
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
        att={cid: float(att_raw[i] - att_mean) for i, cid in enumerate(clubs)},
        def_={cid: float(def_raw[i] - def_mean) for i, cid in enumerate(clubs)},
    )


def _club_fixture_table_with_home(hist: pd.DataFrame) -> pd.DataFrame:
    sides = hist.groupby("fixture_id")["opponent_club_id"].agg(["min", "max"])
    frame = hist.join(sides, on="fixture_id")
    frame = frame[frame["min"] != frame["max"]]
    frame = frame.assign(club=frame["min"] + frame["max"] - frame["opponent_club_id"])
    club = frame.groupby(["fixture_id", "club"], as_index=False).agg(
        gameweek_id=("gameweek_id", "first"),
        xg_for=("expected_goals", "sum"),
        is_home=("was_home", "first"),
    )
    other = club[["fixture_id", "club"]].rename(columns={"club": "opp"})
    club = club.merge(other, on="fixture_id")
    return club[club["club"] != club["opp"]].reset_index(drop=True)


class _ScheduleAssistGlmModel(Bundle310All3Model):
    """Bundle310All3 replacing raw _club_asof inside Assist GLM with Schedule-Adjusted Club Ratings."""

    variant_name: str = ""
    l2_club: float = 15.0

    def __init__(self) -> None:
        super().__init__()
        self.l2_club = float(type(self).l2_club)

    @property
    def name(self) -> str:
        return self.variant_name

    @staticmethod
    def _attach_sched_club(
        frame: pd.DataFrame,
        own: np.ndarray,
        opp: np.ndarray,
        ratings: _ClubRatings,
    ) -> pd.DataFrame:
        att_map = ratings.att
        def_map = ratings.def_
        team_att = np.exp(pd.Series(own).map(att_map).fillna(0.0).to_numpy(dtype=float))
        opp_def = np.exp(pd.Series(opp).map(def_map).fillna(0.0).to_numpy(dtype=float))
        return frame.assign(team_att=team_att, opp_def=opp_def)

    def _fit_assist_rates(self, features_df: pd.DataFrame) -> dict[tuple[int, int], float]:
        hist = self._history
        if features_df.empty or hist.empty or hist["gameweek_id"].nunique() < _MIN_TRAIN_GWS:
            return {}
        positions = features_df.drop_duplicates("player_id").set_index("player_id")["position_id"]
        club_fx = _club_fixture_table_with_home(hist)
        if club_fx.empty:
            return {}

        club_of = club_fx.set_index(["fixture_id", "opp"])["club"]
        rows: list[pd.DataFrame] = []
        for gw in sorted(hist["gameweek_id"].unique()):
            prior = hist[hist["gameweek_id"] < gw]
            if gw < 2 or prior.empty:
                continue
            target = hist[(hist["gameweek_id"] == gw) & (hist["minutes"] > 0)]
            if target.empty:
                continue
            ratings = _fit_club_ratings(club_fx[club_fx["gameweek_id"] < gw], l2_reg=self.l2_club)
            own = club_of.reindex(
                pd.MultiIndex.from_arrays([target["fixture_id"], target["opponent_club_id"]])
            ).to_numpy()
            frame = pd.concat(
                [
                    pd.DataFrame(
                        {
                            "minutes": target["minutes"].to_numpy(),
                            "y": target["expected_assists"].to_numpy(),
                            "home": target["was_home"].astype(bool).to_numpy(),
                        }
                    ),
                    _player_asof(prior, positions, target["player_id"].unique())
                    .reindex(target["player_id"].to_numpy())
                    .reset_index(drop=True),
                ],
                axis=1,
            )
            rows.append(self._attach_sched_club(frame, own, target["opponent_club_id"].to_numpy(), ratings))

        train = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
        train = train[train["position"] != _GOALKEEPER] if not train.empty else train
        if len(train) < _MIN_TRAIN_ROWS:
            return {}

        log_base, z = _design(train)
        mu, sd = z.mean(axis=0), z.std(axis=0) + 1e-9
        offset = np.log(train["minutes"].to_numpy() / 90.0) + log_base
        beta = _poisson_ridge((z - mu) / sd, train["y"].to_numpy(dtype=float), offset, _RIDGE_LAMBDA)

        target_gw = resolve_asof_target_gw(features_df, hist)
        fx = features_df[features_df["fixture_id"] >= 0].drop_duplicates(["player_id", "fixture_id"])
        ratings_now = _fit_club_ratings(club_fx[club_fx["gameweek_id"] < target_gw], l2_reg=self.l2_club)
        frame = pd.concat(
            [
                pd.DataFrame(
                    {
                        "player_id": fx["player_id"].to_numpy(),
                        "fixture_id": fx["fixture_id"].to_numpy(),
                        "home": fx["is_home"].astype(bool).to_numpy(),
                    }
                ),
                _player_asof(hist, positions, fx["player_id"].unique())
                .reindex(fx["player_id"].to_numpy())
                .reset_index(drop=True),
            ],
            axis=1,
        )
        frame = self._attach_sched_club(frame, fx["club_id"].to_numpy(), fx["opponent_id"].to_numpy(), ratings_now)
        log_base, z = _design(frame)
        rates = np.exp(log_base) * np.clip(np.exp(beta[0] + ((z - mu) / sd) @ beta[1:]), *_MULT_CLIP)
        keep = frame["position"].to_numpy() != _GOALKEEPER
        return {
            (int(pid), int(fid)): float(rate)
            for pid, fid, rate, ok in zip(frame["player_id"], frame["fixture_id"], rates, keep, strict=True)
            if ok
        }


_GRID = (
    ("glm_ast_l10", 10.0),
    ("glm_ast_l15", 15.0),
)

PROTOTYPES = {
    name: type(name, (_ScheduleAssistGlmModel,), {"variant_name": name, "l2_club": l2})
    for name, l2 in _GRID
}

_MANIFEST = (
    *(f"history.{col}" for col in _HIST_COLS),
    "features.player_id",
    "features.club_id",
    "features.opponent_id",
    "features.is_home",
    "features.position_id",
    "local.min",
    "local.max",
    "local.club",
    "local.opp",
    "local.xg_for",
    "local.position",
    "local.y",
    "local.minutes",
    "local.home",
    "local.is_home",
)

FEATURES = {name: _MANIFEST for name in PROTOTYPES}
COMPONENTS = {name: "xp_assists" for name in PROTOTYPES}

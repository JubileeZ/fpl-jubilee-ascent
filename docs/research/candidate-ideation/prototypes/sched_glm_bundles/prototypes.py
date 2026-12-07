"""Stage-2 ADR 0075 bundles and Leave-One-Out ablations for Schedule-Adjusted GLMs + Option B Attack."""

from __future__ import annotations

import math
from typing import cast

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
from models.participation_state_hybrid import _validate_oracle_state_columns

_DECAY = 0.95
_PSEUDO_MINUTES = 360.0
_RATE_FLOOR = 0.20
_OUT_FLOOR = 0.15
_OUT_CEIL = 4.50
_DEF_MULT_CLIP = (0.35, 2.50)
_DEFAULT_LEAGUE_XG = 1.35
_DEF_POS = (1, 2)
_ATT_POS = (3, 4)
_APPEARANCE_KEY = ("player_id", "fixture_id")
_FIXTURE_FIELDS = (*_APPEARANCE_KEY, "gameweek_id", "opponent_club_id")
_PLAYER_CLUB = ("player_id", "club_id")
_HIST_COLS_RECON = (
    *_FIXTURE_FIELDS,
    "was_home",
    "minutes",
    "expected_goals",
    "expected_assists",
    "expected_goals_conceded",
)
_HIST_COLS_AST = (
    *_FIXTURE_FIELDS,
    "was_home",
    "minutes",
    "expected_goals",
    "expected_assists",
    "creativity",
)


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


def _fit_poisson_club_ratings(
    club_ids: np.ndarray,
    opp_ids: np.ndarray,
    is_home_arr: np.ndarray,
    xg_arr: np.ndarray,
    n_fixtures: int,
    *,
    l2_reg: float,
) -> _ClubRatings:
    """Fit Ridge Poisson GLM ``log(mu) = b0 + att[club] + def[opp] + b_home * is_home``."""
    mean_xg = float(np.mean(xg_arr)) if len(xg_arr) else _DEFAULT_LEAGUE_XG
    mean_xg = mean_xg if (math.isfinite(mean_xg) and mean_xg > 1e-6) else _DEFAULT_LEAGUE_XG
    if n_fixtures < 2 or len(xg_arr) < 4 or float(np.sum(xg_arr)) <= 0.0:
        return _ClubRatings(math.log(mean_xg), 0.0, {}, {}, mean_xg)

    clubs = sorted(set(club_ids.tolist()).union(set(opp_ids.tolist())))
    c_map = {cid: idx for idx, cid in enumerate(clubs)}
    c_idx = np.array([c_map[int(cid)] for cid in club_ids], dtype=int)
    o_idx = np.array([c_map[int(cid)] for cid in opp_ids], dtype=int)
    is_home = is_home_arr.astype(float)
    n_clubs = len(clubs)

    def _obj(theta: np.ndarray) -> tuple[float, np.ndarray]:
        b0, b_home = float(theta[0]), float(theta[1])
        att_v, def_v = theta[2 : 2 + n_clubs], theta[2 + n_clubs :]
        eta = np.clip(b0 + b_home * is_home + att_v[c_idx] + def_v[o_idx], -10.0, 4.0)
        mu = np.exp(eta)
        diff = mu - xg_arr
        loss = float(np.sum(mu - xg_arr * eta) + 0.5 * l2_reg * (np.sum(att_v * att_v) + np.sum(def_v * def_v)))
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


def _reconstruct_club_history(history_df: pd.DataFrame, cutoff_gw: int) -> pd.DataFrame:
    if history_df.empty or not set(_HIST_COLS_RECON).issubset(history_df.columns):
        return pd.DataFrame(columns=[*_HIST_COLS_RECON, "club_id"])
    hist = history_df.loc[:, list(_HIST_COLS_RECON)].copy()
    hist["was_home"] = hist["was_home"].astype(bool)
    num_cols = [c for c in _HIST_COLS_RECON if c != "was_home"]
    hist[num_cols] = hist[num_cols].apply(pd.to_numeric, errors="coerce")
    hist = hist.replace([np.inf, -np.inf], np.nan)

    valid_keys = hist[list(_FIXTURE_FIELDS)].fillna(0).gt(0).all(axis=1)
    hist = hist.loc[valid_keys & hist["gameweek_id"].lt(int(cutoff_gw))].drop_duplicates().reset_index(drop=True)
    if hist.empty:
        return pd.DataFrame(columns=[*_HIST_COLS_RECON, "club_id"])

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


def _ratings_from_hist(hist: pd.DataFrame, *, l2_reg: float) -> _ClubRatings:
    if hist.empty:
        return _ClubRatings(math.log(_DEFAULT_LEAGUE_XG), 0.0, {}, {}, _DEFAULT_LEAGUE_XG)
    work = hist.copy()
    work["expected_goals"] = work["expected_goals"].fillna(0.0).clip(lower=0.0)
    club_fx = work.groupby(
        ["fixture_id", "gameweek_id", "club_id", "opponent_club_id", "was_home"], as_index=False
    )["expected_goals"].sum()
    return _fit_poisson_club_ratings(
        club_fx["club_id"].astype(int).to_numpy(),
        club_fx["opponent_club_id"].astype(int).to_numpy(),
        club_fx["was_home"].astype(bool).to_numpy(),
        club_fx["expected_goals"].to_numpy(dtype=float),
        int(club_fx["fixture_id"].nunique()),
        l2_reg=l2_reg,
    )


def _player_xgc_asof(prior: pd.DataFrame, positions: pd.Series, players: np.ndarray) -> pd.Series:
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


class _ScheduleBundledModel(Bundle310All3Model):
    """Composable ADR 0075 schedule bundle combining Stage-1 winners with zero assist double-count."""

    variant_name: str = ""
    use_glm_def: bool = False
    use_glm_ast: bool = False
    use_att_deb: bool = False

    def __init__(self) -> None:
        super().__init__()
        cls = type(self)
        self.use_glm_def = bool(cls.use_glm_def)
        self.use_glm_ast = bool(cls.use_glm_ast)
        self.use_att_deb = bool(cls.use_att_deb)
        self._fit_source = pd.DataFrame()
        self._def_glm_rates: dict[tuple[int, int], float] = {}
        self._cached_glm_ast_rates: dict[tuple[int, int], float] | None = None
        self._assist_delta_by_key: dict[tuple[int, int], float] = {}

    @property
    def name(self) -> str:
        return self.variant_name

    def fit(self, history_df: pd.DataFrame) -> None:
        super().fit(history_df)
        self._fit_source = history_df

    def _fit_def_glm_rates(self, features_df: pd.DataFrame, issue: int) -> dict[tuple[int, int], float]:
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
            ratings = _ratings_from_hist(prior_all, l2_reg=15.0)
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
        beta = _poisson_ridge((z_train - mu) / sd, train["y"].to_numpy(dtype=float), offset, 10.0)

        fx = features_df.loc[
            features_df["fixture_id"].ge(0) & features_df["position_id"].isin(_DEF_POS)
        ].drop_duplicates(["player_id", "fixture_id"])
        if fx.empty:
            return {}

        ratings_now = _ratings_from_hist(hist, l2_reg=15.0)
        base_now = _player_xgc_asof(hist, positions, fx["player_id"].unique())
        base_fx = fx["player_id"].map(base_now).fillna(_DEFAULT_LEAGUE_XG).clip(lower=_RATE_FLOOR).to_numpy(dtype=float)
        opp_att_fx = fx["opponent_id"].astype(int).map(ratings_now.att).fillna(0.0).to_numpy(dtype=float)
        own_def_fx = fx["club_id"].astype(int).map(ratings_now.def_).fillna(0.0).to_numpy(dtype=float)
        home_fx = fx["is_home"].astype(bool).to_numpy(dtype=float)

        z_pred = np.column_stack([np.log(base_fx), opp_att_fx, own_def_fx, home_fx])
        mult = np.clip(np.exp(beta[0] + ((z_pred - mu) / sd) @ beta[1:]), *_DEF_MULT_CLIP)
        rates = np.clip(base_fx * mult, _OUT_FLOOR, _OUT_CEIL)
        return {
            (int(pid), int(fid)): float(rate)
            for pid, fid, rate in zip(fx["player_id"], fx["fixture_id"], rates, strict=True)
        }

    def _fit_sched_assist_rates(self, features_df: pd.DataFrame) -> dict[tuple[int, int], float]:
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
            sub_fx = club_fx[club_fx["gameweek_id"] < gw]
            ratings = _fit_poisson_club_ratings(
                sub_fx["club"].astype(int).to_numpy(),
                sub_fx["opp"].astype(int).to_numpy(),
                sub_fx["is_home"].astype(bool).to_numpy(),
                sub_fx["xg_for"].fillna(0.0).clip(lower=0.0).to_numpy(dtype=float),
                int(sub_fx["fixture_id"].nunique()),
                l2_reg=15.0,
            )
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
            team_att = np.exp(pd.Series(own).map(ratings.att).fillna(0.0).to_numpy(dtype=float))
            opp_def = np.exp(pd.Series(target["opponent_club_id"].to_numpy()).map(ratings.def_).fillna(0.0).to_numpy(dtype=float))
            rows.append(frame.assign(team_att=team_att, opp_def=opp_def))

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
        sub_now = club_fx[club_fx["gameweek_id"] < target_gw]
        ratings_now = _fit_poisson_club_ratings(
            sub_now["club"].astype(int).to_numpy(),
            sub_now["opp"].astype(int).to_numpy(),
            sub_now["is_home"].astype(bool).to_numpy(),
            sub_now["xg_for"].fillna(0.0).clip(lower=0.0).to_numpy(dtype=float),
            int(sub_now["fixture_id"].nunique()),
            l2_reg=15.0,
        )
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
        team_att_fx = np.exp(pd.Series(fx["club_id"].to_numpy()).map(ratings_now.att).fillna(0.0).to_numpy(dtype=float))
        opp_def_fx = np.exp(pd.Series(fx["opponent_id"].to_numpy()).map(ratings_now.def_).fillna(0.0).to_numpy(dtype=float))
        frame = frame.assign(team_att=team_att_fx, opp_def=opp_def_fx)
        log_base, z = _design(frame)
        rates = np.exp(log_base) * np.clip(np.exp(beta[0] + ((z - mu) / sd) @ beta[1:]), *_MULT_CLIP)
        keep = frame["position"].to_numpy() != _GOALKEEPER
        return {
            (int(pid), int(fid)): float(rate)
            for pid, fid, rate, ok in zip(frame["player_id"], frame["fixture_id"], rates, keep, strict=True)
            if ok
        }

    def _compute_attack_deltas(self, features_df: pd.DataFrame, issue: int) -> tuple[pd.Series, pd.Series]:
        hist = _reconstruct_club_history(self._fit_source, issue)
        if hist.empty:
            return pd.Series(dtype=float), pd.Series(dtype=float)
        club_xg = _club_fixture_xg(hist)
        if club_xg.empty or float(club_xg["expected_goals"].sum()) <= 0.0:
            return pd.Series(dtype=float), pd.Series(dtype=float)
        ratings = _ratings_from_hist(hist, l2_reg=15.0)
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

        opp_def = played["opponent_club_id"].astype(int).map(ratings.def_).fillna(0.0).to_numpy(dtype=float)
        att_home = np.where(played["was_home"].to_numpy(dtype=bool), ratings.home_beta, 0.0)
        opp_xgc = np.exp(np.clip(ratings.intercept + opp_def + att_home, -10.0, 4.0))
        opp_delta = opp_xgc - ratings.league_mean_xg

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
        xg_deb = np.clip(xg_raw - 0.20 * sh_xg * opp_delta * exp_frac, 0.0, None)
        xa_deb = np.clip(xa_raw - 0.20 * sh_xa * opp_delta * exp_frac, 0.0, None)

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
        if self.use_glm_ast:
            glm_rates = (
                self._cached_glm_ast_rates
                if self._cached_glm_ast_rates is not None
                else self._fit_sched_assist_rates(features_df)
            )
            if glm_rates:
                return glm_rates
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
            rate = self._def_glm_rates.get((int(cast(int, row["player_id"])), int(fixture)))
            if rate is not None:
                row = row.copy()
                row["per90_goals_conceded"] = rate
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

        features = features_df
        issue = resolve_asof_target_gw(features_df, self._raw_history)
        if self.use_glm_def and not _validate_oracle_state_columns(features_df):
            self._def_glm_rates = self._fit_def_glm_rates(features_df, issue)
        else:
            self._def_glm_rates = {}

        if self.use_glm_ast:
            self._cached_glm_ast_rates = self._fit_sched_assist_rates(features_df)
        else:
            self._cached_glm_ast_rates = None

        if self.use_att_deb:
            d_xg, d_xa = self._compute_attack_deltas(features_df, issue)
            if not d_xg.empty:
                keys = pd.MultiIndex.from_frame(features_df[list(_PLAYER_CLUB)])
                delta_xg = d_xg.reindex(keys).fillna(0.0).to_numpy(dtype=float)
                eligible = features_df["position_id"].isin(_ATT_POS)
                features = features_df.copy()
                in_xg = pd.to_numeric(features["per90_xg"], errors="coerce").fillna(0.0).astype(float)
                features["per90_xg"] = in_xg.where(~eligible, (in_xg + delta_xg).clip(lower=0.0))

                glm_ast_active = bool(self._cached_glm_ast_rates)
                if not glm_ast_active:
                    delta_xa = d_xa.reindex(keys).fillna(0.0).to_numpy(dtype=float)
                    in_xa = pd.to_numeric(features["per90_xa"], errors="coerce").fillna(0.0).astype(float)
                    features["per90_xa"] = in_xa.where(~eligible, (in_xa + delta_xa).clip(lower=0.0))
                    self._assist_delta_by_key = {(int(k[0]), int(k[1])): float(v) for k, v in d_xa.items()}
                else:
                    self._assist_delta_by_key = {}
            else:
                self._assist_delta_by_key = {}
        else:
            self._assist_delta_by_key = {}

        try:
            return super().predict(features, horizon)
        finally:
            self._def_glm_rates = {}
            self._cached_glm_ast_rates = None
            self._assist_delta_by_key = {}


_GRID = (
    ("bundle_sched_glm_def_ast", True, True, False),
    ("bundle_sched_all3", True, True, True),
    ("bundle_sched_def_att", True, False, True),
    ("bundle_sched_ast_att", False, True, True),
)

PROTOTYPES = {
    name: type(
        name,
        (_ScheduleBundledModel,),
        {
            "variant_name": name,
            "use_glm_def": use_def,
            "use_glm_ast": use_ast,
            "use_att_deb": use_att,
        },
    )
    for name, use_def, use_ast, use_att in _GRID
}

_MANIFEST = (
    *(f"history.{col}" for col in sorted(set(_HIST_COLS_RECON) | set(_HIST_COLS_AST))),
    "features.player_id",
    "features.fixture_id",
    "features.club_id",
    "features.opponent_id",
    "features.is_home",
    "features.position_id",
    "features.per90_goals_conceded",
    "features.per90_xg",
    "features.per90_xa",
    "local.pos",
    "local.w_xgc",
    "local.w_mins",
    "local.y",
    "local.base_xgc",
    "local.opp_att",
    "local.own_def",
    "local.home",
    "local.minutes",
    "local.min",
    "local.max",
    "local.club",
    "local.opp",
    "local.xg_for",
    "local.position",
    "local.is_home",
    "local.w_dxg",
    "local.w_dxa",
)

FEATURES = {name: _MANIFEST for name in PROTOTYPES}
COMPONENTS = {name: "all" for name in PROTOTYPES}

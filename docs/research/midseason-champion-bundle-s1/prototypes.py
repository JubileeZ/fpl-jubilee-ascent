"""Isolated GlmDefL10SupK8Model prototypes for Map #476 Track 1.2 (4 orthogonal arms).

Zero edits to `models/`, `features/`, or `config/model_selection.json`.
Preserves `Oracle Participation State` pass-through, `GW1-3` Champion fallback where
applicable, exact ledger reconciliation, and strict `< issue_gw` causality.

Arms:
- Arm 1 (Bonus & Opta-assist decoupling + ADR 0086 baseline BPS):
  `arm1_bonus_bugfix`, `arm1_bonus_adr86_a30`, `arm1_bonus_adr86_a45`
- Arm 2 (Attack tail calibration + 0-BPS ADR 0086 fantasy-assist spillover):
  `arm2_cal_rate`, `arm2_cal_rate_ast86_half`, `arm2_cal_rate_ast86_full`
- Arm 3 (GK saves/pen-saved + MID clean-sheet GLM extension):
  `arm3_gk_saves_k1800`, `arm3_gk_saves_pen_midcs`
- Arm 4 (ADR 0086 split-shrinkage DefCon + within-player NB dispersion):
  `arm4_dc_split_k180`, `arm4_dc_split_k180_r20`
"""

from __future__ import annotations

from collections import defaultdict
import math
from typing import cast

import numpy as np
import pandas as pd

from models.base import resolve_asof_target_gw
from models.bundle_310_all3 import Bundle310All3Model
from models.glm_def_l10_sup_k8 import (
    _CHAMP_RATE_FLOOR,
    _DEFAULT_LEAGUE_XG,
    _MULT_CLIP,
    _OUT_CEIL,
    _OUT_FLOOR,
    _RATE_FLOOR,
    GlmDefL10SupK8Model,
    _fit_club_ratings,
    _player_xgc_asof,
    _reconstruct_club_history,
)
from models.hold_chase_challenger import (
    _CEILING_TILT_FROM,
    _MINS_TILT,
    _XG_SHARP_FROM,
    _XG_SHARP_SLOPE,
    _XG_TRIM_BELOW,
    _XG_TRIM_FACTOR,
)
from models.metrics_component_hybrid import _negbin_cdf_complement
from models.multi_feature_assist_challenger import _poisson_ridge
from models.native_scoring_context import native_scoring_row
from models.participation_state_hybrid import _validate_oracle_state_columns
from models.scoring_matrix import event_points

_BASE_FEATURES: tuple[str, ...] = (
    "features.player_id",
    "features.fixture_id",
    "features.gameweek_id",
    "features.position_id",
    "features.club_id",
    "features.opponent_id",
    "features.is_home",
    "features.difficulty",
    "features.attack_multiplier",
    "features.defence_multiplier",
    "features.per90_xg",
    "features.per90_xa",
    "features.per90_threat",
    "features.per90_creativity",
    "features.per90_goals",
    "features.per90_assists",
    "features.per90_goals_conceded",
    "features.per90_defensive_contribution",
    "features.per90_saves",
    "features.per90_penalties_saved",
    "features.per90_own_goals",
    "features.per90_yellow_cards",
    "features.per90_red_cards",
    "features.per90_penalties_missed",
    "features.per90_shots",
    "features.per90_shots_on_target",
    "features.per90_cbi",
    "features.per90_recoveries",
    "features.per90_key_passes",
    "features.per90_fouls",
    "features.per90_fouls_won",
    "features.xmins_if_start",
    "features.xmins_if_sub_in",
    "features.p_start",
    "features.p_sub_in",
    "features.p_dnp",
    "features.p_60_if_start",
    "features.p_60_if_sub_in",
    "history.player_id",
    "history.fixture_id",
    "history.gameweek_id",
    "history.opponent_club_id",
    "history.was_home",
    "history.minutes",
    "history.goals_scored",
    "history.assists",
    "history.clean_sheets",
    "history.goals_conceded",
    "history.saves",
    "history.yellow_cards",
    "history.red_cards",
    "history.penalties_saved",
    "history.penalties_missed",
    "history.own_goals",
    "history.bps",
    "history.expected_goals",
    "history.expected_assists",
    "history.expected_goals_conceded",
    "history.defensive_contribution",
    "history.clearances_blocks_interceptions",
    "history.recoveries",
    "history.key_passes",
    "history.total_shots",
    "history.shots_on_target",
    "history.fouls",
    "history.fouls_won",
    "local.pos",
    "local.res_bps",
    "local.w_rb",
    "local.w_m",
    "local.base_xgc",
    "local.opp_att",
    "local.own_def",
    "local.home",
    "local.club_id_int",
    "local.dc_res",
    "local.opta_assists_qty",
    "local.true_expected_saves",
    "local.true_gc_lambda",
    "local.baseline_res_bps",
    "local.events",
    "local.mins",
    "local.y",
    "local.xp_goals",
    "local.xp_assists",
    "local.xp_clean_sheet",
    "local.xp_defcon",
    "local.xp_saves",
    "local.xp_yellow_cards",
    "local.xp_red_cards",
    "local.xp_penalties_missed",
    "local.xp_penalties_saved",
    "local.xp_own_goals",
    "local.xbps",
    "local.projected_points",
    "local.projected_minutes",
)

_DECAY = 0.95
_BASE_K = 360.0
_MIN_TRAIN_GWS = 3
_MIN_TRAIN_ROWS = 200
_GKP_POS = 1
_OUTFIELD_POS: tuple[int, ...] = (2, 3, 4)
_POS_CODE_TO_ID: dict[str, int] = {"GK": 1, "D": 2, "M": 3, "F": 4}
_BPS_GOAL_WEIGHTS: dict[int, float] = {1: 12.0, 2: 12.0, 3: 18.0, 4: 24.0}
_PTS_GOAL_WEIGHTS: dict[int, float] = {1: 10.0, 2: 6.0, 3: 5.0, 4: 4.0}
_BPS_RIDGE_COLS: tuple[str, ...] = (
    "clearances_blocks_interceptions",
    "recoveries",
    "key_passes",
    "shots_on_target",
    "fouls",
    "fouls_won",
)
_AST_SPILL_COLS: tuple[str, ...] = ("total_shots", "shots_on_target", "fouls_won")
_AST_SPILL_RIDGE = 50.0
_AST_SPILL_MAX_DELTA_PER90 = 0.25
_SAVES_K = 1800.0
_PEN_SAVED_K = 3600.0
_CBI_K = 180.0
_DC_RES_K = 360.0
_DC_RATIO_CLIP = (0.3, 3.0)
_SAVES_RATIO_CLIP = (0.2, 5.0)
_MID_DEF_RIDGE = 10.0
_MID_DEF_CLUB_L2 = 15.0
_MID_DEF_SUP_K = 8.0
_BPS_EB_K = 900.0
_BPS_RIDGE_LAM = 100.0
_BPS_RES_CLIP = (-10.0, 25.0)


def _invert_holdchase_xg(xg_after: float) -> float:
    """Exact inverse of HoldChaseChallengerModel's sharp/trim transform on per90_xg."""
    y = float(xg_after)
    if not math.isfinite(y) or y <= 0.0:
        return 0.0
    trim_edge = _XG_TRIM_BELOW * _XG_TRIM_FACTOR
    if y < trim_edge:
        return y / _XG_TRIM_FACTOR
    if y <= _XG_SHARP_FROM:
        return y
    mid_edge = (2.0 * _XG_SHARP_FROM) * (1.0 + _XG_SHARP_SLOPE)
    if y < mid_edge:
        a = _XG_SHARP_SLOPE / _XG_SHARP_FROM
        b = 1.0 - _XG_SHARP_SLOPE
        disc = max(0.0, b * b + 4.0 * a * y)
        return (-b + math.sqrt(disc)) / (2.0 * a)
    return y / (1.0 + _XG_SHARP_SLOPE)


def _position_map(features_df: pd.DataFrame) -> pd.Series:
    return features_df.drop_duplicates("player_id").set_index("player_id")["position_id"].astype(int)


def _safe_float(val: object, default: float = 0.0) -> float:
    if val is None or pd.isna(val):
        return default
    out = float(cast(float | int | str, val))
    return out if math.isfinite(out) else default


def _effective_defence_multiplier(row: pd.Series) -> float:
    raw = row.get("defence_multiplier")
    if raw is not None and not pd.isna(raw):
        val = _safe_float(raw, float("nan"))
        if math.isfinite(val):
            return val
    return max(0.2, _safe_float(row.get("difficulty"), 3.0) / 3.0)


def _shrunk_event_rates(
    hist: pd.DataFrame,
    positions: pd.Series,
    event_col: str,
    k_pseudo_mins: float,
) -> tuple[pd.Series, dict[int, float]]:
    if hist.empty or event_col not in hist.columns:
        return pd.Series(dtype=float), {}
    pos = hist["player_id"].map(positions)
    valid = pos.notna()
    h = hist.loc[valid].copy()
    if h.empty:
        return pd.Series(dtype=float), {}
    h_pos = pos.loc[valid].astype(int)
    by_pos = h.groupby(h_pos)[[event_col, "minutes"]].sum()
    pos_rate_map = {
        int(p_id): float(row[event_col]) / max(float(row["minutes"]), 1.0) * 90.0
        for p_id, row in by_pos.iterrows()
    }
    last_gw = h.groupby("player_id")["gameweek_id"].transform("max")
    weight = _DECAY ** np.maximum(0.0, last_gw - h["gameweek_id"])
    sums = (
        pd.DataFrame(
            {
                "player_id": h["player_id"],
                "events": h[event_col] * weight,
                "mins": h["minutes"] * weight,
            }
        )
        .groupby("player_id")
        .sum()
    )
    player_pos = positions.reindex(sums.index).astype(int)
    prior = player_pos.map(pos_rate_map).fillna(0.0)
    if math.isinf(k_pseudo_mins):
        return prior.astype(float), pos_rate_map
    rates = (sums["events"] + k_pseudo_mins * prior / 90.0) / (sums["mins"] + k_pseudo_mins).clip(lower=1e-9) * 90.0
    return rates.astype(float), pos_rate_map


class MidseasonBundleModel(GlmDefL10SupK8Model):
    """Composable GlmDefL10SupK8Model subclass supporting Map #476 Arms 1-4."""

    variant_name: str = "midseason_base"
    fix_bonus_bugs: bool = False
    baseline_bps_alpha: float = 0.0
    cal_rate: bool = False
    ast86_spill_scale: float = 0.0
    gk_saves_k1800: bool = False
    gk_pen_saved_k3600: bool = False
    mid_cs_glm: bool = False
    dc_split_k180: bool = False
    dc_within_player_r: bool = False

    def __init__(
        self,
        *,
        variant_name: str | None = None,
        fix_bonus_bugs: bool | None = None,
        baseline_bps_alpha: float | None = None,
        cal_rate: bool | None = None,
        ast86_spill_scale: float | None = None,
        gk_saves_k1800: bool | None = None,
        gk_pen_saved_k3600: bool | None = None,
        mid_cs_glm: bool | None = None,
        dc_split_k180: bool | None = None,
        dc_within_player_r: bool | None = None,
    ) -> None:
        super().__init__()
        cls = type(self)
        self._variant_name = cls.variant_name if variant_name is None else str(variant_name)
        self._fix_bonus_bugs = cls.fix_bonus_bugs if fix_bonus_bugs is None else bool(fix_bonus_bugs)
        self._baseline_bps_alpha = (
            float(cls.baseline_bps_alpha) if baseline_bps_alpha is None else float(baseline_bps_alpha)
        )
        self._cal_rate = cls.cal_rate if cal_rate is None else bool(cal_rate)
        self._ast86_spill_scale = (
            float(cls.ast86_spill_scale) if ast86_spill_scale is None else float(ast86_spill_scale)
        )
        self._gk_saves_k1800 = cls.gk_saves_k1800 if gk_saves_k1800 is None else bool(gk_saves_k1800)
        self._gk_pen_saved_k3600 = cls.gk_pen_saved_k3600 if gk_pen_saved_k3600 is None else bool(gk_pen_saved_k3600)
        self._mid_cs_glm = cls.mid_cs_glm if mid_cs_glm is None else bool(mid_cs_glm)
        self._dc_split_k180 = cls.dc_split_k180 if dc_split_k180 is None else bool(dc_split_k180)
        self._dc_within_player_r = cls.dc_within_player_r if dc_within_player_r is None else bool(dc_within_player_r)

        self._ext_hist = pd.DataFrame()
        self._pos_res_bps_90: dict[int, float] = {}
        self._player_res_bps_90: dict[int, float] = {}
        self._bps_ridge_models: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        self._ast86_models: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        self._mid_glm_rates: dict[tuple[int, int], float] = {}
        self._mid_club_counts: dict[int, int] = {}
        self._use_arms_for_predict = False

    @property
    def name(self) -> str:
        return self._variant_name

    def fit(self, history_df: pd.DataFrame) -> None:
        super().fit(history_df)
        needed = (
            "player_id",
            "gameweek_id",
            "minutes",
            "goals_scored",
            "assists",
            "clean_sheets",
            "goals_conceded",
            "saves",
            "yellow_cards",
            "red_cards",
            "penalties_saved",
            "penalties_missed",
            "own_goals",
            "bps",
            "expected_goals",
            "expected_assists",
            "defensive_contribution",
            *_BPS_RIDGE_COLS,
            "total_shots",
        )
        if history_df.empty or not {"player_id", "gameweek_id", "minutes"}.issubset(history_df.columns):
            self._ext_hist = pd.DataFrame()
            return
        hist = pd.DataFrame(index=history_df.index)
        for col in needed:
            if col in history_df.columns:
                hist[col] = pd.to_numeric(history_df[col], errors="coerce").fillna(0.0)
            else:
                hist[col] = 0.0
        hist = hist.replace([np.inf, -np.inf], 0.0)
        self._ext_hist = hist.loc[hist["minutes"] > 0.0].reset_index(drop=True)

    def _fit_baseline_bps(self, hist: pd.DataFrame, positions: pd.Series) -> None:
        self._pos_res_bps_90 = {}
        self._player_res_bps_90 = {}
        self._bps_ridge_models = {}
        if hist.empty or int(hist["gameweek_id"].nunique()) < _MIN_TRAIN_GWS:
            return
        if float(hist["bps"].abs().sum()) <= 0.0:
            return
        work = hist.copy()
        work["pos"] = work["player_id"].map(positions)
        work = work.loc[work["pos"].isin((1, 2, 3, 4))].copy()
        if work.empty:
            return
        work["pos"] = work["pos"].astype(int)
        major = (
            3.0
            + np.where(work["minutes"] >= 60.0, 3.0, 0.0)
            + work["goals_scored"] * work["pos"].map(_BPS_GOAL_WEIGHTS)
            + 9.0 * work["assists"]
            + np.where(work["pos"] <= 2, 12.0 * work["clean_sheets"] - 4.0 * work["goals_conceded"], 0.0)
            + 2.0 * work["saves"]
            - 3.0 * work["yellow_cards"]
            - 9.0 * work["red_cards"]
            - 6.0 * work["penalties_missed"]
            + 8.0 * work["penalties_saved"]
            - 6.0 * work["own_goals"]
        )
        work["res_bps"] = work["bps"] - major
        by_pos = work.groupby("pos")[["res_bps", "minutes"]].sum()
        self._pos_res_bps_90 = {
            int(p): float(row["res_bps"]) / max(float(row["minutes"]), 1.0) * 90.0 for p, row in by_pos.iterrows()
        }
        last_gw = work.groupby("player_id")["gameweek_id"].transform("max")
        w = _DECAY ** np.maximum(0.0, last_gw - work["gameweek_id"])
        p_sum = (
            pd.DataFrame({"player_id": work["player_id"], "w_rb": work["res_bps"] * w, "w_m": work["minutes"] * w})
            .groupby("player_id")
            .sum()
        )
        for pid, row in p_sum.iterrows():
            p_id = int(pid)
            pos_id = int(positions.get(p_id, 3))
            prior = self._pos_res_bps_90.get(pos_id, 4.0)
            est = (float(row["w_rb"]) + _BPS_EB_K * prior / 90.0) / (float(row["w_m"]) + _BPS_EB_K) * 90.0
            self._player_res_bps_90[p_id] = float(np.clip(est, *_BPS_RES_CLIP))

        has_adr86 = all(float(work[c].abs().sum()) > 0.0 for c in _BPS_RIDGE_COLS)
        if has_adr86:
            for pos_id in (1, 2, 3, 4):
                sub = work.loc[(work["pos"] == pos_id) & (work["minutes"] >= 30.0)]
                if len(sub) < 60:
                    continue
                x_raw = np.column_stack(
                    [sub[c].to_numpy(dtype=float) / sub["minutes"].to_numpy(dtype=float) * 90.0 for c in _BPS_RIDGE_COLS]
                )
                y_raw = sub["res_bps"].to_numpy(dtype=float) / sub["minutes"].to_numpy(dtype=float) * 90.0
                mu = x_raw.mean(axis=0)
                sd = x_raw.std(axis=0)
                sd = np.where(sd > 1e-9, sd, 1.0)
                z = (x_raw - mu) / sd
                design = np.column_stack([np.ones(len(z)), z])
                wt = np.sqrt(sub["minutes"].to_numpy(dtype=float) / 90.0)
                pen = _BPS_RIDGE_LAM * np.eye(design.shape[1])
                pen[0, 0] = 0.0
                dw = design * wt[:, None]
                beta = np.linalg.solve(dw.T @ design + pen, dw.T @ y_raw)
                self._bps_ridge_models[pos_id] = (beta, mu, sd)

    def _fit_ast86_spillover(self, hist: pd.DataFrame, positions: pd.Series) -> None:
        self._ast86_models = {}
        if hist.empty or int(hist["gameweek_id"].nunique()) < _MIN_TRAIN_GWS:
            return
        if float(hist["total_shots"].abs().sum()) <= 0.0:
            return
        work = hist.loc[hist["minutes"] >= 30.0].copy()
        work["pos"] = work["player_id"].map(positions)
        for pos_id in _OUTFIELD_POS:
            sub = work.loc[work["pos"] == pos_id]
            if len(sub) < 80:
                continue
            mins = sub["minutes"].to_numpy(dtype=float)
            x_raw = np.column_stack([sub[c].to_numpy(dtype=float) / mins * 90.0 for c in _AST_SPILL_COLS])
            y_gap = (sub["assists"] - sub["expected_assists"]).to_numpy(dtype=float) / mins * 90.0
            mu = x_raw.mean(axis=0)
            sd = x_raw.std(axis=0)
            sd = np.where(sd > 1e-9, sd, 1.0)
            z = (x_raw - mu) / sd
            design = np.column_stack([np.ones(len(z)), z])
            wt = np.sqrt(mins / 90.0)
            pen = _AST_SPILL_RIDGE * np.eye(design.shape[1])
            pen[0, 0] = 0.0
            dw = design * wt[:, None]
            beta = np.linalg.solve(dw.T @ design + pen, dw.T @ y_gap)
            self._ast86_models[pos_id] = (beta, mu, sd)

    def _fit_mid_cs_glm_rates(self, features_df: pd.DataFrame, issue: int) -> None:
        self._mid_glm_rates = {}
        self._mid_club_counts = {}
        if features_df.empty:
            return
        hist = _reconstruct_club_history(self._fit_source, issue)
        if hist.empty or hist["gameweek_id"].nunique() < _MIN_TRAIN_GWS:
            return
        roster = features_df[["player_id", "position_id"]].drop_duplicates("player_id")
        positions = roster.set_index("player_id")["position_id"]
        hist["pos"] = hist["player_id"].map(positions)
        mid_hist = hist.loc[hist["pos"].eq(3) & hist["minutes"].gt(0.0)].dropna(subset=["expected_goals_conceded"])
        if len(mid_hist) < _MIN_TRAIN_ROWS:
            return
        chunks: list[pd.DataFrame] = []
        for gw in sorted(mid_hist["gameweek_id"].unique()):
            if gw < 2:
                continue
            prior_all = hist.loc[hist["gameweek_id"].lt(gw)]
            target = mid_hist.loc[mid_hist["gameweek_id"].eq(gw)]
            if prior_all.empty or target.empty:
                continue
            ratings = _fit_club_ratings(prior_all, l2_reg=_MID_DEF_CLUB_L2)
            base_map = _player_xgc_asof(prior_all, positions, target["player_id"].unique())
            base_vals = target["player_id"].map(base_map).fillna(_DEFAULT_LEAGUE_XG).clip(lower=_RATE_FLOOR)
            chunks.append(
                pd.DataFrame(
                    {
                        "minutes": target["minutes"].to_numpy(dtype=float),
                        "y": target["expected_goals_conceded"].clip(lower=0.0).to_numpy(dtype=float),
                        "base_xgc": base_vals.to_numpy(dtype=float),
                        "opp_att": target["opponent_club_id"].astype(int).map(ratings.att).fillna(0.0).to_numpy(dtype=float),
                        "own_def": target["club_id"].astype(int).map(ratings.def_).fillna(0.0).to_numpy(dtype=float),
                        "home": target["was_home"].astype(float).to_numpy(dtype=float),
                    }
                )
            )
        if not chunks:
            return
        train = pd.concat(chunks, ignore_index=True)
        if len(train) < _MIN_TRAIN_ROWS:
            return
        log_base = np.log(train["base_xgc"].to_numpy(dtype=float))
        z_train = np.column_stack(
            [log_base, train["opp_att"].to_numpy(dtype=float), train["own_def"].to_numpy(dtype=float), train["home"].to_numpy(dtype=float)]
        )
        mu = z_train.mean(axis=0)
        sd = z_train.std(axis=0) + 1e-9
        offset = np.log(train["minutes"].to_numpy(dtype=float) / 90.0) + log_base
        beta = _poisson_ridge((z_train - mu) / sd, train["y"].to_numpy(dtype=float), offset, _MID_DEF_RIDGE)

        fx = features_df.loc[features_df["fixture_id"].ge(0) & features_df["position_id"].eq(3)].drop_duplicates(
            ["player_id", "fixture_id"]
        )
        if fx.empty:
            return
        ratings_now = _fit_club_ratings(hist, l2_reg=_MID_DEF_CLUB_L2)
        base_now = _player_xgc_asof(hist, positions, fx["player_id"].unique())
        base_fx = fx["player_id"].map(base_now).fillna(_DEFAULT_LEAGUE_XG).clip(lower=_RATE_FLOOR).to_numpy(dtype=float)
        opp_att_fx = fx["opponent_id"].astype(int).map(ratings_now.att).fillna(0.0).to_numpy(dtype=float)
        own_def_fx = fx["club_id"].astype(int).map(ratings_now.def_).fillna(0.0).to_numpy(dtype=float)
        home_fx = fx["is_home"].astype(bool).to_numpy(dtype=float)
        z_pred = np.column_stack([np.log(base_fx), opp_att_fx, own_def_fx, home_fx])
        mult = np.clip(np.exp(beta[0] + ((z_pred - mu) / sd) @ beta[1:]), *_MULT_CLIP)
        rates = np.clip(base_fx * mult, _OUT_FLOOR, _OUT_CEIL)
        counts = hist.assign(club_id_int=hist["club_id"].astype(int)).groupby("club_id_int")["fixture_id"].nunique()
        self._mid_club_counts = {int(cid): int(cnt) for cid, cnt in counts.items()}
        self._mid_glm_rates = {
            (int(pid), int(fid)): float(rate)
            for pid, fid, rate in zip(fx["player_id"], fx["fixture_id"], rates, strict=True)
        }

    def _apply_feature_overrides(self, features_df: pd.DataFrame, hist: pd.DataFrame, positions: pd.Series) -> pd.DataFrame:
        features = features_df.copy()
        pids = features["player_id"]
        pos_ids = features["position_id"].astype(int)

        if self._gk_saves_k1800 and not hist.empty and "per90_saves" in features.columns:
            new_s, _ = _shrunk_event_rates(hist, positions, "saves", _SAVES_K)
            old_s, _ = _shrunk_event_rates(hist, positions, "saves", _BASE_K)
            if not new_s.empty and not old_s.empty:
                ratio = (new_s / old_s.where(old_s > 1e-9)).fillna(1.0).clip(*_SAVES_RATIO_CLIP)
                gk_mask = pos_ids == _GKP_POS
                mult = pids.loc[gk_mask].map(ratio).fillna(1.0).to_numpy(dtype=float)
                features.loc[gk_mask, "per90_saves"] = (
                    pd.to_numeric(features.loc[gk_mask, "per90_saves"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
                    * mult
                )

        if self._gk_pen_saved_k3600 and not hist.empty and "per90_penalties_saved" in features.columns:
            pen_rates, _ = _shrunk_event_rates(hist, positions, "penalties_saved", _PEN_SAVED_K)
            if not pen_rates.empty:
                gk_mask = pos_ids == _GKP_POS
                mapped = pids.loc[gk_mask].map(pen_rates)
                features.loc[gk_mask, "per90_penalties_saved"] = mapped.fillna(
                    features.loc[gk_mask, "per90_penalties_saved"]
                ).to_numpy(dtype=float)

        if (
            self._dc_split_k180
            and not hist.empty
            and "per90_defensive_contribution" in features.columns
            and float(hist["clearances_blocks_interceptions"].abs().sum()) > 0.0
        ):
            work = hist.copy()
            work["dc_res"] = (work["defensive_contribution"] - work["clearances_blocks_interceptions"]).clip(lower=0.0)
            cbi_new, _ = _shrunk_event_rates(work, positions, "clearances_blocks_interceptions", _CBI_K)
            res_new, _ = _shrunk_event_rates(work, positions, "dc_res", _DC_RES_K)
            old_dc, _ = _shrunk_event_rates(work, positions, "defensive_contribution", _BASE_K)
            if not cbi_new.empty and not res_new.empty and not old_dc.empty:
                new_dc = cbi_new.add(res_new, fill_value=0.0)
                ratio = (new_dc / old_dc.where(old_dc > 1e-9)).fillna(1.0).clip(*_DC_RATIO_CLIP)
                out_mask = pos_ids.isin(_OUTFIELD_POS)
                mult = pids.loc[out_mask].map(ratio).fillna(1.0).to_numpy(dtype=float)
                features.loc[out_mask, "per90_defensive_contribution"] = (
                    pd.to_numeric(features.loc[out_mask, "per90_defensive_contribution"], errors="coerce")
                    .fillna(0.0)
                    .to_numpy(dtype=float)
                    * mult
                )

        if self._cal_rate:
            xg = pd.to_numeric(features.get("per90_xg", 0.0), errors="coerce").fillna(0.0)
            xa = pd.to_numeric(features.get("per90_xa", 0.0), errors="coerce").fillna(0.0)
            sharp = 1.0 + _XG_SHARP_SLOPE * ((xg - _XG_SHARP_FROM) / _XG_SHARP_FROM).clip(lower=0.0, upper=1.0)
            sharp = sharp.where(xg >= _XG_TRIM_BELOW, _XG_TRIM_FACTOR)
            ceiling = ((xg * sharp).clip(lower=0.0) + xa) >= _CEILING_TILT_FROM
            for col in ("xmins_if_start", "xmins_if_sub_in"):
                if col in features.columns:
                    vals = pd.to_numeric(features[col], errors="coerce").fillna(0.0)
                    vals = vals.where(~ceiling, vals / _MINS_TILT).clip(upper=90.0)
                    features[col] = vals
        return features

    def _effective_gk_def_gc_rate(self, row: pd.Series, position: str) -> float:
        raw_champ = _safe_float(row.get("per90_goals_conceded"), 1.2)
        fixture = row.get("fixture_id")
        if position in ("GK", "D") and fixture is not None and not pd.isna(fixture) and self._def_glm_rates:
            glm_rate = self._def_glm_rates.get((int(cast(int, row["player_id"])), int(fixture)))
            raw_champ_val = _safe_float(row.get("per90_goals_conceded"), float("nan"))
            club_id = row.get("club_id")
            opp_id = row.get("opponent_id")
            if (
                glm_rate is not None
                and math.isfinite(glm_rate)
                and glm_rate > 0.0
                and math.isfinite(raw_champ_val)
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
                    blended = math.exp(
                        w_pair * math.log(max(_CHAMP_RATE_FLOOR, glm_rate))
                        + (1.0 - w_pair) * math.log(max(_CHAMP_RATE_FLOOR, raw_champ_val))
                    )
                    return min(_OUT_CEIL, max(_OUT_FLOOR, blended))
        return raw_champ

    def _project_event_components(
        self,
        row: pd.Series,
        position: str,
        expected_minutes: float,
        *,
        clean_sheet_minutes: float,
        p_sixty_mins: float,
    ) -> dict[str, float]:
        if self._use_arms_for_predict and self._cal_rate:
            row = row.copy()
            row["per90_xg"] = _invert_holdchase_xg(_safe_float(row.get("per90_xg"), 0.0))

        fixture = row.get("fixture_id")
        if (
            self._use_arms_for_predict
            and self._mid_cs_glm
            and position == "M"
            and fixture is not None
            and not pd.isna(fixture)
            and self._mid_glm_rates
        ):
            glm_rate = self._mid_glm_rates.get((int(cast(int, row["player_id"])), int(fixture)))
            raw_champ = _safe_float(row.get("per90_goals_conceded"), float("nan"))
            cid_raw = row.get("club_id")
            oid_raw = row.get("opponent_id")
            if (
                glm_rate is not None
                and math.isfinite(glm_rate)
                and glm_rate > 0.0
                and math.isfinite(raw_champ)
                and cid_raw is not None
                and not pd.isna(cid_raw)
                and oid_raw is not None
                and not pd.isna(oid_raw)
            ):
                n_min = min(
                    self._mid_club_counts.get(int(cast(int, cid_raw)), 0),
                    self._mid_club_counts.get(int(cast(int, oid_raw)), 0),
                )
                if n_min > 0:
                    w_pair = n_min / (n_min + _MID_DEF_SUP_K)
                    blended = math.exp(
                        w_pair * math.log(max(_CHAMP_RATE_FLOOR, glm_rate))
                        + (1.0 - w_pair) * math.log(max(_CHAMP_RATE_FLOOR, raw_champ))
                    )
                    row = row.copy()
                    row["per90_goals_conceded"] = min(_OUT_CEIL, max(_OUT_FLOOR, blended))

        components = super()._project_event_components(
            row,
            position,
            expected_minutes,
            clean_sheet_minutes=clean_sheet_minutes,
            p_sixty_mins=p_sixty_mins,
        )

        if not self._use_arms_for_predict:
            return components

        rules_version = native_scoring_row(row)
        pos_id = _POS_CODE_TO_ID.get(position, 3)

        if self._dc_within_player_r and position != "GK":
            def_mult = _effective_defence_multiplier(row)
            defcon_90 = _safe_float(row.get("per90_defensive_contribution"), 0.0)
            lam_dc = max(0.0, defcon_90 * expected_minutes / 90.0 * def_mult)
            thr = 10 if position == "D" else 12
            r_new = 20.0 if position == "D" else 18.0
            prob_dc = _negbin_cdf_complement(thr, lam_dc, r=r_new)
            new_dc_pts = event_points("defensive_contributions", position, prob_dc, rules_version=rules_version)
            old_dc_pts = float(components["xp_defcon"])
            components["projected_points"] += new_dc_pts - old_dc_pts
            components["xp_defcon"] = new_dc_pts
            components["xbps"] += 6.0 * ((new_dc_pts - old_dc_pts) / 2.0)

        opta_assists_qty = float(components["xp_assists"]) / 3.0
        if self._ast86_spill_scale > 0.0 and pos_id in self._ast86_models and expected_minutes > 0.0:
            beta, mu, sd = self._ast86_models[pos_id]
            x_vec = np.array(
                [
                    _safe_float(row.get("per90_shots"), 0.0),
                    _safe_float(row.get("per90_shots_on_target"), 0.0),
                    _safe_float(row.get("per90_fouls_won"), 0.0),
                ],
                dtype=float,
            )
            delta_90 = float(beta[0] + ((x_vec - mu) / sd) @ beta[1:])
            delta_90 = max(0.0, min(_AST_SPILL_MAX_DELTA_PER90, delta_90)) * self._ast86_spill_scale
            delta_ast = delta_90 * expected_minutes / 90.0
            if delta_ast > 0.0:
                old_ast_pts = float(components["xp_assists"])
                new_ast_pts = event_points(
                    "assists", position, opta_assists_qty + delta_ast, rules_version=rules_version
                )
                components["projected_points"] += new_ast_pts - old_ast_pts
                components["xp_assists"] = new_ast_pts

        if self._fix_bonus_bugs or self._baseline_bps_alpha > 0.0 or self._ast86_spill_scale > 0.0:
            components["opta_assists_qty"] = opta_assists_qty
        if self._fix_bonus_bugs:
            def_mult = _effective_defence_multiplier(row)
            saves_90 = _safe_float(row.get("per90_saves"), 0.0)
            gc_90 = self._effective_gk_def_gc_rate(row, position)
            components["true_expected_saves"] = (
                saves_90 * expected_minutes / 90.0 * def_mult if position == "GK" else 0.0
            )
            components["true_gc_lambda"] = (
                max(0.05, gc_90 * def_mult) * expected_minutes / 90.0 if position in ("GK", "D") else 0.0
            )
        if self._baseline_bps_alpha > 0.0:
            pid = int(cast(int, row["player_id"]))
            if pos_id in self._bps_ridge_models:
                beta_b, mu_b, sd_b = self._bps_ridge_models[pos_id]
                x_b = np.array(
                    [
                        _safe_float(row.get("per90_cbi"), 0.0),
                        _safe_float(row.get("per90_recoveries"), 0.0),
                        _safe_float(row.get("per90_key_passes"), 0.0),
                        _safe_float(row.get("per90_shots_on_target"), 0.0),
                        _safe_float(row.get("per90_fouls"), 0.0),
                        _safe_float(row.get("per90_fouls_won"), 0.0),
                    ],
                    dtype=float,
                )
                rb_90 = float(np.clip(beta_b[0] + ((x_b - mu_b) / sd_b) @ beta_b[1:], *_BPS_RES_CLIP))
            else:
                rb_90 = self._player_res_bps_90.get(pid, self._pos_res_bps_90.get(pos_id, 0.0))
            components["baseline_res_bps"] = rb_90 * expected_minutes / 90.0
        return components

    def _allocate_bonus(
        self,
        components: list[dict[str, object]],
        bonus_groups: defaultdict[int, list[int]],
    ) -> None:
        if not self._use_arms_for_predict or (
            not self._fix_bonus_bugs and self._baseline_bps_alpha <= 0.0 and self._ast86_spill_scale <= 0.0
        ):
            super()._allocate_bonus(components, bonus_groups)
            return

        for component in components:
            fixture_id = component["fixture_id"]
            if fixture_id is None or int(fixture_id) < 0:  # type: ignore[arg-type]
                continue
            pid = int(component["player_id"])  # type: ignore[arg-type]
            pos = self._pos_by_pid.get(pid, 3)
            p_start = float(component.get("p_start", 0.0))  # type: ignore[arg-type]
            p_sub = float(component.get("p_sub_in", 0.0))  # type: ignore[arg-type]
            p60_s = float(component.get("p_60_if_start", 0.0))  # type: ignore[arg-type]
            p60_sub = float(component.get("p_60_if_sub_in", 0.0))  # type: ignore[arg-type]
            proj_mins = float(component.get("projected_minutes", 0.0))  # type: ignore[arg-type]

            p_app = p_start + p_sub
            p_60 = p_start * p60_s + p_sub * p60_sub
            g_i = float(component.get("xp_goals", 0.0)) / _PTS_GOAL_WEIGHTS.get(pos, 5.0)  # type: ignore[arg-type]
            a_i = (
                float(component.get("opta_assists_qty", float(component.get("xp_assists", 0.0)) / 3.0))  # type: ignore[arg-type]
                if (self._fix_bonus_bugs or self._ast86_spill_scale > 0.0)
                else float(component.get("xp_assists", 0.0)) / 3.0  # type: ignore[arg-type]
            )
            cs_i = float(component.get("xp_clean_sheet", 0.0)) / 4.0 if pos <= 2 else 0.0  # type: ignore[arg-type]
            dc_i = float(component.get("xp_defcon", 0.0)) / 2.0  # type: ignore[arg-type]
            sv_i = (
                float(component.get("true_expected_saves", float(component.get("xp_saves", 0.0)) * 3.0))  # type: ignore[arg-type]
                if self._fix_bonus_bugs
                else float(component.get("xp_saves", 0.0)) * 3.0  # type: ignore[arg-type]
            )

            if pos <= 2:
                if self._fix_bonus_bugs and "true_gc_lambda" in component:
                    lambda_gc = float(component["true_gc_lambda"])  # type: ignore[arg-type]
                else:
                    cs_ratio = min(0.90, max(0.05, cs_i / max(1e-4, p_60)))
                    lambda_gc = -math.log(cs_ratio) * (proj_mins / 90.0)
                def_bps = 12.0 * cs_i - 4.0 * lambda_gc
            else:
                def_bps = 0.0

            alpha = self._baseline_bps_alpha
            if alpha > 0.0:
                res_bps_exp = float(component.get("baseline_res_bps", 0.0))  # type: ignore[arg-type]
                non_major_bps = alpha * res_bps_exp + (1.0 - alpha) * 6.0 * dc_i
            else:
                non_major_bps = 6.0 * dc_i

            misc_card_pen_og = (
                3.0 * float(component.get("xp_yellow_cards", 0.0))  # type: ignore[arg-type]
                + 3.0 * float(component.get("xp_red_cards", 0.0))  # type: ignore[arg-type]
                + 3.0 * float(component.get("xp_penalties_missed", 0.0))  # type: ignore[arg-type]
                + 1.6 * float(component.get("xp_penalties_saved", 0.0))  # type: ignore[arg-type]
                + 3.0 * float(component.get("xp_own_goals", 0.0))  # type: ignore[arg-type]
            )

            component["xbps"] = (
                3.0 * p_app
                + 3.0 * p_60
                + _BPS_GOAL_WEIGHTS.get(pos, 18.0) * g_i
                + 9.0 * a_i
                + def_bps
                + non_major_bps
                + 2.0 * sv_i
                + misc_card_pen_og
            )

        super(Bundle310All3Model, self)._allocate_bonus(components, bonus_groups)

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        if features_df.empty:
            return super().predict(features_df, horizon)
        use_arms = not _validate_oracle_state_columns(features_df)
        self._use_arms_for_predict = use_arms
        issue = resolve_asof_target_gw(features_df, self._raw_history)
        work_df = features_df
        try:
            if use_arms:
                positions = _position_map(features_df)
                hist = (
                    self._ext_hist.loc[self._ext_hist["gameweek_id"] < int(issue)]
                    if not self._ext_hist.empty
                    else self._ext_hist
                )
                if self._baseline_bps_alpha > 0.0:
                    self._fit_baseline_bps(hist, positions)
                if self._ast86_spill_scale > 0.0:
                    self._fit_ast86_spillover(hist, positions)
                if self._mid_cs_glm:
                    self._fit_mid_cs_glm_rates(features_df, issue)
                if self._gk_saves_k1800 or self._gk_pen_saved_k3600 or self._dc_split_k180 or self._cal_rate:
                    work_df = self._apply_feature_overrides(features_df, hist, positions)
            return super().predict(work_df, horizon)
        finally:
            self._use_arms_for_predict = False
            self._pos_res_bps_90 = {}
            self._player_res_bps_90 = {}
            self._bps_ridge_models = {}
            self._ast86_models = {}
            self._mid_glm_rates = {}
            self._mid_club_counts = {}


class Arm1BonusBugfix(MidseasonBundleModel):
    variant_name = "arm1_bonus_bugfix"
    fix_bonus_bugs = True


class Arm1BonusAdr86A30(MidseasonBundleModel):
    variant_name = "arm1_bonus_adr86_a30"
    fix_bonus_bugs = True
    baseline_bps_alpha = 0.30


class Arm1BonusAdr86A45(MidseasonBundleModel):
    variant_name = "arm1_bonus_adr86_a45"
    fix_bonus_bugs = True
    baseline_bps_alpha = 0.45


class Arm2CalRate(MidseasonBundleModel):
    variant_name = "arm2_cal_rate"
    cal_rate = True


class Arm2Ast86HalfOnly(MidseasonBundleModel):
    variant_name = "arm2_ast86_half_only"
    ast86_spill_scale = 0.5


class Arm2CalRateAst86Half(MidseasonBundleModel):
    variant_name = "arm2_cal_rate_ast86_half"
    cal_rate = True
    ast86_spill_scale = 0.5


class Arm2CalRateAst86Full(MidseasonBundleModel):
    variant_name = "arm2_cal_rate_ast86_full"
    cal_rate = True
    ast86_spill_scale = 1.0


class Arm3GkSavesK1800(MidseasonBundleModel):
    variant_name = "arm3_gk_saves_k1800"
    gk_saves_k1800 = True


class Arm3MidCsGlmOnly(MidseasonBundleModel):
    variant_name = "arm3_mid_cs_glm_only"
    mid_cs_glm = True


class Arm3GkSavesPenMidcs(MidseasonBundleModel):
    variant_name = "arm3_gk_saves_pen_midcs"
    gk_saves_k1800 = True
    gk_pen_saved_k3600 = True
    mid_cs_glm = True


class Arm4DcSplitK180(MidseasonBundleModel):
    variant_name = "arm4_dc_split_k180"
    dc_split_k180 = True


class Arm4DcSplitK180R20(MidseasonBundleModel):
    variant_name = "arm4_dc_split_k180_r20"
    dc_split_k180 = True
    dc_within_player_r = True


PROTOTYPES: dict[str, type[MidseasonBundleModel]] = {
    "arm1_bonus_bugfix": Arm1BonusBugfix,
    "arm1_bonus_adr86_a30": Arm1BonusAdr86A30,
    "arm1_bonus_adr86_a45": Arm1BonusAdr86A45,
    "arm2_cal_rate": Arm2CalRate,
    "arm2_ast86_half_only": Arm2Ast86HalfOnly,
    "arm2_cal_rate_ast86_half": Arm2CalRateAst86Half,
    "arm2_cal_rate_ast86_full": Arm2CalRateAst86Full,
    "arm3_gk_saves_k1800": Arm3GkSavesK1800,
    "arm3_mid_cs_glm_only": Arm3MidCsGlmOnly,
    "arm3_gk_saves_pen_midcs": Arm3GkSavesPenMidcs,
    "arm4_dc_split_k180": Arm4DcSplitK180,
    "arm4_dc_split_k180_r20": Arm4DcSplitK180R20,
}

FEATURES: dict[str, tuple[str, ...]] = {name: _BASE_FEATURES for name in PROTOTYPES}

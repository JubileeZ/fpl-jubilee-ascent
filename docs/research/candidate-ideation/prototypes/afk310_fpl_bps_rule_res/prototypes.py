"""L1-03 prototypes: Official FPL BPS event rules + causal EB non-event residual BPS."""

from __future__ import annotations

from collections import defaultdict
import math

import numpy as np
import pandas as pd

from models.base import resolve_asof_target_gw
from models.bundle_292_minutes_goals import Bundle292MinutesGoalsModel

_DECAY = 0.95
_BPS_GOAL_WEIGHTS: dict[int, float] = {1: 12.0, 2: 12.0, 3: 18.0, 4: 24.0}
_PTS_GOAL_WEIGHTS: dict[int, float] = {1: 10.0, 2: 6.0, 3: 5.0, 4: 4.0}
_HIST_BPS_COLS = (
    "player_id",
    "gameweek_id",
    "minutes",
    "bps",
    "goals_scored",
    "assists",
    "clean_sheets",
    "goals_conceded",
    "saves",
    "yellow_cards",
    "red_cards",
    "penalties_missed",
    "penalties_saved",
    "own_goals",
    "defensive_contribution",
)


class _FplBpsRuleResModel(Bundle292MinutesGoalsModel):
    """Bundle292 with FPL BPS event rules and causal EB non-event residual BPS."""

    variant_name: str = ""
    alpha: float = 0.0
    k: float = 900.0
    centered: bool = False

    def __init__(self) -> None:
        super().__init__()
        self.alpha = float(type(self).alpha)
        self.k = float(type(self).k)
        self.centered = bool(type(self).centered)
        self._bps_hist = pd.DataFrame()
        self._pos_by_pid: dict[int, int] = {}
        self._res_bps_delta: dict[int, float] = {}

    @property
    def name(self) -> str:
        return self.variant_name

    def fit(self, history_df: pd.DataFrame) -> None:
        super().fit(history_df)
        if history_df.empty or not set(_HIST_BPS_COLS).issubset(history_df.columns):
            self._bps_hist = pd.DataFrame()
            return
        hist = history_df.loc[:, list(_HIST_BPS_COLS)].apply(pd.to_numeric, errors="coerce")
        valid = hist["player_id"].notna() & hist["gameweek_id"].notna() & hist["minutes"].gt(0.0)
        self._bps_hist = hist.loc[valid].fillna(0.0).copy()

    def _fit_residual_bps(self, features_df: pd.DataFrame, issue: int) -> None:
        self._res_bps_delta = {}
        roster = features_df[["player_id", "position_id"]].drop_duplicates("player_id")
        self._pos_by_pid = {
            int(pid): int(pos) if pd.notna(pos) else 3
            for pid, pos in zip(roster["player_id"], roster["position_id"], strict=True)
        }
        if self.alpha <= 0.0 or self._bps_hist.empty:
            return

        prior = self._bps_hist.loc[self._bps_hist["gameweek_id"].lt(int(issue))]
        if prior.empty:
            return

        pids = prior["player_id"].to_numpy(dtype=np.int64)
        gws = prior["gameweek_id"].to_numpy(dtype=float)
        mins = prior["minutes"].to_numpy(dtype=float)
        bps = prior["bps"].to_numpy(dtype=float)
        goals = prior["goals_scored"].to_numpy(dtype=float)
        assists = prior["assists"].to_numpy(dtype=float)
        cs = prior["clean_sheets"].to_numpy(dtype=float)
        gc = prior["goals_conceded"].to_numpy(dtype=float)
        saves = prior["saves"].to_numpy(dtype=float)
        yc = prior["yellow_cards"].to_numpy(dtype=float)
        rc = prior["red_cards"].to_numpy(dtype=float)
        pm = prior["penalties_missed"].to_numpy(dtype=float)
        ps = prior["penalties_saved"].to_numpy(dtype=float)
        og = prior["own_goals"].to_numpy(dtype=float)
        dc = prior["defensive_contribution"].to_numpy(dtype=float)

        pos_arr = pd.Series(pids).map(self._pos_by_pid).fillna(3).to_numpy(dtype=int)
        goal_w = np.where(pos_arr == 4, 24.0, np.where(pos_arr == 3, 18.0, 12.0))
        is_gk_def = np.isin(pos_arr, (1, 2)).astype(float)
        dc_thresh = np.where(pos_arr == 2, 10.0, 12.0)
        dc_hit = np.where(pos_arr != 1, (dc >= dc_thresh).astype(float), 0.0)

        ev_bps = (
            3.0
            + 3.0 * (mins >= 60.0).astype(float)
            + goal_w * goals
            + 9.0 * assists
            + is_gk_def * (12.0 * cs - 4.0 * gc)
            + 6.0 * dc_hit
            + 2.0 * saves
            - 3.0 * yc
            - 9.0 * rc
            - 6.0 * pm
            + 8.0 * ps
            - 6.0 * og
        )
        res_bps = bps - ev_bps
        weights = _DECAY ** np.maximum(0.0, float(issue - 1) - gws)
        w_res = weights * res_bps
        w_mins = weights * mins

        pos_mean_r: dict[int, float] = {}
        for pos in (1, 2, 3, 4):
            pmask = pos_arr == pos
            denom = float(np.sum(w_mins[pmask]))
            pos_mean_r[pos] = float(np.sum(w_res[pmask]) / denom * 90.0) if denom > 0.0 else 0.0

        order = np.argsort(pids, kind="mergesort")
        s_pids = pids[order]
        s_wres = w_res[order]
        s_wmins = w_mins[order]
        uniq_pids, starts = np.unique(s_pids, return_index=True)
        sum_wres = np.add.reduceat(s_wres, starts)
        sum_wmins = np.add.reduceat(s_wmins, starts)

        k_val = max(1e-6, float(self.k))
        for pid, p_res, p_mins in zip(uniq_pids, sum_wres, sum_wmins, strict=True):
            pid_int = int(pid)
            pos = self._pos_by_pid.get(pid_int, 3)
            r_bar = pos_mean_r.get(pos, 0.0)
            r_hat = (float(p_res) + k_val * (r_bar / 90.0)) / (float(p_mins) + k_val) * 90.0
            self._res_bps_delta[pid_int] = (r_hat - r_bar) if self.centered else r_hat

        if not self.centered:
            for pid_int, pos in self._pos_by_pid.items():
                if pid_int not in self._res_bps_delta:
                    self._res_bps_delta[pid_int] = pos_mean_r.get(pos, 0.0)

    def _allocate_bonus(self, components: list[dict[str, object]], bonus_groups: defaultdict[int, list[int]]) -> None:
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
            g_i = float(component.get("xp_goals", 0.0)) / _PTS_GOAL_WEIGHTS[pos]  # type: ignore[arg-type]
            a_i = float(component.get("xp_assists", 0.0)) / 3.0  # type: ignore[arg-type]
            cs_i = float(component.get("xp_clean_sheet", 0.0)) / 4.0 if pos <= 2 else 0.0  # type: ignore[arg-type]
            dc_i = float(component.get("xp_defcon", 0.0)) / 2.0  # type: ignore[arg-type]
            sv_i = float(component.get("xp_saves", 0.0)) * 3.0  # type: ignore[arg-type]

            if pos <= 2:
                cs_ratio = min(0.90, max(0.05, cs_i / max(1e-4, p_60)))
                lambda_gc = -math.log(cs_ratio) * (proj_mins / 90.0)
                def_bps = 12.0 * cs_i - 4.0 * lambda_gc
            else:
                def_bps = 0.0

            misc_card_pen_og = (
                3.0 * float(component.get("xp_yellow_cards", 0.0))  # type: ignore[arg-type]
                + 3.0 * float(component.get("xp_red_cards", 0.0))  # type: ignore[arg-type]
                + 3.0 * float(component.get("xp_penalties_missed", 0.0))  # type: ignore[arg-type]
                + 1.6 * float(component.get("xp_penalties_saved", 0.0))  # type: ignore[arg-type]
                + 3.0 * float(component.get("xp_own_goals", 0.0))  # type: ignore[arg-type]
            )

            xbps_rule = (
                3.0 * p_app
                + 3.0 * p_60
                + _BPS_GOAL_WEIGHTS[pos] * g_i
                + 9.0 * a_i
                + def_bps
                + 6.0 * dc_i
                + 2.0 * sv_i
                + misc_card_pen_og
            )
            delta_r = self._res_bps_delta.get(pid, 0.0) if self.alpha > 0.0 else 0.0
            component["xbps"] = xbps_rule + self.alpha * delta_r * (proj_mins / 90.0)

        super()._allocate_bonus(components, bonus_groups)

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        if features_df.empty:
            return super().predict(features_df, horizon)
        issue = resolve_asof_target_gw(features_df, self._raw_history)
        self._fit_residual_bps(features_df, issue)
        try:
            return super().predict(features_df, horizon)
        finally:
            self._pos_by_pid = {}
            self._res_bps_delta = {}


def _make_variant(name: str, alpha: float, k: float, centered: bool) -> type[_FplBpsRuleResModel]:
    return type(
        name,
        (_FplBpsRuleResModel,),
        {"variant_name": name, "alpha": float(alpha), "k": float(k), "centered": bool(centered)},
    )


_GRID = (
    ("bps_rule_pure", 0.00, 0.0, False),
    ("bps_rule_cres_a25", 0.25, 900.0, True),
    ("bps_rule_res_k1200", 1.00, 1200.0, False),
)

_MANIFEST = (
    "features.player_id",
    "features.position_id",
    "features.fixture_id",
    "features.gameweek_id",
    "features.p_start",
    "features.p_sub_in",
    "features.p_60_if_start",
    "features.p_60_if_sub_in",
    "history.player_id",
    "history.gameweek_id",
    "history.minutes",
    "history.bps",
    "history.goals_scored",
    "history.assists",
    "history.clean_sheets",
    "history.goals_conceded",
    "history.saves",
    "history.yellow_cards",
    "history.red_cards",
    "history.penalties_missed",
    "history.penalties_saved",
    "history.own_goals",
    "history.defensive_contribution",
    "local.xbps",
)

PROTOTYPES = {name: _make_variant(name, alpha, k, centered) for name, alpha, k, centered in _GRID}
FEATURES = {name: _MANIFEST for name, _, _, _ in _GRID}
COMPONENTS = {name: "xp_bonus" for name, _, _, _ in _GRID}

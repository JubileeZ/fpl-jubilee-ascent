"""L1-01 prototypes: Availability-gated causal non-start cameo Empirical Bayes."""

from __future__ import annotations

import math
from typing import cast

import numpy as np
import pandas as pd

from models.base import resolve_asof_target_gw
from models.bundle_292_minutes_goals import Bundle292MinutesGoalsModel
from models.participation_state_hybrid import _validate_oracle_state_columns

_COLD_POS_PRIOR: dict[int, float] = {1: 0.01, 2: 0.14, 3: 0.28, 4: 0.28}
_MIN_POS_NONSTART_ROWS = 20
_EPS = 1e-6


class _NonStartCameoEbModel(Bundle292MinutesGoalsModel):
    """Bundle292 with causal availability-gated EB P(sub_in | S=0) keeping p_start invariant."""

    variant_name: str = ""
    decay: float = 0.88
    k: float = 3.0

    def __init__(self) -> None:
        super().__init__()
        self.decay = float(type(self).decay)
        self.k = float(type(self).k)
        self._apply_cameo_eb: bool = False
        self._nonstart_stats: dict[int, tuple[float, float]] = {}
        self._pos_nonstart_prior: dict[int, float] = dict(_COLD_POS_PRIOR)

    @property
    def name(self) -> str:
        return self.variant_name

    def _fit_nonstart_stats(self, features_df: pd.DataFrame, issue: int) -> None:
        self._nonstart_stats = {}
        self._pos_nonstart_prior = dict(_COLD_POS_PRIOR)
        if features_df.empty or _validate_oracle_state_columns(features_df):
            self._apply_cameo_eb = False
            return

        self._apply_cameo_eb = True
        required_hist = {"player_id", "gameweek_id", "starts", "minutes"}
        if self._raw_history.empty or not required_hist.issubset(self._raw_history.columns):
            return

        cols = ["player_id", "gameweek_id", "starts", "minutes"]
        if "fixture_id" in self._raw_history.columns:
            cols.append("fixture_id")
        hist = self._raw_history.loc[:, cols].apply(pd.to_numeric, errors="coerce")
        valid = (
            hist["player_id"].notna()
            & hist["gameweek_id"].notna()
            & hist["gameweek_id"].lt(int(issue))
            & hist["starts"].notna()
            & hist["starts"].eq(0.0)
        )
        ns = hist.loc[valid].copy()
        if ns.empty:
            return
        if "fixture_id" in ns.columns:
            ns = ns.sort_values(["player_id", "gameweek_id", "fixture_id"], kind="stable")
            ns = ns.drop_duplicates(subset=["player_id", "fixture_id"], keep="last")

        pids = ns["player_id"].to_numpy(dtype=np.int64)
        gws = ns["gameweek_id"].to_numpy(dtype=float)
        mins = ns["minutes"].fillna(0.0).clip(lower=0.0).to_numpy(dtype=float)
        weights = self.decay ** np.maximum(0.0, float(issue - 1) - gws)
        cameo = (mins > 0.0).astype(float)
        w_cameo = weights * cameo

        order = np.argsort(pids, kind="mergesort")
        sorted_pids = pids[order]
        sorted_w = weights[order]
        sorted_wc = w_cameo[order]
        uniq_pids, starts_idx = np.unique(sorted_pids, return_index=True)
        sum_w = np.add.reduceat(sorted_w, starts_idx)
        sum_wc = np.add.reduceat(sorted_wc, starts_idx)
        self._nonstart_stats = {
            int(pid): (float(w_ns), float(w_sub))
            for pid, w_ns, w_sub in zip(uniq_pids, sum_w, sum_wc, strict=True)
        }

        roster = features_df[["player_id", "position_id"]].drop_duplicates("player_id")
        pos_map = roster.set_index("player_id")["position_id"]
        mapped_pos = pd.Series(pids).map(pos_map).to_numpy(dtype=float)
        for pos in (1, 2, 3, 4):
            pos_mask = mapped_pos == float(pos)
            if int(pos_mask.sum()) >= _MIN_POS_NONSTART_ROWS:
                denom = float(weights[pos_mask].sum())
                if denom > 0.0:
                    self._pos_nonstart_prior[pos] = float(w_cameo[pos_mask].sum() / denom)

    def _state_probabilities(self, row: pd.Series) -> tuple[float, float, float]:
        p_dnp_c, p_start_c, p_sub_c = super()._state_probabilities(row)
        if not self._apply_cameo_eb:
            return p_dnp_c, p_start_c, p_sub_c
        if (p_start_c + p_sub_c) <= _EPS:
            return p_dnp_c, p_start_c, p_sub_c

        cap = cast(float | None, row.get("xmins_cap"))
        if cap is not None and pd.notna(cap) and float(cap) <= 0.0:
            return p_dnp_c, p_start_c, p_sub_c

        chance = cast(float | None, row.get("chance_of_playing"))
        avail_scale = 1.0
        if chance is not None and pd.notna(chance):
            chance_val = float(chance)
            if not math.isfinite(chance_val) or chance_val <= 0.0:
                return p_dnp_c, p_start_c, p_sub_c
            if chance_val < 100.0:
                avail_scale = min(1.0, max(0.0, chance_val / 100.0))

        rem = max(0.0, 1.0 - p_start_c)
        p_i_champ = min(1.0, max(0.0, p_sub_c / rem)) if rem > _EPS else 0.0
        raw_pos = cast(int | float | None, row.get("position_id"))
        pos = int(raw_pos) if raw_pos is not None and pd.notna(raw_pos) else 3
        p_pos = self._pos_nonstart_prior.get(pos, _COLD_POS_PRIOR.get(pos, 0.28))
        p_0 = 0.5 * p_i_champ + 0.5 * p_pos
        w_ns, w_sub = self._nonstart_stats.get(int(cast(int, row["player_id"])), (0.0, 0.0))
        p_cond = min(1.0, max(0.0, ((w_sub + self.k * p_0) / (w_ns + self.k)) * avail_scale))
        p_sub_new = rem * p_cond
        p_dnp_new = max(0.0, rem - p_sub_new)
        return p_dnp_new, p_start_c, p_sub_new

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        if features_df.empty:
            return super().predict(features_df, horizon)
        issue = resolve_asof_target_gw(features_df, self._raw_history)
        self._fit_nonstart_stats(features_df, issue)
        try:
            return super().predict(features_df, horizon)
        finally:
            self._apply_cameo_eb = False
            self._nonstart_stats = {}
            self._pos_nonstart_prior = dict(_COLD_POS_PRIOR)


def _make_variant(name: str, decay: float, k: float) -> type[_NonStartCameoEbModel]:
    return type(
        name,
        (_NonStartCameoEbModel,),
        {"variant_name": name, "decay": float(decay), "k": float(k)},
    )


_GRID = (
    ("ns_cameo_d85_k2", 0.85, 2.0),
    ("ns_cameo_d88_k3", 0.88, 3.0),
    ("ns_cameo_d90_k4", 0.90, 4.0),
)

_MANIFEST = (
    "features.player_id",
    "features.position_id",
    "features.gameweek_id",
    "features.fixture_id",
    "features.p_dnp",
    "features.p_start",
    "features.p_sub_in",
    "features.p_dnp_prior",
    "features.p_start_prior",
    "features.p_sub_in_prior",
    "features.chance_of_playing",
    "features.xmins_cap",
    "history.player_id",
    "history.gameweek_id",
    "history.starts",
    "history.minutes",
)

PROTOTYPES = {name: _make_variant(name, decay, k) for name, decay, k in _GRID}
FEATURES = {name: _MANIFEST for name, _, _ in _GRID}
COMPONENTS = {name: "xp_minutes" for name, _, _ in _GRID}

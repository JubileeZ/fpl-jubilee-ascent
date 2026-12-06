"""L1-02 prototypes: Exposure-normalized positional two-part xG calibration."""

from __future__ import annotations

import math
from typing import NamedTuple, cast

import numpy as np
import pandas as pd

from models.bundle_292_minutes_goals import Bundle292MinutesGoalsModel

_OUTFIELD = (2, 3, 4)
_BANDS = (0, 1, 2)
_DECAY = 0.95
_BAND0_ALPHA = 0.06


class _NormXgEstimate(NamedTuple):
    band_p0: tuple[float, float, float]
    band_rate: tuple[float, float, float]
    single_mean_xg_per90: float

    def fixture_xg(self, minutes: float) -> tuple[float, float]:
        duration = min(max(float(minutes), 0.0), 90.0)
        if duration <= 0.0:
            return 0.0, 0.0
        exposure = duration / 90.0
        band = sum(duration > edge for edge in (30.0, 60.0))
        g_b = -math.expm1(-_BAND0_ALPHA * duration) if band == 0 else exposure
        two_part = self.band_p0[band] * self.band_rate[band] * g_b
        return two_part, self.single_mean_xg_per90 * exposure


def _fit_norm_position(
    pids: np.ndarray,
    durations: np.ndarray,
    xg: np.ndarray,
    weights: np.ndarray,
    k: float,
) -> dict[int, _NormXgEstimate]:
    total_weighted_exp = float(np.sum(weights * (durations / 90.0)))
    if total_weighted_exp <= 0.0:
        return {}

    bands = (durations > 30.0).astype(int) + (durations > 60.0).astype(int)
    g_vals = np.where(bands == 0, -np.expm1(-_BAND0_ALPHA * durations), durations / 90.0)
    pos_mask = xg > 0.0
    if not pos_mask.any():
        return {}

    w_pos_flag = weights * pos_mask.astype(float)
    w_xg = weights * xg
    w_g = weights * g_vals
    w_exp = weights * (durations / 90.0)

    total_w = float(np.sum(weights))
    pooled_p0 = float(np.sum(w_pos_flag) / total_w) if total_w > 0.0 else 0.0
    total_pos_wg = float(np.sum(w_g[pos_mask]))
    pooled_rate = float(np.sum(w_xg[pos_mask]) / total_pos_wg) if total_pos_wg > 0.0 else 0.0
    prior_single_rate = float(np.sum(w_xg) / total_weighted_exp)

    prior_p0_b = [pooled_p0] * 3
    prior_rate_b = [pooled_rate] * 3
    for band in _BANDS:
        b_mask = bands == band
        b_w = float(np.sum(weights[b_mask]))
        if b_w > 0.0:
            prior_p0_b[band] = float(np.sum(w_pos_flag[b_mask]) / b_w)
        bp_mask = b_mask & pos_mask
        bp_wg = float(np.sum(w_g[bp_mask]))
        if bp_wg > 0.0:
            prior_rate_b[band] = float(np.sum(w_xg[bp_mask]) / bp_wg)

    estimates: dict[int, _NormXgEstimate] = {}
    order = np.argsort(pids, kind="mergesort")
    s_pids = pids[order]
    s_bands = bands[order]
    s_pos = pos_mask[order]
    s_w = weights[order]
    s_w_pos = w_pos_flag[order]
    s_w_xg = w_xg[order]
    s_w_g = w_g[order]
    s_w_exp = w_exp[order]

    uniq_pids, starts = np.unique(s_pids, return_index=True)
    ends = np.append(starts[1:], len(s_pids))
    for pid, start, end in zip(uniq_pids, starts, ends, strict=True):
        p_bands = s_bands[start:end]
        p_pos = s_pos[start:end]
        p_w = s_w[start:end]
        p_w_pos = s_w_pos[start:end]
        p_w_xg = s_w_xg[start:end]
        p_w_g = s_w_g[start:end]
        p_w_exp = s_w_exp[start:end]

        band_p0: list[float] = []
        band_rate: list[float] = []
        for band in _BANDS:
            bm = p_bands == band
            bw_sum = float(np.sum(p_w[bm]))
            bw_pos = float(np.sum(p_w_pos[bm]))
            p0_val = (bw_pos + k * prior_p0_b[band]) / (bw_sum + k)
            band_p0.append(p0_val)

            bpm = bm & p_pos
            bw_xg = float(np.sum(p_w_xg[bpm]))
            bw_g = float(np.sum(p_w_g[bpm]))
            rate_val = (bw_xg + k * prior_rate_b[band]) / (bw_g + k)
            band_rate.append(rate_val)

        single_mean = float((np.sum(p_w_xg) + k * prior_single_rate) / (np.sum(p_w_exp) + k))
        estimates[int(pid)] = _NormXgEstimate(
            (band_p0[0], band_p0[1], band_p0[2]),
            (band_rate[0], band_rate[1], band_rate[2]),
            single_mean,
        )
    return estimates


class _Ext38NormPosXgModel(Bundle292MinutesGoalsModel):
    """Bundle292 with exposure-normalized positional two-part xG calibration."""

    variant_name: str = ""
    k_def: float = 16.0
    k_mid: float = 8.0
    k_fwd: float = 8.0

    def __init__(self) -> None:
        super().__init__()
        self.k_def = float(type(self).k_def)
        self.k_mid = float(type(self).k_mid)
        self.k_fwd = float(type(self).k_fwd)

    @property
    def name(self) -> str:
        return self.variant_name

    def _fit_fixture_xg(self, features_df: pd.DataFrame, issue: int) -> None:
        self._estimates = {}
        roster = cast(pd.DataFrame, features_df[["player_id", "position_id"]].drop_duplicates())
        if roster["player_id"].duplicated().any():
            raise ValueError("EXT-38 norm requires one issue-time position per player")
        if self._two_part_history.empty:
            return

        prior = self._two_part_history.loc[self._two_part_history["gameweek_id"].lt(issue)]
        if prior.empty:
            return

        pos_series = prior["player_id"].map(roster.set_index("player_id")["position_id"])
        outfield_mask = pos_series.isin(_OUTFIELD).to_numpy(dtype=bool)
        if not outfield_mask.any():
            return

        pids = prior["player_id"].to_numpy(dtype=np.int64)[outfield_mask]
        gws = prior["gameweek_id"].to_numpy(dtype=float)[outfield_mask]
        durations = np.minimum(prior["minutes"].to_numpy(dtype=float)[outfield_mask], 90.0)
        xg = prior["expected_goals"].to_numpy(dtype=float)[outfield_mask]
        pos_arr = pos_series.to_numpy(dtype=float)[outfield_mask]
        weights = _DECAY ** np.maximum(0.0, float(issue - 1) - gws)

        k_by_pos = {2: self.k_def, 3: self.k_mid, 4: self.k_fwd}
        for pos, k_val in k_by_pos.items():
            pmask = pos_arr == float(pos)
            if pmask.any():
                fitted = _fit_norm_position(
                    pids[pmask],
                    durations[pmask],
                    xg[pmask],
                    weights[pmask],
                    k_val,
                )
                self._estimates.update(fitted)  # type: ignore[arg-type]


def _make_variant(name: str, k_def: float, k_mid: float, k_fwd: float) -> type[_Ext38NormPosXgModel]:
    return type(
        name,
        (_Ext38NormPosXgModel,),
        {"variant_name": name, "k_def": float(k_def), "k_mid": float(k_mid), "k_fwd": float(k_fwd)},
    )


_GRID = (
    ("ext38_norm_k16_8_8", 16.0, 8.0, 8.0),
    ("ext38_norm_k16_10_12", 16.0, 10.0, 12.0),
    ("ext38_norm_k16_12_16", 16.0, 12.0, 16.0),
)

_MANIFEST = (
    "features.player_id",
    "features.position_id",
    "features.gameweek_id",
    "features.fixture_id",
    "features.per90_xg",
    "features.p_start",
    "features.p_sub_in",
    "features.xmins_if_start",
    "features.xmins_if_sub_in",
    "history.player_id",
    "history.gameweek_id",
    "history.minutes",
    "history.expected_goals",
)

PROTOTYPES = {name: _make_variant(name, kd, km, kf) for name, kd, km, kf in _GRID}
FEATURES = {name: _MANIFEST for name, _, _, _ in _GRID}
COMPONENTS = {name: "xp_goals" for name, _, _, _ in _GRID}

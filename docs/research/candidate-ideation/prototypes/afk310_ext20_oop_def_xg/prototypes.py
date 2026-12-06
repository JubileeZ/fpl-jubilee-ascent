"""L1-05 prototypes: Threat-adaptive OOP defender xG shrinkage on Bundle292."""

from __future__ import annotations

import numpy as np
import pandas as pd

from models.base import resolve_asof_target_gw
from models.bundle_292_minutes_goals import Bundle292MinutesGoalsModel
from models.def_xg_shrink_challenger import (
    _BASE_K,
    _DECAY,
    _MIDFIELDER,
    _POSITION_K,
    _RATIO_CLIP,
    DefXgShrinkChallengerModel,
    shrunk_xg_rates,
)
from models.learned_start_challenger import learned_start_probabilities, target_start_probabilities
from models.participation_state_hybrid import _validate_oracle_state_columns

_THREAT_HIST_COLS = ("player_id", "gameweek_id", "minutes", "expected_goals", "threat")
_BUNDLE_START_DECAY = 0.70


class _ThreatAdaptiveOopDefBundle292Model(Bundle292MinutesGoalsModel):
    """Bundle292 replacing uniform DEF K=2400 with threat-adaptive OOP defender xG shrinkage."""

    variant_name: str = ""
    tau_threat: float = 15.0
    k_oop: float = 1200.0
    gamma_oop: float = 0.20

    def __init__(self) -> None:
        super().__init__()
        self.tau_threat = float(type(self).tau_threat)
        self.k_oop = float(type(self).k_oop)
        self.gamma_oop = float(type(self).gamma_oop)
        self._threat_hist = pd.DataFrame(columns=list(_THREAT_HIST_COLS))

    @property
    def name(self) -> str:
        return self.variant_name

    def fit(self, history_df: pd.DataFrame) -> None:
        super().fit(history_df)
        if history_df.empty or not set(_THREAT_HIST_COLS).issubset(history_df.columns):
            self._threat_hist = pd.DataFrame(columns=list(_THREAT_HIST_COLS))
            return
        hist = history_df.loc[:, list(_THREAT_HIST_COLS)].apply(pd.to_numeric, errors="coerce").fillna(0.0)
        self._threat_hist = hist[hist["minutes"] > 0]

    def _scale_oop_def_xg(self, features_df: pd.DataFrame, issue: int) -> pd.DataFrame:
        if self._threat_hist.empty or features_df.empty:
            return features_df
        hist = self._threat_hist[self._threat_hist["gameweek_id"] < int(issue)]
        if hist.empty:
            return features_df

        positions = features_df.drop_duplicates("player_id").set_index("player_id")["position_id"]
        pos = hist["player_id"].map(positions).fillna(_MIDFIELDER)
        by_pos = hist.groupby(pos)[["expected_goals", "threat", "minutes"]].sum()
        pos_xg_rate = (by_pos["expected_goals"] / by_pos["minutes"].clip(lower=1.0) * 90.0).to_dict()
        pos_threat_rate = (by_pos["threat"] / by_pos["minutes"].clip(lower=1.0) * 90.0).to_dict()

        last = hist.groupby("player_id")["gameweek_id"].transform("max")
        weight = _DECAY ** (last - hist["gameweek_id"])
        pids = hist["player_id"].to_numpy(dtype=np.int64)
        w_xg = (hist["expected_goals"] * weight).to_numpy(dtype=float)
        w_threat = (hist["threat"] * weight).to_numpy(dtype=float)
        w_mins = (hist["minutes"] * weight).to_numpy(dtype=float)

        order = np.argsort(pids, kind="mergesort")
        s_pids = pids[order]
        uniq_pids, starts = np.unique(s_pids, return_index=True)
        sum_xg = np.add.reduceat(w_xg[order], starts)
        sum_threat = np.add.reduceat(w_threat[order], starts)
        sum_mins = np.add.reduceat(w_mins[order], starts)

        player_index = pd.Index(uniq_pids, name="player_id")
        player_pos = positions.reindex(player_index).fillna(_MIDFIELDER)
        base_xg_prior = player_pos.map(pos_xg_rate).fillna(0.0).to_numpy(dtype=float)
        base_threat_prior = player_pos.map(pos_threat_rate).fillna(10.0).to_numpy(dtype=float)

        shrunk_threat = (sum_threat + _BASE_K * base_threat_prior / 90.0) / (sum_mins + _BASE_K) * 90.0
        is_def = player_pos.eq(2).to_numpy(dtype=bool)
        is_oop = is_def & (shrunk_threat >= self.tau_threat)

        def_threat_mean = float(pos_threat_rate.get(2, 10.0))
        rel_threat = np.clip((shrunk_threat - def_threat_mean) / max(def_threat_mean, 1.0), 0.0, 2.0)
        adj_prior = np.where(is_oop, base_xg_prior * (1.0 + self.gamma_oop * rel_threat), base_xg_prior)
        k_vec = np.where(is_oop, self.k_oop, np.where(is_def, _POSITION_K[2], _BASE_K))

        new_rates = pd.Series(
            (sum_xg + k_vec * adj_prior / 90.0) / (sum_mins + k_vec) * 90.0,
            index=player_index,
        )
        old_rates = shrunk_xg_rates(hist, positions, {})
        ratio = (new_rates / old_rates.where(old_rates > 1e-9)).fillna(1.0).clip(*_RATIO_CLIP)

        features = features_df.copy()
        features["per90_xg"] = features["per90_xg"] * features["player_id"].map(ratio).fillna(1.0).to_numpy()
        return features

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        if features_df.empty:
            return super().predict(features_df, horizon)
        use_custom_start = not _validate_oracle_state_columns(features_df)
        issue = resolve_asof_target_gw(features_df, self._raw_history)
        if use_custom_start:
            self._custom_p_target = target_start_probabilities(
                features_df,
                learned_start_probabilities(self._raw_history, features_df),
                target_gw=issue,
                decay=_BUNDLE_START_DECAY,
            )
        try:
            self._fit_fixture_xg(features_df, issue)
            scaled_features = self._scale_oop_def_xg(features_df, issue)
            return super(DefXgShrinkChallengerModel, self).predict(scaled_features, horizon)
        finally:
            self._custom_p_target = {}


def _make_variant(name: str, tau_threat: float, k_oop: float, gamma_oop: float) -> type[_ThreatAdaptiveOopDefBundle292Model]:
    return type(
        name,
        (_ThreatAdaptiveOopDefBundle292Model,),
        {
            "variant_name": name,
            "tau_threat": float(tau_threat),
            "k_oop": float(k_oop),
            "gamma_oop": float(gamma_oop),
        },
    )


_GRID = (
    ("ext20_t15_k1200_g20", 15.0, 1200.0, 0.20),
    ("ext20_t15_k800_g20", 15.0, 800.0, 0.20),
    ("ext20_t18_k800_g25", 18.0, 800.0, 0.25),
)

_MANIFEST = (
    "features.player_id",
    "features.club_id",
    "features.position_id",
    "features.per90_xg",
    "features.per90_threat",
    "history.player_id",
    "history.gameweek_id",
    "history.minutes",
    "history.expected_goals",
    "history.threat",
)

PROTOTYPES = {name: _make_variant(name, tau, k, g) for name, tau, k, g in _GRID}
FEATURES = {name: _MANIFEST for name, _, _, _ in _GRID}
COMPONENTS = {name: "xp_goals" for name, _, _, _ in _GRID}

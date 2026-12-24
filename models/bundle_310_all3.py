"""Serving implementation of the frozen issue-310 three-lever Layer 1 Champion bundle."""

from __future__ import annotations

from collections import defaultdict
import math
from typing import cast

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
from models.learned_start_challenger import (
    ROLE_PERSISTENCE_BENCHMARK,
    FixtureRoleDecay,
    RolePersistenceConfig,
    blend_states,
    learned_start_probabilities,
    target_start_probabilities,
)
from models.participation_state_hybrid import _validate_oracle_state_columns

_TAU_THREAT = 15.0
_K_OOP = 800.0
_GAMMA_OOP = 0.20
_CAMEO_DECAY = 0.85
_CAMEO_K = 2.0
_THREAT_HIST_COLS = ("player_id", "gameweek_id", "minutes", "expected_goals", "threat")
_BPS_GOAL_WEIGHTS: dict[int, float] = {1: 12.0, 2: 12.0, 3: 18.0, 4: 24.0}
_PTS_GOAL_WEIGHTS: dict[int, float] = {1: 10.0, 2: 6.0, 3: 5.0, 4: 4.0}
_COLD_POS_PRIOR: dict[int, float] = {1: 0.01, 2: 0.14, 3: 0.28, 4: 0.28}
_MIN_POS_NONSTART_ROWS = 20
_EPS = 1e-6


class Bundle310All3Model(Bundle292MinutesGoalsModel):
    """Compose OOP DEF xG (`ext20`), FPL rule BPS (`bps_rule_pure`), and cameo EB (`ns_cameo_d85_k2`) on Bundle292.

    Source prototype SHA-256: 53f4fcfb474c100ed053c2b8484d7348c6f7ec5b4f1600d4c9137eac805b4b6c.
    Preserves `p_start` invariance, `Oracle` pass-through, and zero terminal leakage across `predict(...)`.
    """

    def __init__(self, *, role_persistence: RolePersistenceConfig | None = None) -> None:
        super().__init__()
        self.role_persistence = role_persistence
        self._role_targets: dict[tuple[int, int], tuple[float, FixtureRoleDecay]] = {}
        self._threat_hist: pd.DataFrame = pd.DataFrame(columns=list(_THREAT_HIST_COLS))
        self._pos_by_pid: dict[int, int] = {}
        self._apply_cameo_eb: bool = False
        self._nonstart_stats: dict[int, tuple[float, float]] = {}
        self._pos_nonstart_prior: dict[int, float] = dict(_COLD_POS_PRIOR)

    @property
    def name(self) -> str:
        return "bundle_310_all3"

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
        is_oop = is_def & (shrunk_threat >= _TAU_THREAT)

        def_threat_mean = float(pos_threat_rate.get(2, 10.0))
        rel_threat = np.clip((shrunk_threat - def_threat_mean) / max(def_threat_mean, 1.0), 0.0, 2.0)
        adj_prior = np.where(is_oop, base_xg_prior * (1.0 + _GAMMA_OOP * rel_threat), base_xg_prior)
        k_vec = np.where(is_oop, _K_OOP, np.where(is_def, _POSITION_K[2], _BASE_K))

        new_rates = pd.Series(
            (sum_xg + k_vec * adj_prior / 90.0) / (sum_mins + k_vec) * 90.0,
            index=player_index,
        )
        old_rates = shrunk_xg_rates(hist, positions, {})
        ratio = (new_rates / old_rates.where(old_rates > 1e-9)).fillna(1.0).clip(*_RATIO_CLIP)

        features = features_df.copy()
        features["per90_xg"] = features["per90_xg"] * features["player_id"].map(ratio).fillna(1.0).to_numpy()
        return features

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
        weights = _CAMEO_DECAY ** np.maximum(0.0, float(issue - 1) - gws)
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
        benchmark = self._champion_state_probabilities(row)
        fixture = row.get("fixture_id")
        if self._role_targets and fixture is not None and pd.notna(fixture):
            key = (int(cast(int, row["player_id"])), int(fixture))
            role_target = self._role_targets.get(key)
            if role_target is not None:
                target, detail = role_target
                if detail.applied_decay != ROLE_PERSISTENCE_BENCHMARK and not math.isclose(
                    target, benchmark[1], rel_tol=0.0, abs_tol=1e-15
                ):
                    # Apply the signed change after cameo estimation to preserve DNP-first redistribution.
                    return blend_states(*benchmark, target)
        return benchmark

    def _champion_state_probabilities(self, row: pd.Series) -> tuple[float, float, float]:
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
        p_cond = min(1.0, max(0.0, ((w_sub + _CAMEO_K * p_0) / (w_ns + _CAMEO_K)) * avail_scale))
        p_sub_new = rem * p_cond
        p_dnp_new = max(0.0, rem - p_sub_new)
        return p_dnp_new, p_start_c, p_sub_new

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
            g_i = float(component.get("xp_goals", 0.0)) / _PTS_GOAL_WEIGHTS.get(pos, 5.0)  # type: ignore[arg-type]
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

            component["xbps"] = (
                3.0 * p_app
                + 3.0 * p_60
                + _BPS_GOAL_WEIGHTS.get(pos, 18.0) * g_i
                + 9.0 * a_i
                + def_bps
                + 6.0 * dc_i
                + 2.0 * sv_i
                + misc_card_pen_og
            )

        super()._allocate_bonus(components, bonus_groups)

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        if features_df.empty:
            return super().predict(features_df, horizon)

        use_custom_start = not _validate_oracle_state_columns(features_df)
        issue = resolve_asof_target_gw(features_df, self._raw_history)
        try:
            if use_custom_start:
                self._custom_p_target = target_start_probabilities(
                    features_df,
                    learned_start_probabilities(self._raw_history, features_df),
                    target_gw=issue,
                    decay=ROLE_PERSISTENCE_BENCHMARK,
                    role_persistence=self.role_persistence,
                    role_targets=self._role_targets,
                )

            self._fit_fixture_xg(features_df, issue)
            self._fit_nonstart_stats(features_df, issue)
            roster = features_df[["player_id", "position_id"]].drop_duplicates("player_id")
            self._pos_by_pid = {
                int(pid): int(pos) if pd.notna(pos) else 3
                for pid, pos in zip(roster["player_id"], roster["position_id"], strict=True)
            }
            scaled_features = self._scale_oop_def_xg(features_df, issue)
            # Bypass DefXgShrinkChallengerModel.predict so DEF xG is not shrunk a second time.
            prediction = super(DefXgShrinkChallengerModel, self).predict(scaled_features, horizon)
            if self.role_persistence is not None:
                prediction.attrs["role_persistence_details"] = {
                    key: detail for key, (_, detail) in self._role_targets.items()
                }
            return prediction
        finally:
            self._custom_p_target = {}
            self._role_targets = {}
            self._apply_cameo_eb = False
            self._nonstart_stats = {}
            self._pos_nonstart_prior = dict(_COLD_POS_PRIOR)
            self._pos_by_pid = {}

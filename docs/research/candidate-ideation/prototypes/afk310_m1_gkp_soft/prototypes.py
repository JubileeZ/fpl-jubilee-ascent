"""L1-04 prototypes: Pure-history soft club GKP #1/#2/#3 hierarchy allocation on Bundle292."""

from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
import math
from pathlib import Path

import pandas as pd

from models.base import resolve_asof_target_gw
from models.bundle_292_minutes_goals import Bundle292MinutesGoalsModel
from models.face_value_challenger import FaceValueChallengerModel
from models.learned_start_challenger import (
    blend_states,
    learned_start_probabilities,
    target_start_probabilities,
)
from models.metrics_component_hybrid import _number
from models.participation_state_hybrid import _validate_oracle_state_columns, scale_states_to_target

_E1_PATH = Path(__file__).resolve().parents[1] / "e1_layer1_minutes" / "prototypes.py"
_E1_SPEC = spec_from_file_location("e1_layer1_minutes_prototypes", _E1_PATH)
if _E1_SPEC is None or _E1_SPEC.loader is None:
    raise ImportError(f"Cannot load E1 GKP helpers from {_E1_PATH}")
_E1_MOD = module_from_spec(_E1_SPEC)
_E1_SPEC.loader.exec_module(_E1_MOD)
_rank_club_gkps_soft = _E1_MOD._rank_club_gkps_soft
_recover_causal_club_gkp_history = _E1_MOD._recover_causal_club_gkp_history

_GKP_POS = 1
_BUNDLE_START_DECAY = 0.70
_REQUIRED_GKP_COLS = frozenset({"player_id", "club_id", "position_id", "fixture_id", "gameweek_id"})


def _clamp01(value: float) -> float:
    return min(1.0, max(0.0, float(value)))


class _SoftM1GkpBundle292Model(Bundle292MinutesGoalsModel):
    """Bundle292 with soft-damped pure-history club GKP #1/#2/#3 role allocation."""

    variant_name: str = ""
    blend_weight: float = 0.50

    def __init__(self) -> None:
        super().__init__()
        self.blend_weight = float(type(self).blend_weight)
        self._gkp_states: dict[tuple[int, int], tuple[float, float, float]] = {}

    @property
    def name(self) -> str:
        return self.variant_name

    def _state_probabilities(self, row: pd.Series) -> tuple[float, float, float]:
        if self._gkp_states and int(_number(row, "position_id", 0.0)) == _GKP_POS:
            fixture = row.get("fixture_id")
            if fixture is not None and not pd.isna(fixture):
                override = self._gkp_states.get((int(row["player_id"]), int(fixture)))
                if override is not None:
                    return override
        return super()._state_probabilities(row)

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        if (
            features_df.empty
            or _validate_oracle_state_columns(features_df)
            or not _REQUIRED_GKP_COLS.issubset(features_df.columns)
        ):
            return super().predict(features_df, horizon)

        gkp_mask = pd.to_numeric(features_df["position_id"], errors="coerce").eq(_GKP_POS)
        if not bool(gkp_mask.any()):
            return super().predict(features_df, horizon)

        target_gw = resolve_asof_target_gw(features_df, self._raw_history)
        cutoff_gw = min(int(target_gw), int(pd.to_numeric(features_df["gameweek_id"]).min()))
        club_hist_fids, perf_lookup, prior_starts_count, current_apps_count = _recover_causal_club_gkp_history(
            self._raw_history, cutoff_gw
        )

        gkps_by_club: dict[int, list[int]] = {}
        seed_starts_map: dict[int, int] = {}
        cost_map: dict[int, float] = {}
        seen_pids: set[int] = set()
        for _, row in features_df.loc[gkp_mask].iterrows():
            raw_pid, raw_cid = row["player_id"], row["club_id"]
            if pd.isna(raw_pid) or pd.isna(raw_cid):
                continue
            pid, cid = int(raw_pid), int(raw_cid)
            if pid in seen_pids:
                continue
            seen_pids.add(pid)
            gkps_by_club.setdefault(cid, []).append(pid)
            raw_cost = _number(row, "now_cost", 45.0)
            cost_map[pid] = float(raw_cost) / 10.0 if math.isfinite(raw_cost) else 4.5
            n_hist = _number(row, "n_starts_historical", 0.0)
            curr_apps = float(current_apps_count.get(pid, 0))
            seed_starts_map[pid] = max(0, round(max(0.0, n_hist) - curr_apps))

        role_by_pid: dict[int, tuple[int, bool]] = {}
        for cid, pids in gkps_by_club.items():
            ranked, top_missed_last1 = _rank_club_gkps_soft(
                pids, club_hist_fids.get(cid, []), perf_lookup, prior_starts_count, seed_starts_map, cost_map
            )
            for idx, pid in enumerate(ranked):
                role_by_pid[pid] = (idx, top_missed_last1)

        p_target_map = target_start_probabilities(
            features_df,
            learned_start_probabilities(self._raw_history, features_df),
            target_gw=target_gw,
            decay=_BUNDLE_START_DECAY,
        )

        features = features_df.copy()
        for col, default in (
            ("xmins_if_start", 78.0),
            ("xmins_if_sub_in", 18.0),
            ("p_60_if_start", 1.0),
            ("p_60_if_sub_in", 0.0),
        ):
            if col not in features.columns:
                features[col] = default
            else:
                features[col] = pd.to_numeric(features[col], errors="coerce").astype(float)

        w = float(self.blend_weight)
        gkp_states: dict[tuple[int, int], tuple[float, float, float]] = {}
        for idx, row in features.iterrows():
            if int(_number(row, "position_id", 0.0)) != _GKP_POS:
                continue
            raw_fid = row.get("fixture_id")
            if raw_fid is None or pd.isna(raw_fid) or int(raw_fid) < 0:
                continue
            fid, pid = int(raw_fid), int(row["player_id"])
            role = role_by_pid.get(pid)
            if role is None:
                continue
            rank_idx, top_missed_last1 = role

            p_dnp, p_start, p_sub = FaceValueChallengerModel._state_probabilities(row)
            p_learn = p_target_map.get((pid, fid))
            if p_learn is not None:
                p_dnp, p_start, p_sub = blend_states(p_dnp, p_start, p_sub, p_learn)

            start_mins = max(0.0, _number(row, "xmins_if_start", 78.0))
            sub_mins = max(0.0, _number(row, "xmins_if_sub_in", 18.0))
            p60_s = _clamp01(_number(row, "p_60_if_start", (start_mins - 45.0) / 30.0))
            p60_sub = _clamp01(_number(row, "p_60_if_sub_in", (sub_mins - 45.0) / 30.0))
            native_mins = p_start * start_mins + p_sub * sub_mins

            if rank_idx >= 2:
                target_mins = 0.0
            elif rank_idx == 0:
                target_mins = native_mins if top_missed_last1 else (w * 89.0 + (1.0 - w) * native_mins)
            else:
                target_mins = w * 1.0 + (1.0 - w) * native_mins

            s_dnp, s_start, s_sub, s_sm, s_subm, s_p60s, s_p60sub = scale_states_to_target(
                p_dnp, p_start, p_sub, start_mins, sub_mins, p60_s, p60_sub, target_mins
            )
            gkp_states[(pid, fid)] = (s_dnp, s_start, s_sub)
            features.at[idx, "xmins_if_start"] = s_sm
            features.at[idx, "xmins_if_sub_in"] = s_subm
            features.at[idx, "p_60_if_start"] = s_p60s
            features.at[idx, "p_60_if_sub_in"] = s_p60sub

        self._gkp_states = gkp_states
        try:
            return super().predict(features, horizon)
        finally:
            self._gkp_states = {}


def _make_variant(name: str, blend_weight: float) -> type[_SoftM1GkpBundle292Model]:
    return type(
        name,
        (_SoftM1GkpBundle292Model,),
        {"variant_name": name, "blend_weight": float(blend_weight)},
    )


_GRID = (
    ("m1_gkp_soft_w35", 0.35),
    ("m1_gkp_soft_w50", 0.50),
)

_MANIFEST = (
    "features.player_id",
    "features.club_id",
    "features.position_id",
    "features.fixture_id",
    "features.gameweek_id",
    "features.now_cost",
    "features.n_starts_historical",
    "features.p_dnp",
    "features.p_start",
    "features.p_sub_in",
    "features.p_dnp_prior",
    "features.p_start_prior",
    "features.p_sub_in_prior",
    "features.xmins_if_start",
    "features.xmins_if_sub_in",
    "features.p_60_if_start",
    "features.p_60_if_sub_in",
    "history.player_id",
    "history.fixture_id",
    "history.gameweek_id",
    "history.opponent_club_id",
    "history.starts",
    "history.minutes",
)

PROTOTYPES = {name: _make_variant(name, w) for name, w in _GRID}
FEATURES = {name: _MANIFEST for name, _ in _GRID}
COMPONENTS = {name: "xp_minutes" for name, _ in _GRID}

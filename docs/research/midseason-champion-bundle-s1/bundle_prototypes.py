"""Self-contained ADR 0075 micro-bundle prototypes for Map #476 Track 1.3 (Phase 1.3B).

Composes the 3 non-negative / bugfix mechanisms from Phase 1.3A (`prototypes.py`, left
byte-untouched at SHA-256 `e688d0509725dad03f4b198b3e92378a66cf2dd1c82aaa502c55b97c4c5bf3f3`):
- `saves_k1800`: GK saves empirical-Bayes shrinkage (`k=1800` vs Champion `360`).
- `ast86_half`: ADR 0086 0-BPS fantasy-assist spillover (`scale=0.5`, ridge `50.0`).
- `bonus_bugfix`: GK saves, GLM-blended `lambda_gc`, and Opta-assist bonus decoupling.

Zero edits to `models/`, `features/`, or `config/model_selection.json`.
Preserves `Oracle Participation State` pass-through, `GW1-3` fallback where applicable,
exact ledger reconciliation, and strict `< issue_gw` causality.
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
    _OUT_CEIL,
    _OUT_FLOOR,
    GlmDefL10SupK8Model,
)
from models.native_scoring_context import native_scoring_row
from models.participation_state_hybrid import _validate_oracle_state_columns
from models.scoring_matrix import event_points

_BUNDLE_FEATURES: tuple[str, ...] = (
    "features.player_id",
    "features.fixture_id",
    "features.gameweek_id",
    "features.position_id",
    "features.club_id",
    "features.opponent_id",
    "features.difficulty",
    "features.defence_multiplier",
    "features.per90_goals_conceded",
    "features.per90_saves",
    "features.per90_shots",
    "features.per90_shots_on_target",
    "features.per90_fouls_won",
    "history.player_id",
    "history.gameweek_id",
    "history.minutes",
    "history.assists",
    "history.saves",
    "history.expected_assists",
    "history.total_shots",
    "history.shots_on_target",
    "history.fouls_won",
    "local.pos",
    "local.events",
    "local.mins",
    "local.opta_assists_qty",
    "local.true_expected_saves",
    "local.true_gc_lambda",
    "local.projected_points",
    "local.projected_minutes",
    "local.p_start",
    "local.p_sub_in",
    "local.p_60_if_start",
    "local.p_60_if_sub_in",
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
)

_DECAY = 0.95
_BASE_K = 360.0
_MIN_TRAIN_GWS = 3
_GKP_POS = 1
_OUTFIELD_POS: tuple[int, ...] = (2, 3, 4)
_POS_CODE_TO_ID: dict[str, int] = {"GK": 1, "D": 2, "M": 3, "F": 4}
_BPS_GOAL_WEIGHTS: dict[int, float] = {1: 12.0, 2: 12.0, 3: 18.0, 4: 24.0}
_PTS_GOAL_WEIGHTS: dict[int, float] = {1: 10.0, 2: 6.0, 3: 5.0, 4: 4.0}
_AST_SPILL_COLS: tuple[str, ...] = ("total_shots", "shots_on_target", "fouls_won")
_AST_SPILL_RIDGE = 50.0
_AST_SPILL_MAX_DELTA_PER90 = 0.25
_SAVES_K = 1800.0
_SAVES_RATIO_CLIP = (0.2, 5.0)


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


class MidseasonMicroBundleModel(GlmDefL10SupK8Model):
    """Composable micro-bundle of `saves_k1800`, `ast86_half`, and `bonus_bugfix`."""

    variant_name: str = "micro_bundle_base"
    gk_saves_k1800: bool = False
    ast86_spill_scale: float = 0.0
    fix_bonus_bugs: bool = False

    def __init__(
        self,
        *,
        variant_name: str | None = None,
        gk_saves_k1800: bool | None = None,
        ast86_spill_scale: float | None = None,
        fix_bonus_bugs: bool | None = None,
    ) -> None:
        super().__init__()
        cls = type(self)
        self._variant_name = cls.variant_name if variant_name is None else str(variant_name)
        self._gk_saves_k1800 = cls.gk_saves_k1800 if gk_saves_k1800 is None else bool(gk_saves_k1800)
        self._ast86_spill_scale = (
            float(cls.ast86_spill_scale) if ast86_spill_scale is None else float(ast86_spill_scale)
        )
        self._fix_bonus_bugs = cls.fix_bonus_bugs if fix_bonus_bugs is None else bool(fix_bonus_bugs)
        self._ext_hist = pd.DataFrame()
        self._ast86_models: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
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
            "assists",
            "saves",
            "expected_assists",
            *_AST_SPILL_COLS,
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

    def _apply_feature_overrides(self, features_df: pd.DataFrame, hist: pd.DataFrame, positions: pd.Series) -> pd.DataFrame:
        features = features_df.copy()
        if self._gk_saves_k1800 and not hist.empty and "per90_saves" in features.columns:
            new_s, _ = _shrunk_event_rates(hist, positions, "saves", _SAVES_K)
            old_s, _ = _shrunk_event_rates(hist, positions, "saves", _BASE_K)
            if not new_s.empty and not old_s.empty:
                ratio = (new_s / old_s.where(old_s > 1e-9)).fillna(1.0).clip(*_SAVES_RATIO_CLIP)
                gk_mask = features["position_id"].astype(int) == _GKP_POS
                mult = features.loc[gk_mask, "player_id"].map(ratio).fillna(1.0).to_numpy(dtype=float)
                features.loc[gk_mask, "per90_saves"] = (
                    pd.to_numeric(features.loc[gk_mask, "per90_saves"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
                    * mult
                )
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

        if self._fix_bonus_bugs or self._ast86_spill_scale > 0.0:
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
        return components

    def _allocate_bonus(
        self,
        components: list[dict[str, object]],
        bonus_groups: defaultdict[int, list[int]],
    ) -> None:
        if not self._use_arms_for_predict or (not self._fix_bonus_bugs and self._ast86_spill_scale <= 0.0):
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
            a_i = float(component.get("opta_assists_qty", float(component.get("xp_assists", 0.0)) / 3.0))  # type: ignore[arg-type]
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
                if self._ast86_spill_scale > 0.0:
                    self._fit_ast86_spillover(hist, positions)
                if self._gk_saves_k1800:
                    work_df = self._apply_feature_overrides(features_df, hist, positions)
            return super().predict(work_df, horizon)
        finally:
            self._use_arms_for_predict = False
            self._ast86_models = {}


class BundleSavesAst86(MidseasonMicroBundleModel):
    variant_name = "bundle_saves_ast86"
    gk_saves_k1800 = True
    ast86_spill_scale = 0.5


class BundleSavesBugfix(MidseasonMicroBundleModel):
    variant_name = "bundle_saves_bugfix"
    gk_saves_k1800 = True
    fix_bonus_bugs = True


class BundleAst86Bugfix(MidseasonMicroBundleModel):
    variant_name = "bundle_ast86_bugfix"
    ast86_spill_scale = 0.5
    fix_bonus_bugs = True


class BundleSavesAst86Bugfix(MidseasonMicroBundleModel):
    variant_name = "bundle_saves_ast86_bugfix"
    gk_saves_k1800 = True
    ast86_spill_scale = 0.5
    fix_bonus_bugs = True


PROTOTYPES: dict[str, type[MidseasonMicroBundleModel]] = {
    "bundle_saves_ast86": BundleSavesAst86,
    "bundle_saves_bugfix": BundleSavesBugfix,
    "bundle_ast86_bugfix": BundleAst86Bugfix,
    "bundle_saves_ast86_bugfix": BundleSavesAst86Bugfix,
}

FEATURES: dict[str, tuple[str, ...]] = {name: _BUNDLE_FEATURES for name in PROTOTYPES}

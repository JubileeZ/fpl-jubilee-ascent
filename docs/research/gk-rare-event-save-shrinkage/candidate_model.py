"""Isolated GlmDefL10SupK8Model Candidate subclass for Workstream 2 (#397).

Predeclared levers (zero edits to features/builder.py or live 2026-27 Champion):
- A1 (explicit operator override of Candidate Ledger Row 69, extended to GKP own goals):
  Shrink `per90_penalties_saved` (GKP) and `per90_own_goals` (all positions incl. GKP)
  toward as-of position mean with K in {3600, inf} pseudo-minutes.
- A2 (pure player-level GKP save shrinkage; distinct from locked Rows 72 & 108):
  Shrink GKP `per90_saves` toward as-of GKP mean with K in {1080, 1800} pseudo-minutes
  via ratio `rate_K / rate_360` (no opponent-threat elasticity, no Club SoT split).
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np
import pandas as pd

from models.base import resolve_asof_target_gw
from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model

_BASE_K = 360.0
_DECAY = 0.95
_GKP_POS = 1
_RATIO_CLIP = (0.2, 5.0)
_HIST_COLUMNS = ("player_id", "gameweek_id", "minutes", "penalties_saved", "own_goals", "saves")


def _position_map(features_df: pd.DataFrame) -> pd.Series:
    return (
        features_df.drop_duplicates("player_id")
        .set_index("player_id")["position_id"]
        .astype(int)
    )


def _shrunk_event_rates(
    hist: pd.DataFrame,
    positions: pd.Series,
    event_col: str,
    k_pseudo_mins: float,
) -> tuple[pd.Series, dict[int, float]]:
    """Return (player_id -> shrunk per-90 rate, pos_id -> as-of pooled per-90 rate)."""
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
    weight = _DECAY ** (last_gw - h["gameweek_id"])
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
    k = float(k_pseudo_mins)
    rates = (sums["events"] + k * prior / 90.0) / (sums["mins"] + k).clip(lower=1e-9) * 90.0
    return rates.astype(float), pos_rate_map


class GkRareEventSaveShrinkModel(GlmDefL10SupK8Model):
    """Candidate subclass of GlmDefL10SupK8Model adding A1 rare-event and/or A2 GKP save shrinkage."""

    def __init__(
        self,
        *,
        rare_k: float | None = None,
        saves_k: float | None = None,
        variant_name: str | None = None,
    ) -> None:
        super().__init__()
        self._rare_k = None if rare_k is None else float(rare_k)
        self._saves_k = None if saves_k is None else float(saves_k)
        if variant_name is not None:
            self._variant_name = str(variant_name)
        else:
            parts: list[str] = ["gk_shrink"]
            if self._rare_k is not None:
                tag = "inf" if math.isinf(self._rare_k) else str(int(self._rare_k))
                parts.append(f"rare_k{tag}")
            if self._saves_k is not None:
                parts.append(f"saves_k{int(self._saves_k)}")
            self._variant_name = "_".join(parts)
        self._event_hist = pd.DataFrame(columns=list(_HIST_COLUMNS))

    @property
    def name(self) -> str:
        return self._variant_name

    def fit(self, history_df: pd.DataFrame) -> None:
        super().fit(history_df)
        if history_df.empty or not set(("player_id", "gameweek_id", "minutes")).issubset(history_df.columns):
            self._event_hist = pd.DataFrame(columns=list(_HIST_COLUMNS))
            return
        hist = pd.DataFrame(index=history_df.index)
        for col in _HIST_COLUMNS:
            if col in history_df.columns:
                hist[col] = pd.to_numeric(history_df[col], errors="coerce").fillna(0.0)
            else:
                hist[col] = 0.0
        hist = hist.replace([np.inf, -np.inf], 0.0)
        self._event_hist = hist[hist["minutes"] > 0].reset_index(drop=True)

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        if (self._rare_k is None and self._saves_k is None) or self._event_hist.empty or features_df.empty:
            return super().predict(features_df, horizon)

        cutoff_gw = resolve_asof_target_gw(features_df, self._event_hist)
        hist = self._event_hist[self._event_hist["gameweek_id"] < int(cutoff_gw)]
        if hist.empty:
            return super().predict(features_df, horizon)

        positions = _position_map(features_df)
        features = features_df.copy()
        pids = features["player_id"]
        pos_ids = features["position_id"].astype(int)

        if self._rare_k is not None:
            # Direct replacement avoids ratio zero-division on sparse rare events.
            if "per90_penalties_saved" in features.columns:
                pen_rates, pen_pos_rates = _shrunk_event_rates(hist, positions, "penalties_saved", self._rare_k)
                gk_mask = pos_ids == _GKP_POS
                if math.isinf(self._rare_k):
                    gk_prior = pen_pos_rates.get(_GKP_POS)
                    if gk_prior is not None:
                        features.loc[gk_mask, "per90_penalties_saved"] = float(gk_prior)
                elif not pen_rates.empty:
                    mapped = pids.loc[gk_mask].map(pen_rates)
                    features.loc[gk_mask, "per90_penalties_saved"] = mapped.fillna(
                        features.loc[gk_mask, "per90_penalties_saved"]
                    ).to_numpy()

            if "per90_own_goals" in features.columns:
                og_rates, og_pos_rates = _shrunk_event_rates(hist, positions, "own_goals", self._rare_k)
                if math.isinf(self._rare_k):
                    mapped_prior = pos_ids.map(og_pos_rates)
                    features["per90_own_goals"] = mapped_prior.fillna(features["per90_own_goals"]).to_numpy()
                elif not og_rates.empty:
                    mapped_og = pids.map(og_rates)
                    features["per90_own_goals"] = mapped_og.fillna(features["per90_own_goals"]).to_numpy()

        if self._saves_k is not None and "per90_saves" in features.columns:
            new_saves, _ = _shrunk_event_rates(hist, positions, "saves", self._saves_k)
            old_saves, _ = _shrunk_event_rates(hist, positions, "saves", _BASE_K)
            if not new_saves.empty and not old_saves.empty:
                ratio = (new_saves / old_saves.where(old_saves > 1e-9)).fillna(1.0).clip(*_RATIO_CLIP)
                gk_mask = pos_ids == _GKP_POS
                gk_mult = pids.loc[gk_mask].map(ratio).fillna(1.0).to_numpy()
                features.loc[gk_mask, "per90_saves"] = (
                    pd.to_numeric(features.loc[gk_mask, "per90_saves"], errors="coerce").fillna(0.0).to_numpy()
                    * gk_mult
                )

        return super().predict(features, horizon)


def make_bundle_variant(
    rare_k: float,
    saves_k: float,
    *,
    variant_name: str | None = None,
) -> Callable[[], GkRareEventSaveShrinkModel]:
    """Factory for ADR 0075 A1+A2 bundle evaluation."""
    return lambda: GkRareEventSaveShrinkModel(
        rare_k=rare_k,
        saves_k=saves_k,
        variant_name=variant_name,
    )


PREDECLARED_VARIANTS: dict[str, Callable[[], GkRareEventSaveShrinkModel]] = {
    "a1_rare_k3600": lambda: GkRareEventSaveShrinkModel(rare_k=3600.0, saves_k=None, variant_name="a1_rare_k3600"),
    "a1_rare_kinf": lambda: GkRareEventSaveShrinkModel(rare_k=math.inf, saves_k=None, variant_name="a1_rare_kinf"),
    "a2_saves_k1080": lambda: GkRareEventSaveShrinkModel(rare_k=None, saves_k=1080.0, variant_name="a2_saves_k1080"),
    "a2_saves_k1800": lambda: GkRareEventSaveShrinkModel(rare_k=None, saves_k=1800.0, variant_name="a2_saves_k1800"),
}


class A1RareK3600(GkRareEventSaveShrinkModel):
    def __init__(self) -> None:
        super().__init__(rare_k=3600.0, saves_k=None, variant_name="a1_rare_k3600")


class A1RareKInf(GkRareEventSaveShrinkModel):
    def __init__(self) -> None:
        super().__init__(rare_k=math.inf, saves_k=None, variant_name="a1_rare_kinf")


class A2SavesK1080(GkRareEventSaveShrinkModel):
    def __init__(self) -> None:
        super().__init__(rare_k=None, saves_k=1080.0, variant_name="a2_saves_k1080")


class A2SavesK1800(GkRareEventSaveShrinkModel):
    def __init__(self) -> None:
        super().__init__(rare_k=None, saves_k=1800.0, variant_name="a2_saves_k1800")


class BundleA1K3600A2K1080(GkRareEventSaveShrinkModel):
    def __init__(self) -> None:
        super().__init__(rare_k=3600.0, saves_k=1080.0, variant_name="bundle_a1_k3600_a2_k1080")


class BundleA1K3600A2K1800(GkRareEventSaveShrinkModel):
    def __init__(self) -> None:
        super().__init__(rare_k=3600.0, saves_k=1800.0, variant_name="bundle_a1_k3600_a2_k1800")


class BundleA1KInfA2K1080(GkRareEventSaveShrinkModel):
    def __init__(self) -> None:
        super().__init__(rare_k=math.inf, saves_k=1080.0, variant_name="bundle_a1_kinf_a2_k1080")


class BundleA1KInfA2K1800(GkRareEventSaveShrinkModel):
    def __init__(self) -> None:
        super().__init__(rare_k=math.inf, saves_k=1800.0, variant_name="bundle_a1_kinf_a2_k1800")


PROTOTYPES: dict[str, type[GkRareEventSaveShrinkModel]] = {
    "a1_rare_k3600": A1RareK3600,
    "a1_rare_kinf": A1RareKInf,
    "a2_saves_k1080": A2SavesK1080,
    "a2_saves_k1800": A2SavesK1800,
    "bundle_a1_k3600_a2_k1080": BundleA1K3600A2K1080,
    "bundle_a1_k3600_a2_k1800": BundleA1K3600A2K1800,
    "bundle_a1_kinf_a2_k1080": BundleA1KInfA2K1080,
    "bundle_a1_kinf_a2_k1800": BundleA1KInfA2K1800,
}

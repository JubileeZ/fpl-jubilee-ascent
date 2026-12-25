"""Unit tests for isolated xG -> FPL assists spillover candidate prototypes."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from types import ModuleType

import numpy as np
import pandas as pd
import pytest

from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model
from models.participation_state_hybrid import ORACLE_STATE_COLUMNS

REPO = Path(__file__).resolve().parents[1]
PROTO_PATH = REPO / "docs/research/xg-assist-spillover/candidate_model.py"


def _load_proto() -> ModuleType:
    spec = importlib.util.spec_from_file_location("xg_assist_spillover_candidate_model", PROTO_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


PROTO = _load_proto()
VARIANTS = ("xg_ast_spill_full", "xg_ast_spill_half", "xg_ast_glm_l10")


def _synthetic_history(
    *,
    gws: tuple[int, ...],
    excess_assist_per_xg: float = 0.35,
    seed: int = 42,
) -> pd.DataFrame:
    """Build two-sided synthetic player-fixture history across 2 clubs and 24 players."""
    rng = np.random.default_rng(seed)
    rows: list[dict[str, object]] = []
    players = [
        (1, 1, 1),   # GK club 1
        (2, 1, 2),   # GK club 2
        *[(i, 2, 1 if i % 2 == 1 else 2) for i in range(3, 11)],   # DEF
        *[(i, 3, 1 if i % 2 == 1 else 2) for i in range(11, 19)],  # MID
        *[(i, 4, 1 if i % 2 == 1 else 2) for i in range(19, 25)],  # FWD
    ]
    for gw in gws:
        fid = gw * 10
        for pid, pos_id, club_id in players:
            opp_id = 2 if club_id == 1 else 1
            was_home = club_id == 1
            base_xg = {1: 0.0, 2: 0.08, 3: 0.25, 4: 0.55}[pos_id]
            base_xa = {1: 0.0, 2: 0.06, 3: 0.18, 4: 0.10}[pos_id]
            xg = max(0.0, base_xg * float(rng.uniform(0.7, 1.3)))
            xa = max(0.0, base_xa * float(rng.uniform(0.7, 1.3)))
            if excess_assist_per_xg >= 0.0:
                assists = max(0.0, xa + excess_assist_per_xg * xg)
            else:
                assists = max(0.0, xa * 0.2)
            rows.append(
                {
                    "player_id": pid,
                    "fixture_id": fid,
                    "gameweek_id": gw,
                    "opponent_club_id": opp_id,
                    "was_home": was_home,
                    "minutes": 90.0,
                    "starts": 1.0,
                    "goals_scored": xg,
                    "assists": assists,
                    "clean_sheets": 0.3,
                    "goals_conceded": 1.2,
                    "own_goals": 0.0,
                    "penalties_saved": 0.0,
                    "penalties_missed": 0.0,
                    "yellow_cards": 0.1,
                    "red_cards": 0.0,
                    "saves": 3.0 if pos_id == 1 else 0.0,
                    "bonus": 0.2,
                    "bps": 18.0,
                    "influence": 20.0,
                    "creativity": 20.0 if pos_id == 3 else 10.0,
                    "threat": 40.0 if pos_id == 4 else (20.0 if pos_id == 3 else 5.0),
                    "expected_goals": xg,
                    "expected_assists": xa,
                    "expected_goal_involvements": xg + xa,
                    "expected_goals_conceded": 1.2,
                    "tackles": 2.0,
                    "clearances_blocks_interceptions": 3.0,
                    "recoveries": 4.0,
                    "defensive_contribution": 6.0 if pos_id == 2 else 3.0,
                }
            )
    return pd.DataFrame(rows)


def _synthetic_features(target_gw: int, *, include_oracle: bool = False) -> pd.DataFrame:
    players = [
        (1, 1, 1),
        (2, 1, 2),
        *[(i, 2, 1 if i % 2 == 1 else 2) for i in range(3, 11)],
        *[(i, 3, 1 if i % 2 == 1 else 2) for i in range(11, 19)],
        *[(i, 4, 1 if i % 2 == 1 else 2) for i in range(19, 25)],
    ]
    rows: list[dict[str, object]] = []
    for pid, pos_id, club_id in players:
        row: dict[str, object] = {
            "player_id": pid,
            "position_id": pos_id,
            "club_id": club_id,
            "opponent_id": 2 if club_id == 1 else 1,
            "fixture_id": target_gw * 10,
            "gameweek_id": target_gw,
            "horizon": 1,
            "is_home": club_id == 1,
            "difficulty": 3.0,
            "is_immediate_next_gw": True,
            "has_availability_snapshot": True,
            "chance_of_playing": 100.0,
            "status": "a",
            "now_cost": 70,
            "p_dnp": 0.05,
            "p_start": 0.85,
            "p_sub_in": 0.10,
            "p_dnp_prior": 0.05,
            "p_start_prior": 0.85,
            "p_sub_in_prior": 0.10,
            "xmins_if_start": 84.0,
            "xmins_if_sub_in": 20.0,
            "p_60_if_start": 0.90,
            "p_60_if_sub_in": 0.0,
            "appearance_probability": 0.95,
            "avg_mins_3gw": 80.0,
            "per90_xg": {1: 0.0, 2: 0.08, 3: 0.25, 4: 0.55}[pos_id],
            "per90_xa": {1: 0.0, 2: 0.06, 3: 0.18, 4: 0.10}[pos_id],
            "per90_goals_conceded": 1.2,
            "per90_saves": 3.0 if pos_id == 1 else 0.0,
            "per90_defcon": 6.0 if pos_id == 2 else 2.0,
            "per90_yellow_cards": 0.1,
            "per90_red_cards": 0.0,
            "per90_penalties_saved": 0.0,
            "per90_penalties_missed": 0.0,
            "per90_own_goals": 0.0,
            "per90_bps": 18.0,
            "attack_multiplier": 1.0,
            "defence_multiplier": 1.0,
        }
        if include_oracle:
            for col, val in zip(
                ORACLE_STATE_COLUMNS,
                (1.0, 0.0, 0.0, 90.0, 1.0),
                strict=True,
            ):
                row[col] = val
        rows.append(row)
    return pd.DataFrame(rows)


def _run_model(model: GlmDefL10SupK8Model, history: pd.DataFrame, features: pd.DataFrame) -> pd.DataFrame:
    model.fit(history)
    return model.predict(features, horizon=1).sort_values(["player_id", "fixture_id"]).reset_index(drop=True)


@pytest.mark.parametrize("variant", VARIANTS)
def test_cold_start_exact_champion_parity(variant: str) -> None:
    hist = _synthetic_history(gws=(1, 2))
    feats = _synthetic_features(target_gw=3)
    champ = _run_model(GlmDefL10SupK8Model(), hist, feats)
    cand = _run_model(PROTO.PROTOTYPES[variant](), hist, feats)
    for col in ("projected_points", "xp_assists", "xp_bonus", "p_start", "projected_minutes"):
        np.testing.assert_allclose(cand[col].to_numpy(), champ[col].to_numpy(), rtol=0.0, atol=1e-12)


@pytest.mark.parametrize("variant", VARIANTS)
def test_zero_future_leakage(variant: str) -> None:
    base_hist = _synthetic_history(gws=tuple(range(1, 14)))
    mutated_all = base_hist.copy()
    future_mask = mutated_all["gameweek_id"] >= 12
    mutated_all.loc[future_mask, "assists"] = 9.0
    mutated_all.loc[future_mask, "expected_goals"] = 5.0
    mutated_all.loc[future_mask, "expected_assists"] = 0.01
    feats = _synthetic_features(target_gw=12)

    # Candidate-layer estimators must be strictly invariant to any mutation on gameweek_id >= cutoff.
    m_base = PROTO.PROTOTYPES[variant]()
    m_mut = PROTO.PROTOTYPES[variant]()
    m_base.fit(base_hist)
    m_mut.fit(mutated_all)
    if variant == "xg_ast_glm_l10":
        assert m_base._fit_assist_glm_rates(feats, 12) == m_mut._fit_assist_glm_rates(feats, 12)
    else:
        assert m_base._fit_spill_gamma(feats, 12) == m_mut._fit_spill_gamma(feats, 12)

    # resolve_asof_target_gw must reject future history when issue_gameweek is declared.
    feats_strict = _synthetic_features(target_gw=12)
    feats_strict.attrs["issue_gameweek"] = 12
    with pytest.raises(ValueError, match="History must precede issue Gameweek"):
        _run_model(PROTO.PROTOTYPES[variant](), mutated_all, feats_strict)

    # Pre-cutoff truncated frames match bit-identically through full predict().
    out_base = _run_model(PROTO.PROTOTYPES[variant](), base_hist.loc[~future_mask].copy(), feats_strict)
    out_mut = _run_model(PROTO.PROTOTYPES[variant](), mutated_all.loc[~future_mask].copy(), feats_strict)
    pd.testing.assert_frame_equal(out_base, out_mut)


@pytest.mark.parametrize("variant", VARIANTS)
def test_gkp_and_state_invariance(variant: str) -> None:
    hist = _synthetic_history(gws=tuple(range(1, 13)))
    feats = _synthetic_features(target_gw=13)
    champ = _run_model(GlmDefL10SupK8Model(), hist, feats)
    cand = _run_model(PROTO.PROTOTYPES[variant](), hist, feats)

    np.testing.assert_allclose(cand["p_start"].to_numpy(), champ["p_start"].to_numpy(), rtol=0.0, atol=1e-12)
    np.testing.assert_allclose(
        cand["projected_minutes"].to_numpy(),
        champ["projected_minutes"].to_numpy(),
        rtol=0.0,
        atol=1e-12,
    )
    gk_mask = cand["player_id"].isin([1, 2])
    np.testing.assert_allclose(
        cand.loc[gk_mask, "xp_assists"].to_numpy(),
        champ.loc[gk_mask, "xp_assists"].to_numpy(),
        rtol=0.0,
        atol=1e-12,
    )


def test_spillover_monotonicity_and_scaling() -> None:
    hist = _synthetic_history(gws=tuple(range(1, 13)), excess_assist_per_xg=0.45)
    feats = _synthetic_features(target_gw=13)
    champ = _run_model(GlmDefL10SupK8Model(), hist, feats)
    half = _run_model(PROTO.PROTOTYPES["xg_ast_spill_half"](), hist, feats)
    full = _run_model(PROTO.PROTOTYPES["xg_ast_spill_full"](), hist, feats)

    fwd_mask = champ["player_id"] >= 19
    champ_a = champ.loc[fwd_mask, "xp_assists"].to_numpy()
    half_a = half.loc[fwd_mask, "xp_assists"].to_numpy()
    full_a = full.loc[fwd_mask, "xp_assists"].to_numpy()
    assert np.all(full_a > half_a)
    assert np.all(half_a > champ_a)
    assert np.all(full.loc[fwd_mask, "projected_points"].to_numpy() > champ.loc[fwd_mask, "projected_points"].to_numpy())
    assert float(full.loc[fwd_mask, "xp_bonus"].sum()) >= float(champ.loc[fwd_mask, "xp_bonus"].sum())


@pytest.mark.parametrize("variant", VARIANTS)
def test_oracle_state_passthrough(variant: str) -> None:
    hist = _synthetic_history(gws=tuple(range(1, 13)))
    feats = _synthetic_features(target_gw=13, include_oracle=True)
    champ = _run_model(GlmDefL10SupK8Model(), hist, feats)
    cand = _run_model(PROTO.PROTOTYPES[variant](), hist, feats)
    for col in ("p_start", "p_sub_in", "p_dnp", "projected_minutes"):
        np.testing.assert_allclose(cand[col].to_numpy(), champ[col].to_numpy(), rtol=0.0, atol=1e-12)


@pytest.mark.parametrize("variant", VARIANTS)
def test_non_negativity_when_assists_below_xa(variant: str) -> None:
    hist = _synthetic_history(gws=tuple(range(1, 13)), excess_assist_per_xg=-1.0)
    feats = _synthetic_features(target_gw=13)
    cand = _run_model(PROTO.PROTOTYPES[variant](), hist, feats)
    assert (cand["xp_assists"] >= 0.0).all()
    if variant in ("xg_ast_spill_full", "xg_ast_spill_half"):
        champ = _run_model(GlmDefL10SupK8Model(), hist, feats)
        np.testing.assert_allclose(
            cand["xp_assists"].to_numpy(),
            champ["xp_assists"].to_numpy(),
            rtol=0.0,
            atol=1e-12,
        )

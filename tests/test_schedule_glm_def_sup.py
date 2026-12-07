"""Unit tests for the support-weighted schedule-adjusted Defence GLM prototype."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import numpy as np
import pandas as pd
import pytest

from backtesting.walkforward import LEDGER_COMPONENTS
from models import get_model
from models.bundle_310_all3 import Bundle310All3Model

_REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SUP_PROTO_PATH: Path = _REPO_ROOT / "docs/research/candidate-ideation/prototypes/sched_glm_def_sup/prototypes.py"
_BASE_GLM_PROTO_PATH: Path = _REPO_ROOT / "docs/research/candidate-ideation/prototypes/sched_glm_def/prototypes.py"


def _load_module(name: str, path: Path) -> ModuleType:
    if not path.is_file():
        raise FileNotFoundError(f"Prototype module not found: {path}")
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _synthetic_history_and_features(
    target_gw: int = 6,
    *,
    drop_club12_early_gws: bool = False,
    add_unseen_club_fixture: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Construct a causal multi-club panel with >= 200 GKP/DEF rows by GW6."""
    rng = np.random.default_rng(42)
    clubs = list(range(1, 13))
    players_per_club = 10
    roster: list[tuple[int, int, int, float]] = []
    pid = 1
    for cid in clubs:
        for slot in range(players_per_club):
            pos = 1 if slot <= 1 else (2 if slot <= 5 else (3 if slot <= 8 else 4))
            pen = 1.0 if (pos == 4 and cid <= 4) else 0.0
            roster.append((pid, cid, pos, pen))
            pid += 1

    pairings_by_gw = [
        [(1, 2), (3, 4), (5, 6), (7, 8), (9, 10), (11, 12)],
        [(2, 3), (4, 5), (6, 7), (8, 9), (10, 11), (12, 1)],
        [(1, 4), (2, 5), (3, 6), (7, 10), (8, 11), (9, 12)],
        [(4, 6), (5, 7), (1, 8), (2, 9), (3, 10), (11, 1)],
        [(6, 8), (7, 9), (10, 12), (2, 11), (3, 5), (4, 1)],
    ]
    hist_rows: list[dict[str, object]] = []
    fid = 1
    for gw in range(1, target_gw):
        day_pairs = pairings_by_gw[(gw - 1) % len(pairings_by_gw)]
        for h_club, a_club in day_pairs:
            if drop_club12_early_gws and gw <= 2 and 12 in (h_club, a_club):
                continue
            for cid, opp, home in ((h_club, a_club, True), (a_club, h_club, False)):
                for p_id, p_cid, pos, _ in roster:
                    if p_cid != cid:
                        continue
                    mins = 90.0 if (p_id % 10 != 9 or gw % 2 == 0) else 20.0
                    starts = 1.0 if mins >= 60.0 else 0.0
                    xg_base = (0.35 if pos == 4 else (0.20 if pos == 3 else (0.06 if pos == 2 else 0.0))) * (
                        1.4 if cid <= 4 else (0.7 if cid >= 9 else 1.0)
                    )
                    xg_val = float(max(0.0, xg_base * (1.25 if opp >= 9 else 0.80) + rng.uniform(0.0, 0.15)))
                    xa_val = float(max(0.0, 0.12 if pos in (3, 4) else 0.03))
                    xgc_val = float((1.9 if opp <= 4 else (0.7 if opp >= 9 else 1.2)) * (mins / 90.0))
                    gc_val = int(1 if xgc_val > 1.3 else 0)
                    hist_rows.append(
                        {
                            "player_id": p_id,
                            "fixture_id": fid,
                            "gameweek_id": gw,
                            "opponent_club_id": opp,
                            "was_home": home,
                            "minutes": mins,
                            "starts": starts,
                            "goals_scored": int(xg_val > 0.35),
                            "assists": int(xa_val > 0.10 and (p_id + gw) % 5 == 0),
                            "clean_sheets": int(gc_val == 0 and mins >= 60.0),
                            "goals_conceded": gc_val,
                            "own_goals": 0,
                            "penalties_saved": 0,
                            "penalties_missed": 0,
                            "yellow_cards": 0,
                            "red_cards": 0,
                            "saves": 3 if pos == 1 else 0,
                            "bonus": 1 if (p_id + gw) % 6 == 0 else 0,
                            "bps": 18 if mins >= 60 else 5,
                            "influence": 20.0,
                            "creativity": 18.0 if pos in (3, 4) else 5.0,
                            "threat": 22.0 if pos in (3, 4) else (18.0 if pos == 2 and p_id % 3 == 0 else 4.0),
                            "ict_index": 6.0,
                            "defensive_contribution": 11 if pos == 2 else 4,
                            "expected_goals": xg_val,
                            "expected_assists": xa_val,
                            "expected_goals_conceded": xgc_val,
                        }
                    )
            fid += 1

    extra_roster: list[tuple[int, int, int, float]] = []
    next_pairs = [(1, 12), (2, 11), (3, 10), (4, 9), (5, 8), (6, 7)]
    if add_unseen_club_fixture:
        for cid in (13, 14):
            for slot in range(4):
                pos = 1 if slot == 0 else 2
                extra_roster.append((pid, cid, pos, 0.0))
                pid += 1
        next_pairs.append((13, 14))

    feat_rows: list[dict[str, object]] = []
    full_roster = roster + extra_roster
    for h_club, a_club in next_pairs:
        for cid, opp, home in ((h_club, a_club, True), (a_club, h_club, False)):
            for p_id, p_cid, pos, pen in full_roster:
                if p_cid != cid:
                    continue
                feat_rows.append(
                    {
                        "player_id": p_id,
                        "gameweek_id": target_gw,
                        "fixture_id": fid,
                        "position_id": pos,
                        "club_id": cid,
                        "opponent_id": opp,
                        "is_home": home,
                        "difficulty": 2.0 if opp >= 9 else 4.0,
                        "now_cost": 75 if pos == 4 else (65 if pos == 3 else 45),
                        "chance_of_playing": 100.0,
                        "status": "a",
                        "is_immediate_next_gw": True,
                        "has_availability_snapshot": True,
                        "p_dnp": 0.05,
                        "p_start": 0.85,
                        "p_sub_in": 0.10,
                        "p_dnp_prior": 0.10,
                        "p_start_prior": 0.80,
                        "p_sub_in_prior": 0.10,
                        "xmins_if_start": 84.0,
                        "xmins_if_sub_in": 18.0,
                        "p_60_if_start": 0.95,
                        "p_60_if_sub_in": 0.0,
                        "appearance_probability": 0.95,
                        "avg_mins_3gw": 82.0,
                        "per90_xg": 0.35 if pos == 4 else (0.22 if pos == 3 else (0.08 if pos == 2 else 0.0)),
                        "per90_xa": 0.14 if pos in (3, 4) else 0.03,
                        "per90_threat": 24.0 if pos in (3, 4) else (19.0 if pos == 2 and p_id % 3 == 0 else 5.0),
                        "per90_creativity": 20.0 if pos in (3, 4) else 6.0,
                        "per90_goals": 0.30 if pos == 4 else 0.15,
                        "per90_assists": 0.12 if pos in (3, 4) else 0.02,
                        "per90_goals_conceded": 0.90 if cid <= 4 else 1.70,
                        "per90_defensive_contribution": 10.5 if pos == 2 else 4.0,
                        "per90_saves": 3.2 if pos == 1 else 0.0,
                        "per90_yellow_cards": 0.10,
                        "per90_red_cards": 0.0,
                        "per90_penalties_saved": 0.0,
                        "per90_penalties_missed": 0.0,
                        "per90_own_goals": 0.0,
                        "attack_multiplier": 1.0,
                        "defence_multiplier": 1.0,
                        "penalties_order": pen,
                        "native_rules_version": "2025-26",
                    }
                )
        fid += 1

    return pd.DataFrame(hist_rows), pd.DataFrame(feat_rows)


def test_registry_contract_and_non_inert_gw6() -> None:
    """glm_def_l10_sup_k8 exports expected contract, reconciles components, preserves p_start, and is non-inert."""
    mod = _load_module("test_proto_sched_glm_def_sup", _SUP_PROTO_PATH)
    assert "glm_def_l10_sup_k8" in mod.PROTOTYPES
    assert mod.COMPONENTS["glm_def_l10_sup_k8"] == "xp_clean_sheet"
    assert "glm_def_l10_sup_k8" in mod.FEATURES

    cls = mod.PROTOTYPES["glm_def_l10_sup_k8"]
    assert issubclass(cls, Bundle310All3Model)
    model = cls()
    assert model.name == "glm_def_l10_sup_k8"

    hist_df, feat_df = _synthetic_history_and_features(target_gw=6)
    feat_df.attrs["issue_gameweek"] = 6

    champ = get_model("bundle_310_all3")
    champ.fit(hist_df)
    champ_pred = champ.predict(feat_df, 1)

    model.fit(hist_df)
    pred = model.predict(feat_df, 1)

    assert len(pred) == len(champ_pred)
    assert np.isfinite(pred[["projected_points", "projected_minutes", *LEDGER_COMPONENTS]].to_numpy()).all()
    assert pred["projected_minutes"].between(0.0, 90.0).all()
    np.testing.assert_allclose(
        pred[list(LEDGER_COMPONENTS)].sum(axis=1).to_numpy(),
        pred["projected_points"].to_numpy(),
        atol=1e-4,
        rtol=0.0,
    )
    np.testing.assert_allclose(pred["p_start"].to_numpy(), champ_pred["p_start"].to_numpy(), atol=1e-12)
    max_diff = float((pred["projected_points"] - champ_pred["projected_points"]).abs().max())
    assert max_diff > 1e-4


def test_gw1_to_3_fallback_and_strict_causality() -> None:
    """Matches Champion exactly in GW1-3, rejects >= issue history, and ignores future cutoff perturbations."""
    mod = _load_module("test_proto_sched_glm_def_sup", _SUP_PROTO_PATH)
    cls = mod.PROTOTYPES["glm_def_l10_sup_k8"]

    hist_full, feat_gw3 = _synthetic_history_and_features(target_gw=3)
    hist_gw3 = hist_full[hist_full["gameweek_id"] < 3].copy()
    feat_gw3.attrs["issue_gameweek"] = 3

    champ = get_model("bundle_310_all3")
    champ.fit(hist_gw3)
    champ_gw3 = champ.predict(feat_gw3, 1)

    m3 = cls()
    m3.fit(hist_gw3)
    pred_gw3 = m3.predict(feat_gw3, 1)
    pd.testing.assert_frame_equal(pred_gw3, champ_gw3, check_exact=False, atol=1e-12)

    hist_6, feat_gw6 = _synthetic_history_and_features(target_gw=6)
    feat_gw6.attrs["issue_gameweek"] = 6
    hist_with_future = pd.concat(
        [
            hist_6,
            hist_6[hist_6["gameweek_id"] == 5].assign(
                gameweek_id=6,
                expected_goals=99.0,
                expected_goals_conceded=99.0,
            ),
        ],
        ignore_index=True,
    )
    m_future = cls()
    m_future.fit(hist_with_future)
    with pytest.raises(ValueError, match="History must precede issue Gameweek"):
        m_future.predict(feat_gw6, 1)

    clean = mod._reconstruct_club_history(hist_6, 5)
    pert = mod._reconstruct_club_history(
        hist_6.assign(expected_goals=np.where(hist_6["gameweek_id"] >= 5, 99.0, hist_6["expected_goals"])),
        5,
    )
    pd.testing.assert_frame_equal(clean, pert, check_exact=True)


def test_support_weighted_log_blend_matches_exact_formula_with_asymmetric_n_min() -> None:
    """Blends GLM and Champion rates in log space using w = n_min / (n_min + 8.0)."""
    sup_mod = _load_module("test_proto_sched_glm_def_sup", _SUP_PROTO_PATH)
    base_mod = _load_module("test_proto_sched_glm_def_base", _BASE_GLM_PROTO_PATH)

    hist_df, feat_df = _synthetic_history_and_features(target_gw=6, drop_club12_early_gws=True)
    feat_df.attrs["issue_gameweek"] = 6

    champ = get_model("bundle_310_all3")
    glm_base = base_mod.PROTOTYPES["glm_def_l10"]()
    glm_sup = sup_mod.PROTOTYPES["glm_def_l10_sup_k8"]()

    for m in (champ, glm_base, glm_sup):
        m.fit(hist_df)

    pred_ch = champ.predict(feat_df, 1)
    pred_gl = glm_base.predict(feat_df, 1)
    pred_sup = glm_sup.predict(feat_df, 1)

    # Known completed matches per club from pairings_by_gw with GW1-2 club 12 fixtures dropped:
    # Club 1 missed GW2 but played twice in GW4 (5 matches); club 12 missed GW1-2 (2 matches).
    club_counts = (
        sup_mod._reconstruct_club_history(hist_df, 6).groupby("club_id")["fixture_id"].nunique().to_dict()
    )
    assert club_counts[1] == 5
    assert club_counts[12] == 2
    assert club_counts[1] > club_counts[12]

    def_mask = feat_df["position_id"].isin((1, 2)).to_numpy()
    def_feat = feat_df.loc[def_mask].reset_index(drop=True)
    ch_def = pred_ch.loc[def_mask].reset_index(drop=True)
    gl_def = pred_gl.loc[def_mask].reset_index(drop=True)
    sup_def = pred_sup.loc[def_mask].reset_index(drop=True)

    # Infer exact effective conceded rate from public xp_clean_sheet (p_60_if_sub_in == 0.0).
    cs_scale = ch_def["p_start"].to_numpy() * 4.0 * def_feat["p_60_if_start"].to_numpy()
    mins_ratio = def_feat["xmins_if_start"].to_numpy() / 90.0
    rate_ch = -np.log(ch_def["xp_clean_sheet"].to_numpy() / cs_scale) / mins_ratio
    rate_gl = -np.log(gl_def["xp_clean_sheet"].to_numpy() / cs_scale) / mins_ratio
    rate_sup = -np.log(sup_def["xp_clean_sheet"].to_numpy() / cs_scale) / mins_ratio

    n_own = def_feat["club_id"].map(club_counts).to_numpy(dtype=float)
    n_opp = def_feat["opponent_id"].map(club_counts).to_numpy(dtype=float)
    n_min = np.minimum(n_own, n_opp)
    w = n_min / (n_min + 8.0)
    expected_rate = np.clip(
        np.exp(w * np.log(np.maximum(0.05, rate_gl)) + (1.0 - w) * np.log(np.maximum(0.05, rate_ch))),
        0.15,
        4.50,
    )
    np.testing.assert_allclose(rate_sup, expected_rate, atol=1e-9, rtol=0.0)

    # Confirm asymmetric pair (club 1 has 5 matches, club 12 has 2) uses n_min = 2 (w = 2/10), not n_own = 5.
    c1_vs_c12 = def_feat["club_id"].eq(1).to_numpy()
    assert c1_vs_c12.any()
    wrong_w_c1 = 5.0 / (5.0 + 8.0)
    wrong_rate_c1 = np.exp(
        wrong_w_c1 * np.log(np.maximum(0.05, rate_gl[c1_vs_c12]))
        + (1.0 - wrong_w_c1) * np.log(np.maximum(0.05, rate_ch[c1_vs_c12]))
    )
    assert np.min(np.abs(rate_sup[c1_vs_c12] - wrong_rate_c1)) > 1e-3

    # Blended xp_clean_sheet lies strictly between Champion and frozen GLM wherever their rates differ.
    differ = np.abs(rate_gl - rate_ch) > 1e-3
    assert differ.all()
    low = np.minimum(ch_def["xp_clean_sheet"].to_numpy(), gl_def["xp_clean_sheet"].to_numpy())
    high = np.maximum(ch_def["xp_clean_sheet"].to_numpy(), gl_def["xp_clean_sheet"].to_numpy())
    assert np.all((sup_def["xp_clean_sheet"].to_numpy()[differ] > low[differ]) & (sup_def["xp_clean_sheet"].to_numpy()[differ] < high[differ]))


def test_unseen_club_n_min_zero_and_oracle_passthrough_fallback() -> None:
    """Falls back to Champion when n_min == 0 or when Oracle Participation State columns are present."""
    sup_mod = _load_module("test_proto_sched_glm_def_sup", _SUP_PROTO_PATH)
    cls = sup_mod.PROTOTYPES["glm_def_l10_sup_k8"]

    hist_df, feat_df = _synthetic_history_and_features(target_gw=6, add_unseen_club_fixture=True)
    feat_df.attrs["issue_gameweek"] = 6

    champ = get_model("bundle_310_all3")
    champ.fit(hist_df)
    champ_pred = champ.predict(feat_df, 1)

    model = cls()
    model.fit(hist_df)
    pred = model.predict(feat_df, 1)

    unseen_mask = feat_df["club_id"].isin((13, 14)).to_numpy()
    assert unseen_mask.any()
    pd.testing.assert_frame_equal(
        pred.loc[unseen_mask].reset_index(drop=True),
        champ_pred.loc[unseen_mask].reset_index(drop=True),
        check_exact=False,
        atol=1e-12,
    )
    # Seen clubs remain strictly non-inert on the same slate.
    seen_diff = float((pred.loc[~unseen_mask, "projected_points"] - champ_pred.loc[~unseen_mask, "projected_points"]).abs().max())
    assert seen_diff > 1e-4

    oracle_feat = feat_df.copy()
    oracle_feat["oracle_p_start"] = 1.0
    oracle_feat["oracle_p_sub_in"] = 0.0
    oracle_feat["oracle_p_dnp"] = 0.0
    oracle_feat["oracle_minutes"] = 90.0
    oracle_feat["oracle_p_60"] = 1.0
    oracle_feat.attrs["issue_gameweek"] = 6
    oracle_champ = champ.predict(oracle_feat, 1)
    oracle_sup = model.predict(oracle_feat, 1)
    pd.testing.assert_frame_equal(oracle_sup, oracle_champ, check_exact=False, atol=1e-12)

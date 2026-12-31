"""Unit tests for Map #476 Track 1.2 isolated 4-arm prototypes."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import types

import numpy as np
import pandas as pd
import pytest

from backtesting.walkforward import LEDGER_COMPONENTS
from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model
from models.hold_chase_challenger import (
    _XG_SHARP_FROM,
    _XG_SHARP_SLOPE,
    _XG_TRIM_BELOW,
    _XG_TRIM_FACTOR,
)

PROTO_PATH = Path("docs/research/midseason-champion-bundle-s1/prototypes.py")


def _load_mod() -> types.ModuleType:
    spec = importlib.util.spec_from_file_location("midseason_bundle_proto_test", PROTO_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _synthetic_history(n_gws: int = 5) -> pd.DataFrame:
    rows = []
    # 2 clubs, 22 players per club (2 GK, 6 DEF, 10 MID, 4 FWD) -> >= 200 outfield rows
    rng = np.random.default_rng(42)
    for gw in range(1, n_gws + 1):
        for fid, (c_home, c_away) in ((gw * 10 + 1, (1, 2)),):
            for club, opp, is_home in ((c_home, c_away, True), (c_away, c_home, False)):
                for i in range(22):
                    pid = club * 100 + i
                    pos = 1 if i < 2 else (2 if i < 8 else (3 if i < 18 else 4))
                    mins = 90.0 if (i in (0, 2, 3, 4, 5, 8, 9, 10, 11, 18, 19)) else (20.0 if i in (6, 12, 20) else 0.0)
                    starts = 1.0 if mins >= 60.0 else 0.0
                    xg = float(rng.uniform(0.0, 0.7 if pos == 4 else (0.3 if pos == 3 else 0.05))) if mins > 0 else 0.0
                    xa = float(rng.uniform(0.0, 0.4 if pos in (3, 4) else 0.1)) if mins > 0 else 0.0
                    cbi = float(rng.poisson(5 if pos == 2 else (2 if pos == 3 else 0))) if mins > 0 else 0.0
                    rec = float(rng.poisson(4 if pos in (2, 3) else 1)) if mins > 0 else 0.0
                    dc = cbi + rec
                    saves = float(rng.poisson(3)) if (pos == 1 and mins > 0) else 0.0
                    goals = float(rng.binomial(1, min(0.8, xg)))
                    assists = float(rng.binomial(1, min(0.8, xa + 0.15 * xg)))
                    rows.append(
                        {
                            "player_id": pid,
                            "fixture_id": fid,
                            "gameweek_id": gw,
                            "opponent_club_id": opp,
                            "was_home": is_home,
                            "minutes": mins,
                            "starts": starts,
                            "goals_scored": goals,
                            "assists": assists,
                            "clean_sheets": 1.0 if (mins >= 60 and gw % 3 == 0) else 0.0,
                            "goals_conceded": 0.0 if (gw % 3 == 0) else (1.0 if mins > 0 else 0.0),
                            "expected_goals": xg,
                            "expected_assists": xa,
                            "expected_goals_conceded": 0.9 if mins > 0 else 0.0,
                            "threat": xg * 45.0,
                            "creativity": xa * 60.0,
                            "defensive_contribution": dc,
                            "clearances_blocks_interceptions": cbi,
                            "recoveries": rec,
                            "key_passes": xa * 4.0,
                            "total_shots": xg * 6.0,
                            "shots_on_target": xg * 2.5,
                            "fouls": 1.0 if mins > 0 else 0.0,
                            "fouls_won": 1.5 if (pos == 4 and mins > 0) else 0.5 if mins > 0 else 0.0,
                            "saves": saves,
                            "bonus": 3.0 if (i == 18 and mins > 0) else 0.0,
                            "bps": 28.0 if (i == 18 and mins > 0) else (14.0 if mins >= 60 else 4.0 if mins > 0 else 0.0),
                            "yellow_cards": 0.0,
                            "red_cards": 0.0,
                            "penalties_saved": 1.0 if (pid == 100 and gw == 2) else 0.0,
                            "penalties_missed": 0.0,
                            "own_goals": 1.0 if (pid == 102 and gw == 3) else 0.0,
                        }
                    )
    return pd.DataFrame(rows)


def _synthetic_features(target_gw: int = 6) -> pd.DataFrame:
    rows = []
    for club, opp, is_home in ((1, 2, True), (2, 1, False)):
        for i in range(22):
            pid = club * 100 + i
            pos = 1 if i < 2 else (2 if i < 8 else (3 if i < 18 else 4))
            is_star_fwd = pid == 118
            rows.append(
                {
                    "player_id": pid,
                    "fixture_id": target_gw * 10 + 1,
                    "gameweek_id": target_gw,
                    "position_id": pos,
                    "club_id": club,
                    "opponent_id": opp,
                    "is_home": is_home,
                    "difficulty": 3.0,
                    "attack_multiplier": 1.0,
                    "defence_multiplier": 1.0,
                    "per90_xg": 0.90 if is_star_fwd else (0.35 if pos == 4 else (0.20 if pos == 3 else 0.05)),
                    "per90_xa": 0.12 if pos in (3, 4) else 0.05,
                    "per90_threat": 40.0 if is_star_fwd else 15.0,
                    "per90_creativity": 20.0,
                    "per90_goals": 0.85 if is_star_fwd else 0.2,
                    "per90_assists": 0.15,
                    "per90_goals_conceded": 1.2,
                    "per90_defensive_contribution": 8.0 if pos in (2, 3) else 3.0,
                    "per90_saves": 3.5 if pos == 1 else 0.0,
                    "per90_penalties_saved": 0.25 if pid == 100 else 0.0,
                    "per90_own_goals": 0.20 if pid == 102 else 0.0,
                    "per90_yellow_cards": 0.1,
                    "per90_red_cards": 0.0,
                    "per90_penalties_missed": 0.0,
                    "per90_shots": 4.0 if is_star_fwd else 1.5,
                    "per90_shots_on_target": 2.0 if is_star_fwd else 0.5,
                    "per90_cbi": 6.0 if pos == 2 else 2.0,
                    "per90_recoveries": 4.0 if pos in (2, 3) else 1.0,
                    "per90_key_passes": 1.5 if pos == 3 else 0.5,
                    "per90_fouls": 1.0,
                    "per90_fouls_won": 2.0 if pos == 4 else 0.8,
                    "penalties_order": 1.0 if is_star_fwd else 0.0,
                    "xmins_if_start": 88.0 if is_star_fwd else 80.0,
                    "xmins_if_sub_in": 18.0,
                    "p_start": 0.90 if i in (0, 2, 3, 4, 5, 8, 9, 10, 11, 18, 19) else 0.15,
                    "p_sub_in": 0.05 if i in (0, 2, 3, 4, 5, 8, 9, 10, 11, 18, 19) else 0.25,
                    "p_dnp": 0.05 if i in (0, 2, 3, 4, 5, 8, 9, 10, 11, 18, 19) else 0.60,
                    "p_60_if_start": 0.95,
                    "p_60_if_sub_in": 0.0,
                    "chance_of_playing": 100.0,
                    "avg_mins_3gw": 80.0,
                    "appearance_probability": 0.95,
                    "native_rules_version": "2025-26",
                }
            )
    return pd.DataFrame(rows)


def test_invert_holdchase_xg_exact() -> None:
    mod = _load_mod()
    for x in (0.0, 0.03, 0.09, 0.10, 0.25, 0.45, 0.60, 0.89, 0.90, 1.35):
        sharp = (
            1.0 + _XG_SHARP_SLOPE * min(1.0, max(0.0, (x - _XG_SHARP_FROM) / _XG_SHARP_FROM))
            if x >= _XG_TRIM_BELOW
            else _XG_TRIM_FACTOR
        )
        y = max(0.0, x * sharp)
        assert np.isclose(mod._invert_holdchase_xg(y), x, atol=1e-10), x


def test_all_variants_reconcile_and_oracle_passthrough() -> None:
    mod = _load_mod()
    hist = _synthetic_history(5)
    feat = _synthetic_features(6)

    champ = GlmDefL10SupK8Model()
    champ.fit(hist)
    champ_pred = champ.predict(feat, 1)

    # Oracle columns
    oracle_feat = feat.copy()
    oracle_feat["oracle_p_start"] = oracle_feat["p_start"]
    oracle_feat["oracle_p_sub_in"] = oracle_feat["p_sub_in"]
    oracle_feat["oracle_p_dnp"] = oracle_feat["p_dnp"]
    oracle_feat["oracle_minutes"] = np.where(oracle_feat["p_start"] > 0.5, 90.0, 10.0)
    oracle_feat["oracle_p_60"] = np.where(oracle_feat["p_start"] > 0.5, 1.0, 0.0)
    champ_oracle = champ.predict(oracle_feat, 1)

    for vname, cls in mod.PROTOTYPES.items():
        m = cls()
        m.fit(hist)
        pred = m.predict(feat, 1)
        assert len(pred) == len(champ_pred), vname
        assert np.isfinite(pred[["projected_points", "projected_minutes", *LEDGER_COMPONENTS]].to_numpy()).all(), vname
        comp_sum = pred[list(LEDGER_COMPONENTS)].sum(axis=1)
        assert np.allclose(comp_sum, pred["projected_points"], atol=1e-6), vname
        # Ensure star forward xmins_if_start <= 90 and goals reduced on calibrated arm2_cal_rate*
        if vname.startswith("arm2_cal_rate"):
            assert float(pred["xmins_if_start"].max()) <= 90.0 + 1e-9, vname
            # Star forward goals reduced vs uncalibrated Champion
            c_g = float(champ_pred.loc[champ_pred["player_id"] == 118, "xp_goals"].item())
            v_g = float(pred.loc[pred["player_id"] == 118, "xp_goals"].item())
            assert v_g < c_g, (vname, v_g, c_g)
        # Ensure arm3 does NOT touch outfield own_goals
        if vname == "arm3_gk_saves_pen_midcs":
            assert np.allclose(
                pred.loc[pred["player_id"] == 102, "xp_own_goals"],
                champ_pred.loc[champ_pred["player_id"] == 102, "xp_own_goals"],
            )
            gk_pen_c = float(champ_pred.loc[champ_pred["player_id"] == 100, "xp_penalties_saved"].item())
            gk_pen_v = float(pred.loc[pred["player_id"] == 100, "xp_penalties_saved"].item())
            assert gk_pen_v < gk_pen_c
        # Exact Oracle pass-through
        v_oracle = m.predict(oracle_feat, 1)
        assert np.allclose(v_oracle["projected_points"], champ_oracle["projected_points"], atol=1e-10), vname


def test_gw1_3_fallback_and_non_zero_effects() -> None:
    mod = _load_mod()
    hist_short = _synthetic_history(2)
    feat_gw3 = _synthetic_features(3)
    champ = GlmDefL10SupK8Model()
    champ.fit(hist_short)
    c_pred = champ.predict(feat_gw3, 1)
    for vname in ("arm1_bonus_adr86_a30", "arm2_cal_rate_ast86_full"):
        m = mod.PROTOTYPES[vname]()
        m.fit(hist_short)
        v_pred = m.predict(feat_gw3, 1)
        assert np.isfinite(v_pred["projected_points"].to_numpy()).all()
        if vname == "arm1_bonus_adr86_a30":
            # Bonus bugfix changes GK bonus even with short history
            assert not np.allclose(v_pred["xp_bonus"], c_pred["xp_bonus"])


def test_admitted_history_fills_missing_adr86_optional_cols(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Gap 1: _admitted_history fills missing ADR 0086 optional cols with 0, rejects missing core cols."""
    from hashlib import sha256

    ideation_dir = str(Path("docs/research/candidate-ideation").resolve())
    if ideation_dir not in sys.path:
        sys.path.insert(0, ideation_dir)
    import historical_replay_inputs as hri

    schema = pd.DataFrame(
        {
            "player_id": pd.Series(dtype="int64"),
            "fixture_id": pd.Series(dtype="int64"),
            "gameweek_id": pd.Series(dtype="int64"),
            "opponent_club_id": pd.Series(dtype="int64"),
            "was_home": pd.Series(dtype="bool"),
            "minutes": pd.Series(dtype="int64"),
            "expected_goals": pd.Series(dtype="str"),
            "total_shots": pd.Series(dtype="int64"),
            "shots_on_target": pd.Series(dtype="int64"),
            "key_passes": pd.Series(dtype="int64"),
            "interceptions": pd.Series(dtype="int64"),
            "fouls": pd.Series(dtype="int64"),
            "fouls_won": pd.Series(dtype="int64"),
        }
    )

    csv_ok = (
        "element,fixture,GW,opponent_team,was_home,minutes,expected_goals,round\n"
        "10,101,1,2,True,90,0.25,1\n"
    ).encode()
    rel_ok = "outcomes/gw1_ok.csv"
    path_ok = tmp_path / rel_ok
    path_ok.parent.mkdir(parents=True, exist_ok=True)
    path_ok.write_bytes(csv_ok)
    manifest_ok = {
        "origins": [
            {
                "gw": 1,
                "deadline_utc": "2025-08-15T17:30:00+00:00",
                "settled_outcomes": {
                    "historical_performance_ready_by_next_gw": True,
                    "finalized_at_utc": "2025-08-20T00:00:00+00:00",
                    "local_relpath": rel_ok,
                    "blob_sha256": sha256(csv_ok).hexdigest(),
                },
            },
            {"gw": 2, "deadline_utc": "2025-08-22T17:30:00+00:00"},
        ]
    }
    monkeypatch.setattr(hri, "MIRROR_ROOT", tmp_path)
    out = hri._admitted_history(2, manifest_ok, schema)
    assert list(out.columns) == list(schema.columns)
    assert len(out) == 1
    for col in ("total_shots", "shots_on_target", "key_passes", "interceptions", "fouls", "fouls_won"):
        assert int(out[col].iloc[0]) == 0
        assert str(out[col].dtype) == "int64"

    # Core column missing MUST still raise KeyError
    csv_bad = (
        "element,fixture,GW,opponent_team,was_home,minutes,round\n"
        "10,101,1,2,True,90,1\n"
    ).encode()
    rel_bad = "outcomes/gw1_bad.csv"
    (tmp_path / rel_bad).write_bytes(csv_bad)
    manifest_bad = {
        "origins": [
            {
                "gw": 1,
                "deadline_utc": "2025-08-15T17:30:00+00:00",
                "settled_outcomes": {
                    "historical_performance_ready_by_next_gw": True,
                    "finalized_at_utc": "2025-08-20T00:00:00+00:00",
                    "local_relpath": rel_bad,
                    "blob_sha256": sha256(csv_bad).hexdigest(),
                },
            },
            {"gw": 2, "deadline_utc": "2025-08-22T17:30:00+00:00"},
        ]
    }
    with pytest.raises(KeyError, match="expected_goals"):
        hri._admitted_history(2, manifest_bad, schema)


def test_fit_baseline_bps_requires_all_six_adr86_cols() -> None:
    """Gap 2: partial GW4-7 ADR 0086 history must fall back to player EB residual BPS, not fit Ridge."""
    mod = _load_mod()
    hist_full = _synthetic_history(8)
    feat = _synthetic_features(9)
    positions = mod._position_map(feat)

    # Partial history: CBI non-zero, other ADR 0086 ridge cols zeroed out
    hist_partial = hist_full.copy()
    for col in ("key_passes", "shots_on_target", "fouls", "fouls_won"):
        hist_partial[col] = 0.0

    m_partial = mod.Arm1BonusAdr86A30()
    m_partial.fit(hist_partial)
    m_partial._fit_baseline_bps(m_partial._ext_hist, positions)
    assert m_partial._bps_ridge_models == {}
    assert len(m_partial._player_res_bps_90) > 0

    # Full history: all 6 ADR 0086 ridge cols populated -> fits Ridge models
    m_full = mod.Arm1BonusAdr86A30()
    m_full.fit(hist_full)
    m_full._fit_baseline_bps(m_full._ext_hist, positions)
    assert len(m_full._bps_ridge_models) > 0


def test_arm1_true_gc_lambda_uses_glm_blended_rate() -> None:
    """Gap 3: true_gc_lambda on GK/DEF must match GLM-blended per90_goals_conceded, not raw."""
    import math

    mod = _load_mod()
    hist = _synthetic_history(5)
    feat = _synthetic_features(6)
    # Give GK (pid=100) a high raw per90_goals_conceded so GLM blend diverges sharply from raw
    feat.loc[feat["player_id"] == 100, "per90_goals_conceded"] = 2.0

    m = mod.Arm1BonusBugfix()
    m.fit(hist)
    m._use_arms_for_predict = True
    m._def_glm_rates = {(100, 61): 0.5}
    m._club_match_counts = {1: 12, 2: 12}

    row = feat.loc[feat["player_id"] == 100].iloc[0]
    comps = m._project_event_components(row, "GK", 90.0, clean_sheet_minutes=90.0, p_sixty_mins=1.0)
    expected_lambda = -math.log(max(1e-12, comps["xp_clean_sheet"] / 4.0))
    assert np.isclose(comps["true_gc_lambda"], expected_lambda, atol=1e-9), (
        comps["true_gc_lambda"],
        expected_lambda,
    )
    # Sanity check: must differ markedly from raw 2.0
    assert abs(comps["true_gc_lambda"] - 2.0) > 0.5


def test_defence_multiplier_fdr_fallback_matches_metrics_component() -> None:
    """Gap 4: missing/NaN defence_multiplier with difficulty=5.0 must fall back to max(0.2, 5.0/3.0)."""
    mod = _load_mod()
    hist = _synthetic_history(5)
    feat = _synthetic_features(6)
    feat["difficulty"] = 5.0
    feat_nan = feat.copy()
    feat_nan["defence_multiplier"] = np.nan
    feat_explicit = feat.copy()
    feat_explicit["defence_multiplier"] = 5.0 / 3.0

    for vname in ("arm1_bonus_bugfix", "arm4_dc_split_k180_r20"):
        m_nan = mod.PROTOTYPES[vname]()
        m_nan.fit(hist)
        p_nan = m_nan.predict(feat_nan, 1)
        m_exp = mod.PROTOTYPES[vname]()
        m_exp.fit(hist)
        p_exp = m_exp.predict(feat_explicit, 1)
        assert np.allclose(p_nan["xp_bonus"], p_exp["xp_bonus"], atol=1e-10), vname
        assert np.allclose(p_nan["xp_defcon"], p_exp["xp_defcon"], atol=1e-10), vname
        assert np.allclose(p_nan["projected_points"], p_exp["projected_points"], atol=1e-10), vname


def test_arm2_ast86_orthogonality_zero_gk_bleed_and_zero_opta_bps() -> None:
    """Gap 5: Arm2CalRateAst86Full must not bleed Arm 1 GK bonus fixes or inflate Opta BPS for ast86."""
    mod = _load_mod()
    hist = _synthetic_history(5)
    feat = _synthetic_features(6)

    m_base = mod.Arm2CalRate()
    m_base.fit(hist)
    p_base = m_base.predict(feat, 1)

    m_ast = mod.Arm2CalRateAst86Full()
    m_ast.fit(hist)
    p_ast = m_ast.predict(feat, 1)

    assert m_ast._fix_bonus_bugs is False
    # Zero Arm 1 GK saves/lambda_gc bonus bleed: GK xp_bonus must match Arm2CalRate closely
    gk_base = p_base.loc[p_base["player_id"].isin((100, 101, 200, 201)), "xp_bonus"].to_numpy()
    gk_ast = p_ast.loc[p_ast["player_id"].isin((100, 101, 200, 201)), "xp_bonus"].to_numpy()
    assert np.allclose(gk_ast, gk_base, atol=1e-9), (gk_ast, gk_base)

    # Verify _project_event_components tracks opta_assists_qty independently without adding 9*delta_ast to xbps
    m_ast._use_arms_for_predict = True
    positions = mod._position_map(feat)
    m_ast._fit_ast86_spillover(m_ast._ext_hist, positions)
    # Inject a deterministic positive spillover model for FWD so test is non-trivial
    m_ast._ast86_models[4] = (np.array([0.2, 0.0, 0.0, 0.0]), np.zeros(3), np.ones(3))
    fwd_row = feat.loc[feat["player_id"] == 118].iloc[0]
    c_ast = m_ast._project_event_components(fwd_row, "F", 90.0, clean_sheet_minutes=90.0, p_sixty_mins=1.0)
    m_base._use_arms_for_predict = True
    c_base = m_base._project_event_components(fwd_row, "F", 90.0, clean_sheet_minutes=90.0, p_sixty_mins=1.0)
    assert c_ast["xp_assists"] > c_base["xp_assists"]
    assert np.isclose(c_ast["opta_assists_qty"], c_base["xp_assists"] / 3.0, atol=1e-10)
    assert np.isclose(c_ast["xbps"], c_base["xbps"], atol=1e-10)


def test_arm2_cal_rate_cancels_ceiling_tilt_exact() -> None:
    """Gap 6: Arm2CalRate must cancel HoldChase's 1.04 ceiling tilt cleanly for 88.0 and 90.0."""
    mod = _load_mod()
    hist = _synthetic_history(5)
    feat = _synthetic_features(6)
    feat.loc[feat["player_id"] == 118, "xmins_if_start"] = 88.0
    feat.loc[feat["player_id"] == 119, "per90_xg"] = 0.90
    feat.loc[feat["player_id"] == 119, "xmins_if_start"] = 90.0

    m = mod.Arm2CalRate()
    m.fit(hist)
    pred = m.predict(feat, 1)
    assert np.isclose(pred.loc[pred["player_id"] == 118, "xmins_if_start"].item(), 88.0, atol=1e-9)
    assert np.isclose(pred.loc[pred["player_id"] == 119, "xmins_if_start"].item(), 90.0, atol=1e-9)
    assert float(pred["xmins_if_start"].max()) <= 90.0 + 1e-12


def test_arm2_ast86_half_only_isolated() -> None:
    """Arm2Ast86HalfOnly must isolate fantasy-assist spillover with zero goal/GK-bonus/mins bleed."""
    mod = _load_mod()
    hist = _synthetic_history(5)
    feat = _synthetic_features(6)

    champ = GlmDefL10SupK8Model()
    champ.fit(hist)
    c_pred = champ.predict(feat, 1)

    m = mod.PROTOTYPES["arm2_ast86_half_only"]()
    m.fit(hist)
    v_pred = m.predict(feat, 1)

    assert np.allclose(v_pred["xp_goals"], c_pred["xp_goals"], atol=1e-10)
    assert np.allclose(v_pred["xmins_if_start"], c_pred["xmins_if_start"], atol=1e-10)
    gk_mask = feat["position_id"].to_numpy() == 1
    assert np.allclose(v_pred.loc[gk_mask, "xp_bonus"], c_pred.loc[gk_mask, "xp_bonus"], atol=1e-10)
    assert np.allclose(v_pred[list(LEDGER_COMPONENTS)].sum(axis=1), v_pred["projected_points"], atol=1e-6)

    # Inject deterministic positive spillover on FWD -> raises xp_assists without inflating xbps by 9*delta_ast
    m._use_arms_for_predict = True
    fwd_row = feat.loc[feat["player_id"] == 118].iloc[0]
    m._ast86_models = {}
    c_base = m._project_event_components(fwd_row, "F", 90.0, clean_sheet_minutes=90.0, p_sixty_mins=1.0)
    m._ast86_models[4] = (np.array([0.2, 0.0, 0.0, 0.0]), np.zeros(3), np.ones(3))
    c_ast = m._project_event_components(fwd_row, "F", 90.0, clean_sheet_minutes=90.0, p_sixty_mins=1.0)
    assert c_ast["xp_assists"] > c_base["xp_assists"]
    assert np.isclose(c_ast["opta_assists_qty"], c_base["xp_assists"] / 3.0, atol=1e-10)
    assert np.isclose(c_ast["xbps"], c_base["xbps"], atol=1e-10)

    # Oracle pass-through
    oracle_feat = feat.copy()
    oracle_feat["oracle_p_start"] = oracle_feat["p_start"]
    oracle_feat["oracle_p_sub_in"] = oracle_feat["p_sub_in"]
    oracle_feat["oracle_p_dnp"] = oracle_feat["p_dnp"]
    oracle_feat["oracle_minutes"] = np.where(oracle_feat["p_start"] > 0.5, 90.0, 10.0)
    oracle_feat["oracle_p_60"] = np.where(oracle_feat["p_start"] > 0.5, 1.0, 0.0)
    assert np.allclose(m.predict(oracle_feat, 1)["projected_points"], champ.predict(oracle_feat, 1)["projected_points"], atol=1e-10)


def test_arm3_mid_cs_glm_only_isolated() -> None:
    """Arm3MidCsGlmOnly must isolate MID CS GLM with zero GK saves/pen-saved bleed."""
    mod = _load_mod()
    hist = _synthetic_history(5)
    feat = _synthetic_features(6)

    champ = GlmDefL10SupK8Model()
    champ.fit(hist)
    c_pred = champ.predict(feat, 1)

    m = mod.PROTOTYPES["arm3_mid_cs_glm_only"]()
    m.fit(hist)
    v_pred = m.predict(feat, 1)

    assert np.allclose(v_pred["xp_saves"], c_pred["xp_saves"], atol=1e-10)
    assert np.allclose(v_pred["xp_penalties_saved"], c_pred["xp_penalties_saved"], atol=1e-10)
    assert np.allclose(v_pred[list(LEDGER_COMPONENTS)].sum(axis=1), v_pred["projected_points"], atol=1e-6)

    # Divergent _mid_glm_rates alters MID xp_clean_sheet
    m._use_arms_for_predict = True
    m._mid_glm_rates = {(108, 61): 0.4}
    m._mid_club_counts = {1: 12, 2: 12}
    mid_row = feat.loc[feat["player_id"] == 108].iloc[0]
    c_mid_v = m._project_event_components(mid_row, "M", 90.0, clean_sheet_minutes=90.0, p_sixty_mins=1.0)
    m_base = mod.Arm3MidCsGlmOnly()
    m_base.fit(hist)
    m_base._use_arms_for_predict = True
    m_base._mid_glm_rates = {}
    c_mid_c = m_base._project_event_components(mid_row, "M", 90.0, clean_sheet_minutes=90.0, p_sixty_mins=1.0)
    assert c_mid_v["xp_clean_sheet"] > c_mid_c["xp_clean_sheet"]

    # Oracle pass-through
    oracle_feat = feat.copy()
    oracle_feat["oracle_p_start"] = oracle_feat["p_start"]
    oracle_feat["oracle_p_sub_in"] = oracle_feat["p_sub_in"]
    oracle_feat["oracle_p_dnp"] = oracle_feat["p_dnp"]
    oracle_feat["oracle_minutes"] = np.where(oracle_feat["p_start"] > 0.5, 90.0, 10.0)
    oracle_feat["oracle_p_60"] = np.where(oracle_feat["p_start"] > 0.5, 1.0, 0.0)
    assert np.allclose(m.predict(oracle_feat, 1)["projected_points"], champ.predict(oracle_feat, 1)["projected_points"], atol=1e-10)


def test_bundle_prototypes_parity_and_invariants() -> None:
    """Self-contained bundle_prototypes.py must match prototypes.py exactly and satisfy contracts."""
    b_path = Path("docs/research/midseason-champion-bundle-s1/bundle_prototypes.py")
    spec = importlib.util.spec_from_file_location("midseason_bundle_micro_test", b_path)
    assert spec is not None and spec.loader is not None
    bmod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = bmod
    spec.loader.exec_module(bmod)

    mod = _load_mod()
    hist = _synthetic_history(8)
    feat = _synthetic_features(9)
    hist_short = _synthetic_history(2)
    feat_gw3 = _synthetic_features(3)

    champ = GlmDefL10SupK8Model()
    champ.fit(hist)
    oracle_feat = feat.copy()
    oracle_feat["oracle_p_start"] = oracle_feat["p_start"]
    oracle_feat["oracle_p_sub_in"] = oracle_feat["p_sub_in"]
    oracle_feat["oracle_p_dnp"] = oracle_feat["p_dnp"]
    oracle_feat["oracle_minutes"] = np.where(oracle_feat["p_start"] > 0.5, 90.0, 10.0)
    oracle_feat["oracle_p_60"] = np.where(oracle_feat["p_start"] > 0.5, 1.0, 0.0)
    champ_oracle = champ.predict(oracle_feat, 1)

    combos = (
        ("bundle_saves_ast86", True, 0.5, False),
        ("bundle_saves_bugfix", True, 0.0, True),
        ("bundle_ast86_bugfix", False, 0.5, True),
        ("bundle_saves_ast86_bugfix", True, 0.5, True),
    )
    for vname, saves, ast_s, bugfix in combos:
        bm = bmod.PROTOTYPES[vname]()
        bm.fit(hist)
        b_pred = bm.predict(feat, 1)

        ref = mod.MidseasonBundleModel(
            variant_name=vname,
            gk_saves_k1800=saves,
            ast86_spill_scale=ast_s,
            fix_bonus_bugs=bugfix,
        )
        ref.fit(hist)
        r_pred = ref.predict(feat, 1)

        assert np.isfinite(b_pred[["projected_points", "projected_minutes", *LEDGER_COMPONENTS]].to_numpy()).all(), vname
        assert np.allclose(b_pred[list(LEDGER_COMPONENTS)].sum(axis=1), b_pred["projected_points"], atol=1e-6), vname
        for col in ("projected_points", "projected_minutes", *LEDGER_COMPONENTS):
            assert np.allclose(b_pred[col], r_pred[col], atol=1e-10), (vname, col)

        assert np.allclose(bm.predict(oracle_feat, 1)["projected_points"], champ_oracle["projected_points"], atol=1e-10), vname

        bm_short = bmod.PROTOTYPES[vname]()
        bm_short.fit(hist_short)
        s_pred = bm_short.predict(feat_gw3, 1)
        assert np.isfinite(s_pred["projected_points"].to_numpy()).all(), vname

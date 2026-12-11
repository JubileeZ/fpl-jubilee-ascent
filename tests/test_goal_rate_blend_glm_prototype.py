"""Focused seam tests for the isolated blended Goal-rate GLM prototype."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from types import ModuleType
from typing import cast

import numpy as np
import pandas as pd

from models.calibrated_matchup_hybrid import CalibratedMatchupHybridModel
from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model
from models.scoring_matrix import event_points

ROOT = Path(__file__).resolve().parents[1]
PROTO_PATH = ROOT / "docs/research/goals-rate-blend-glm/prototypes/goal_rate_blend_glm/prototypes.py"
SMOKE_PATH = ROOT / ".agents/skills/explore-candidate/smoke.py"


def _load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _build_panel(
    target_gw: int = 6,
    *,
    include_penalties_order: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Create a multi-club causal synthetic history + target-GW Feature Contract."""
    rng = np.random.default_rng(7)
    clubs = list(range(1, 13))
    roster: list[tuple[int, int, int, float]] = []
    pid = 1
    for cid in clubs:
        for slot in range(10):
            pos = 1 if slot <= 1 else (2 if slot <= 5 else (3 if slot <= 8 else 4))
            pen = 1.0 if (pos == 4 and cid <= 4) else 0.0
            roster.append((pid, cid, pos, pen))
            pid += 1

    pairings = [
        [(1, 2), (3, 4), (5, 6), (7, 8), (9, 10), (11, 12)],
        [(2, 3), (4, 5), (6, 7), (8, 9), (10, 11), (12, 1)],
        [(1, 4), (2, 5), (3, 6), (7, 10), (8, 11), (9, 12)],
        [(4, 6), (5, 7), (1, 8), (2, 9), (3, 10), (11, 12)],
        [(6, 8), (7, 9), (10, 12), (2, 11), (3, 5), (4, 1)],
    ]
    hist_rows: list[dict[str, object]] = []
    fid = 1
    for gw in range(1, target_gw):
        for h_club, a_club in pairings[(gw - 1) % len(pairings)]:
            for cid, opp, home in ((h_club, a_club, True), (a_club, h_club, False)):
                for p_id, p_cid, pos, _ in roster:
                    if p_cid != cid:
                        continue
                    slot_mod = p_id % 10
                    mins = 85.0 if slot_mod not in (8, 9) else (45.0 if slot_mod == 8 else 20.0)
                    starts = 1.0 if mins >= 45.0 else 0.0
                    xg_base = 0.32 if pos == 4 else (0.18 if pos == 3 else (0.05 if pos == 2 else 0.0))
                    xg_val = float(max(0.0, xg_base * (1.3 if opp >= 9 else 0.8) + rng.uniform(0.0, 0.12)))
                    goals_val = int(xg_val > 0.28)
                    hist_rows.append(
                        {
                            "player_id": p_id,
                            "fixture_id": fid,
                            "gameweek_id": gw,
                            "opponent_club_id": opp,
                            "was_home": home,
                            "minutes": mins,
                            "starts": starts,
                            "goals_scored": goals_val,
                            "assists": int(pos in (3, 4) and (p_id + gw) % 5 == 0),
                            "clean_sheets": int(opp >= 9 and mins >= 60.0),
                            "goals_conceded": int(opp < 9),
                            "own_goals": 0,
                            "penalties_saved": 0,
                            "penalties_missed": 0,
                            "yellow_cards": 0,
                            "red_cards": 0,
                            "saves": 3 if pos == 1 else 0,
                            "bonus": 0,
                            "bps": 18 if mins >= 60.0 else 6,
                            "influence": 15.0,
                            "creativity": 16.0 if pos in (3, 4) else 5.0,
                            "threat": 28.0 if pos in (3, 4) else (19.0 if pos == 2 and p_id % 3 == 0 else 4.0),
                            "ict_index": 5.0,
                            "defensive_contribution": 10 if pos == 2 else 3,
                            "expected_goals": xg_val,
                            "expected_assists": 0.10 if pos in (3, 4) else 0.02,
                            "expected_goals_conceded": 1.6 if opp <= 4 else 0.9,
                        }
                    )
            fid += 1

    feat_rows: list[dict[str, object]] = []
    for h_club, a_club in [(1, 12), (2, 11), (3, 10), (4, 9), (5, 8), (6, 7)]:
        for cid, opp, home in ((h_club, a_club, True), (a_club, h_club, False)):
            for p_id, p_cid, pos, pen in roster:
                if p_cid != cid:
                    continue
                row: dict[str, object] = {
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
                    "per90_xg": 0.35 if pos == 4 else (0.20 if pos == 3 else (0.07 if pos == 2 else 0.0)),
                    "per90_xa": 0.12 if pos in (3, 4) else 0.03,
                    "per90_threat": 26.0 if pos in (3, 4) else (19.0 if pos == 2 and p_id % 3 == 0 else 5.0),
                    "per90_creativity": 18.0 if pos in (3, 4) else 5.0,
                    "per90_goals": 0.30 if pos == 4 else 0.12,
                    "per90_assists": 0.10 if pos in (3, 4) else 0.02,
                    "per90_goals_conceded": 1.0 if cid <= 4 else 1.6,
                    "per90_defensive_contribution": 10.0 if pos == 2 else 3.0,
                    "per90_saves": 3.0 if pos == 1 else 0.0,
                    "per90_yellow_cards": 0.10,
                    "per90_red_cards": 0.0,
                    "per90_penalties_saved": 0.0,
                    "per90_penalties_missed": 0.0,
                    "per90_own_goals": 0.0,
                    "attack_multiplier": 1.0,
                    "defence_multiplier": 1.0,
                    "native_rules_version": "2025-26",
                }
                if include_penalties_order:
                    row["penalties_order"] = pen
                feat_rows.append(row)
        fid += 1

    return pd.DataFrame(hist_rows), pd.DataFrame(feat_rows)


def test_static_audit_passes_and_manifest_complete() -> None:
    """Prototype passes static leakage/manifest audit without referencing terminal columns."""
    smoke = _load_module("smoke_audit_mod", SMOKE_PATH)
    proto_mod = _load_module("goal_rate_proto_mod", PROTO_PATH)
    source = PROTO_PATH.read_text()

    assert "penalties_order" not in source
    assert smoke.audit(PROTO_PATH, proto_mod) == []
    assert getattr(proto_mod, "COMPONENTS", None) == {"goal_rate_blend_l10": "xp_goals"}

    hist_df, feat_df = _build_panel(target_gw=6)
    hist_snap = hist_df.copy()
    feat_snap = feat_df.copy()
    model = proto_mod.PROTOTYPES["goal_rate_blend_l10"]()
    model.fit(hist_df)
    _ = model.predict(feat_df, 1)
    pd.testing.assert_frame_equal(hist_df, hist_snap)
    pd.testing.assert_frame_equal(feat_df, feat_snap)


def test_penalty_isolation_preserved_without_reading_terminal_column() -> None:
    """Delegate penalty isolation through parent seam when penalties_order exists and omit cleanly otherwise."""
    proto_mod = _load_module("goal_rate_proto_mod", PROTO_PATH)
    hist_df, feat_df = _build_panel(target_gw=6, include_penalties_order=True)

    # Make two identical FWDs in club 1 (fixture against club 12): one penalty taker, one non-taker.
    c1_fwds = feat_df.index[(feat_df["club_id"] == 1) & (feat_df["position_id"] == 4)].tolist()
    if len(c1_fwds) < 2:
        # Promote a club-1 MID slot to identical FWD row to compare directly in the same fixture.
        c1_mids = feat_df.index[(feat_df["club_id"] == 1) & (feat_df["position_id"] == 3)].tolist()
        feat_df.loc[c1_mids[0], "position_id"] = 4
        c1_fwds.append(c1_mids[0])
    pen_idx, open_idx = c1_fwds[0], c1_fwds[1]
    for col in ("per90_xg", "per90_threat", "per90_goals", "p_start", "p_sub_in", "p_dnp", "xmins_if_start", "xmins_if_sub_in"):
        feat_df.loc[open_idx, col] = feat_df.loc[pen_idx, col]
    feat_df.loc[[pen_idx, open_idx], "per90_xg"] = 0.35
    feat_df.loc[pen_idx, "penalties_order"] = 1.0
    feat_df.loc[open_idx, "penalties_order"] = 0.0

    # Ensure both players have identical history so GLM multipliers & finishing offsets match.
    pen_pid = int(feat_df.loc[pen_idx, "player_id"])
    open_pid = int(feat_df.loc[open_idx, "player_id"])
    hist_open = hist_df.loc[hist_df["player_id"] == pen_pid].copy()
    hist_open["player_id"] = open_pid
    hist_df = pd.concat([hist_df.loc[hist_df["player_id"] != open_pid], hist_open], ignore_index=True)

    # Force a clear non-unit GLM multiplier by scaling up goals & xG in home fixtures.
    home_mask = hist_df["was_home"].astype(bool)
    hist_df.loc[home_mask, "goals_scored"] = hist_df.loc[home_mask, "goals_scored"] + 2
    hist_df.loc[home_mask, "expected_goals"] = hist_df.loc[home_mask, "expected_goals"] + 1.2

    model = proto_mod.PROTOTYPES["goal_rate_blend_l10"]()
    model.fit(hist_df)
    pred = model.predict(feat_df, 1)

    pen_row = pred.loc[pred["player_id"] == pen_pid].iloc[0]
    open_row = pred.loc[pred["player_id"] == open_pid].iloc[0]

    # Recover implied multiplier from the open-play player against Champion baseline on the same row.
    champ = CalibratedMatchupHybridModel()
    champ.fit(hist_df)
    champ.goal_offsets = dict(model.goal_offsets)
    open_feat = feat_df.loc[open_idx].copy()
    open_feat["attack_multiplier"] = 1.0
    base_xg_90 = 0.35 + model.goal_offsets.get(open_pid, 0.0)
    expected_mins = float(open_row["p_start"]) * 84.0 + float(open_row["p_sub_in"]) * 18.0
    implied_mult = float(open_row["xp_goals"]) / event_points("goals", "F", base_xg_90 * expected_mins / 90.0)
    assert abs(implied_mult - 1.0) > 0.05

    # Independent check against CalibratedMatchupHybridModel's 0.15 penalty isolation law:
    # open-play (base_xg_90 - 0.15) scales by implied_mult, penalty 0.15 stays at 1.0.
    expected_pen_goals = ((base_xg_90 - 0.15) * implied_mult + 0.15) * expected_mins / 90.0
    expected_pen_xp = event_points("goals", "F", expected_pen_goals, rules_version="2025-26")
    np.testing.assert_allclose(float(pen_row["xp_goals"]), expected_pen_xp, atol=1e-9, rtol=0.0)

    # Point-in-time historical path: penalties_order omitted entirely.
    feat_pit = feat_df.drop(columns=["penalties_order"]).copy()
    model_pit = proto_mod.PROTOTYPES["goal_rate_blend_l10"]()
    model_pit.fit(hist_df)
    pred_pit = model_pit.predict(feat_pit, 1)
    np.testing.assert_allclose(
        float(pred_pit.loc[pred_pit["player_id"] == pen_pid, "xp_goals"].iloc[0]),
        float(open_row["xp_goals"]),
        atol=1e-10,
        rtol=0.0,
    )


def test_asof_causality_and_dnp_invariance() -> None:
    """Walk-forward guard rejects future history and DNP rows do not distort goal rates."""
    smoke = _load_module("smoke_audit_mod", SMOKE_PATH)
    proto_mod = _load_module("goal_rate_proto_mod", PROTO_PATH)
    hist_df, feat_df = _build_panel(target_gw=6, include_penalties_order=False)
    feat_pit = feat_df.drop(columns=["status"]).copy()

    guarded = smoke.guard(proto_mod.PROTOTYPES["goal_rate_blend_l10"]())
    guarded.fit(hist_df)
    _ = guarded.predict(feat_pit, 1)

    # Leakage guard rejects history reaching target GW.
    leaked_hist = pd.concat([hist_df, hist_df[hist_df["gameweek_id"] == 5].assign(gameweek_id=6)], ignore_index=True)
    guarded_leak = smoke.guard(proto_mod.PROTOTYPES["goal_rate_blend_l10"]())
    guarded_leak.fit(leaked_hist)
    try:
        guarded_leak.predict(feat_pit, 1)
        raise AssertionError("Expected LeakageError when fit history reaches target GW")
    except smoke.LeakageError:
        pass

    # Appending 0-minute DNP rows with noisy goals/xG/threat must match 0-minute zero-event rows identically.
    dnp_base = hist_df[hist_df["gameweek_id"] == 5].copy()
    dnp_base["fixture_id"] = dnp_base["fixture_id"] + 1000
    dnp_base["minutes"] = 0.0
    dnp_base["starts"] = 0.0
    dnp_clean = dnp_base.assign(goals_scored=0, expected_goals=0.0, threat=0.0)
    dnp_noisy = dnp_base.assign(goals_scored=99, expected_goals=99.0, threat=999.0)

    model_clean = proto_mod.PROTOTYPES["goal_rate_blend_l10"]()
    model_clean.fit(pd.concat([hist_df, dnp_clean], ignore_index=True))
    pred_clean = model_clean.predict(feat_pit, 1)

    model_noisy = proto_mod.PROTOTYPES["goal_rate_blend_l10"]()
    model_noisy.fit(pd.concat([hist_df, dnp_noisy], ignore_index=True))
    pred_noisy = model_noisy.predict(feat_pit, 1)
    np.testing.assert_allclose(pred_noisy["xp_goals"].to_numpy(), pred_clean["xp_goals"].to_numpy(), atol=1e-12)


def test_blended_50_50_target_responds_to_both_goals_and_xg() -> None:
    """Moving goals_scored or expected_goals into home rows (holding player totals fixed) shifts home xp_goals up."""
    proto_mod = _load_module("goal_rate_proto_mod", PROTO_PATH)
    hist_df, feat_df = _build_panel(target_gw=6)

    # Equalize goals_scored and expected_goals across home and away initially so we can swap cleanly.
    hist_eq = hist_df.copy()
    hist_eq["goals_scored"] = 1.0
    hist_eq["expected_goals"] = 0.25

    # Swap A (realized goals only): move goals from away to home per player -> player totals unchanged!
    hist_goals_home = hist_eq.copy()
    is_home = hist_goals_home["was_home"].astype(bool)
    hist_goals_home.loc[is_home, "goals_scored"] = 2.0
    hist_goals_home.loc[~is_home, "goals_scored"] = 0.0

    # Swap B (expected goals only): move xG from away to home within each GW while keeping player totals balanced
    # and holding target-GW features_df fixed.
    hist_xg_home = hist_eq.copy()
    hist_xg_home.loc[is_home, "expected_goals"] = 0.50
    hist_xg_home.loc[~is_home, "expected_goals"] = 0.00

    def _home_away_ratio(h_df: pd.DataFrame) -> float:
        m = proto_mod.PROTOTYPES["goal_rate_blend_l10"]()
        m.fit(h_df)
        p = m.predict(feat_df, 1).merge(feat_df[["player_id", "is_home", "position_id"]], on="player_id")
        outfield = p.loc[p["position_id"].isin([2, 3, 4])]
        return float(outfield.loc[outfield["is_home"], "xp_goals"].mean()) / float(
            outfield.loc[~outfield["is_home"], "xp_goals"].mean()
        )

    base_ratio = _home_away_ratio(hist_eq)
    goals_ratio = _home_away_ratio(hist_goals_home)
    xg_ratio = _home_away_ratio(hist_xg_home)
    assert goals_ratio > base_ratio + 0.02
    assert xg_ratio > base_ratio + 0.02


def test_debut_player_prior_and_constant_column_stability() -> None:
    """Zero-variance design columns and debut players with no prior minutes stay finite and bounded."""
    proto_mod = _load_module("goal_rate_proto_mod", PROTO_PATH)
    hist_df, feat_df = _build_panel(target_gw=6)

    # Remove all 31-60m band rows so band_1 is constant 0.0 in training (zero variance).
    hist_no_band1 = hist_df.loc[hist_df["minutes"] != 45.0].copy()
    # Drop player 10 from GW1-3 so player 10 debuts in GW4 (zero prior minutes when GW4 target row is built).
    hist_debut = hist_no_band1.loc[~((hist_no_band1["player_id"] == 10) & (hist_no_band1["gameweek_id"] < 4))].copy()

    # Request band-1 prediction in target GW6 for player 10!
    feat_band1 = feat_df.copy()
    feat_band1.loc[feat_band1["player_id"] == 10, "xmins_if_start"] = 45.0
    feat_band1.loc[feat_band1["player_id"] == 10, "p_60_if_start"] = 0.0

    model = proto_mod.PROTOTYPES["goal_rate_blend_l10"]()
    model.fit(hist_debut)
    pred = model.predict(feat_band1, 1)

    assert np.isfinite(pred[["projected_points", "xp_goals", "xp_bonus"]].to_numpy()).all()
    p10_xp = float(pred.loc[pred["player_id"] == 10, "xp_goals"].iloc[0])
    assert 0.0 <= p10_xp < 10.0

    # Verify band_1 standardization scale is 1.0 (not 1e9) when training has zero variance in band_1:
    # changing a predict-time row's band_1 from 0 to 1 should stay bounded, not explode.
    assert model._goal_beta is None  # cleaned up after predict()
    # Direct invariance check: band_1=0 vs band_1=1 stays within _MULTIPLIER_CLIP (<= 4.0x).
    feat_band2 = feat_df.copy()
    feat_band2.loc[feat_band2["player_id"] == 10, "xmins_if_start"] = 84.0
    model2 = proto_mod.PROTOTYPES["goal_rate_blend_l10"]()
    model2.fit(hist_debut)
    pred2 = model2.predict(feat_band2, 1)
    p10_xp2 = float(pred2.loc[pred2["player_id"] == 10, "xp_goals"].iloc[0])
    assert 0.25 * 0.25 <= (p10_xp / max(p10_xp2, 1e-6)) * (84.0 / 45.0) <= 4.0 * 4.0


def test_duration_bands_differ_across_start_and_sub_states() -> None:
    """Goal GLM applies separate duration-band multipliers to start and sub-in states and averages them."""
    proto_mod = _load_module("goal_rate_proto_mod", PROTO_PATH)
    hist_df, feat_df = _build_panel(target_gw=6)

    # Make band-0 cameos (minutes=20) vastly outperform band-2 starts (minutes=85) for goals & xG.
    is_band0 = hist_df["minutes"] <= 30.0
    is_band2 = hist_df["minutes"] > 60.0
    hist_df.loc[is_band0, "goals_scored"] = 2
    hist_df.loc[is_band0, "expected_goals"] = 1.2
    hist_df.loc[is_band2, "goals_scored"] = 0
    hist_df.loc[is_band2, "expected_goals"] = 0.05

    # Compare the same FWD row under start-band-2 (80m) vs start-band-0 (20m) conditional minutes.
    fwd_pid = int(feat_df.loc[feat_df["position_id"] == 4, "player_id"].iloc[0])

    def _run_with_mins(start_m: float, sub_m: float) -> tuple[float, float, float, float]:
        f = feat_df.copy()
        mask = f["player_id"] == fwd_pid
        f.loc[mask, "xmins_if_start"] = start_m
        f.loc[mask, "xmins_if_sub_in"] = sub_m
        m = proto_mod.PROTOTYPES["goal_rate_blend_l10"]()
        m.fit(hist_df)
        p = m.predict(f, 1)
        row = p.loc[p["player_id"] == fwd_pid].iloc[0]
        return float(row["xp_goals"]), float(row["p_start"]), float(row["p_sub_in"]), float(row["projected_minutes"])

    xp_mix, p_s, p_sub, _ = _run_with_mins(80.0, 20.0)
    xp_all_band2, _, _, _ = _run_with_mins(80.0, 80.0)
    xp_all_band0, _, _, _ = _run_with_mins(20.0, 20.0)

    # Pure band-0 per-minute rate must exceed pure band-2 per-minute rate given band-0 history.
    rate_band0 = xp_all_band0 / ((p_s + p_sub) * 20.0 / 90.0)
    rate_band2 = xp_all_band2 / ((p_s + p_sub) * 80.0 / 90.0)
    assert rate_band0 > rate_band2 * 1.25

    # Mixed state (start=80m [band2], sub=20m [band0]) must equal exact state-weighted combination.
    expected_mix = p_s * (xp_all_band2 / (p_s + p_sub)) + p_sub * (xp_all_band0 / (p_s + p_sub))
    np.testing.assert_allclose(xp_mix, expected_mix, atol=1e-10, rtol=0.0)


def test_def_shrink_retained_while_oop_uplift_and_ext38_replaced() -> None:
    """Active Goal GLM keeps DEF K=2400 shrink while suppressing OOP threat uplift and EXT-38."""
    from models import get_model

    proto_mod = _load_module("goal_rate_proto_mod", PROTO_PATH)
    hist_df, feat_df = _build_panel(target_gw=6)

    # Pick two defenders on club 1: give Def A high historical threat (triggers OOP uplift in Champion)
    # and Def B low historical threat, while keeping all other historical and target columns identical.
    c1_defs = feat_df.loc[(feat_df["club_id"] == 1) & (feat_df["position_id"] == 2), "player_id"].tolist()
    def_a, def_b = int(c1_defs[0]), int(c1_defs[1])
    hist_a = hist_df.loc[hist_df["player_id"] == def_a].copy()
    hist_b = hist_a.copy()
    hist_b["player_id"] = def_b
    hist_a["threat"] = 35.0  # > _TAU_THREAT (15.0)
    hist_b["threat"] = 4.0   # < _TAU_THREAT (15.0)
    hist_mod = pd.concat(
        [hist_df.loc[~hist_df["player_id"].isin([def_a, def_b])], hist_a, hist_b],
        ignore_index=True,
    )

    feat_mod = feat_df.copy()
    idx_a = feat_mod.index[feat_mod["player_id"] == def_a][0]
    idx_b = feat_mod.index[feat_mod["player_id"] == def_b][0]
    for col in ("per90_xg", "per90_threat", "per90_goals", "p_start", "p_sub_in", "p_dnp", "xmins_if_start", "xmins_if_sub_in"):
        feat_mod.loc[idx_b, col] = feat_mod.loc[idx_a, col]
    feat_mod.loc[[idx_a, idx_b], "per90_threat"] = 10.0

    champ = cast(GlmDefL10SupK8Model, get_model("glm_def_l10_sup_k8"))
    champ.fit(hist_mod)
    champ_pred = champ.predict(feat_mod, 1)
    champ_a = float(champ_pred.loc[champ_pred["player_id"] == def_a, "xp_goals"].iloc[0])
    champ_b = float(champ_pred.loc[champ_pred["player_id"] == def_b, "xp_goals"].iloc[0])
    assert champ_a > champ_b + 1e-4  # Champion applies OOP uplift to Def A

    proto = proto_mod.PROTOTYPES["goal_rate_blend_l10"]()
    proto.fit(hist_mod)
    proto_pred = proto.predict(feat_mod, 1)
    proto_a = float(proto_pred.loc[proto_pred["player_id"] == def_a, "xp_goals"].iloc[0])
    proto_b = float(proto_pred.loc[proto_pred["player_id"] == def_b, "xp_goals"].iloc[0])
    np.testing.assert_allclose(proto_a, proto_b, atol=1e-12, rtol=0.0)  # OOP uplift removed

    # Verify DEF K=2400 shrinkage is still applied: give Def A higher historical xG than Def B
    # (with equal finishing residual) while holding target per90_xg equal; K=2400 shrinks Def A down
    # more strongly relative to K=360 than Def B, so proto_a < proto_b.
    hist_k = hist_mod.copy()
    hist_k.loc[hist_k["player_id"] == def_a, "expected_goals"] = 1.0
    hist_k.loc[hist_k["player_id"] == def_a, "goals_scored"] = 1
    hist_k.loc[hist_k["player_id"] == def_b, "expected_goals"] = 0.0
    hist_k.loc[hist_k["player_id"] == def_b, "goals_scored"] = 0
    proto_k = proto_mod.PROTOTYPES["goal_rate_blend_l10"]()
    proto_k.fit(hist_k)
    pred_k = proto_k.predict(feat_mod, 1)
    assert float(pred_k.loc[pred_k["player_id"] == def_a, "xp_goals"].iloc[0]) < float(
        pred_k.loc[pred_k["player_id"] == def_b, "xp_goals"].iloc[0]
    )

    # Verify EXT-38 duration-hazard model is suppressed when GLM is active:
    # Mid A has steady positive xG in GW1..4; Mid B has zero-inflated xG in GW2,GW4 with identical
    # unweighted sum (identical finishing offset) and identical 0.95-decayed sum (identical shrunk xG).
    c1_mids = feat_mod.loc[(feat_mod["club_id"] == 1) & (feat_mod["position_id"] == 3), "player_id"].tolist()
    mid_a, mid_b = int(c1_mids[0]), int(c1_mids[1])
    hist_ext = hist_mod.loc[hist_mod["gameweek_id"] <= 4].copy()
    mask_a = hist_ext["player_id"] == mid_a
    mask_b = hist_ext["player_id"] == mid_b
    hist_ext.loc[mask_a | mask_b, "minutes"] = 85.0
    hist_ext.loc[mask_a | mask_b, "starts"] = 1.0
    hist_ext.loc[mask_a | mask_b, "goals_scored"] = 0.0
    hist_ext.loc[mask_a | mask_b, "threat"] = 25.0
    # Unweighted sum = 0.8; decayed sum at GW4 = 0.2 * (0.95^3 + 0.95^2 + 0.95 + 1)
    target_decayed = 0.2 * (0.95**3 + 0.95**2 + 0.95 + 1.0)
    # Solve b2 + b4 = 0.8 and b2 * 0.95^2 + b4 = target_decayed
    b2 = (target_decayed - 0.8) / (0.95**2 - 1.0)
    b4 = 0.8 - b2
    hist_ext.loc[mask_a, "expected_goals"] = 0.2
    hist_ext.loc[mask_b, "expected_goals"] = hist_ext.loc[mask_b, "gameweek_id"].map({1: 0.0, 2: b2, 3: 0.0, 4: b4})

    feat_ext = feat_mod.copy()
    ia = feat_ext.index[feat_ext["player_id"] == mid_a][0]
    ib = feat_ext.index[feat_ext["player_id"] == mid_b][0]
    for col in ("per90_xg", "per90_threat", "per90_goals", "p_start", "p_sub_in", "p_dnp", "xmins_if_start", "xmins_if_sub_in"):
        feat_ext.loc[ib, col] = feat_ext.loc[ia, col]
    feat_ext.loc[[ia, ib], "gameweek_id"] = 5

    champ_ext = cast(GlmDefL10SupK8Model, get_model("glm_def_l10_sup_k8"))
    champ_ext.fit(hist_ext)
    champ_ext_pred = champ_ext.predict(feat_ext.assign(gameweek_id=5), 1)
    assert abs(
        float(champ_ext_pred.loc[champ_ext_pred["player_id"] == mid_a, "xp_goals"].iloc[0])
        - float(champ_ext_pred.loc[champ_ext_pred["player_id"] == mid_b, "xp_goals"].iloc[0])
    ) > 1e-4

    proto_ext = proto_mod.PROTOTYPES["goal_rate_blend_l10"]()
    proto_ext.fit(hist_ext)
    proto_ext_pred = proto_ext.predict(feat_ext.assign(gameweek_id=5), 1)
    np.testing.assert_allclose(
        float(proto_ext_pred.loc[proto_ext_pred["player_id"] == mid_a, "xp_goals"].iloc[0]),
        float(proto_ext_pred.loc[proto_ext_pred["player_id"] == mid_b, "xp_goals"].iloc[0]),
        atol=1e-10,
        rtol=0.0,
    )


def test_goal_only_replacement_and_downstream_bonus_recomputation() -> None:
    """Only xp_goals changes directly vs Champion; xp_bonus and projected_points recompute cleanly."""
    from backtesting.walkforward import LEDGER_COMPONENTS
    from models import get_model

    proto_mod = _load_module("goal_rate_proto_mod", PROTO_PATH)
    hist_df, feat_df = _build_panel(target_gw=6)

    champ = cast(GlmDefL10SupK8Model, get_model("glm_def_l10_sup_k8"))
    champ.fit(hist_df)
    champ_pred = champ.predict(feat_df, 1)

    proto = proto_mod.PROTOTYPES["goal_rate_blend_l10"]()
    proto.fit(hist_df)
    proto_pred = proto.predict(feat_df, 1)

    unchanged_cols = [
        "projected_minutes",
        "p_start",
        "p_sub_in",
        "p_dnp",
        "xp_minutes",
        "xp_assists",
        "xp_clean_sheet",
        "xp_conceded",
        "xp_defcon",
        "xp_saves",
        "xp_yellow_cards",
        "xp_red_cards",
        "xp_penalties_saved",
        "xp_penalties_missed",
        "xp_own_goals",
    ]
    for col in unchanged_cols:
        np.testing.assert_allclose(proto_pred[col].to_numpy(), champ_pred[col].to_numpy(), atol=1e-12, rtol=0.0)

    outfield_mask = feat_df["position_id"].isin([2, 3, 4]).to_numpy()
    goal_diff = np.abs(proto_pred.loc[outfield_mask, "xp_goals"].to_numpy() - champ_pred.loc[outfield_mask, "xp_goals"].to_numpy())
    assert float(goal_diff.max()) > 0.01

    bonus_diff = np.abs(proto_pred["xp_bonus"].to_numpy() - champ_pred["xp_bonus"].to_numpy())
    assert float(bonus_diff.max()) > 1e-4

    np.testing.assert_allclose(
        proto_pred[list(LEDGER_COMPONENTS)].sum(axis=1).to_numpy(),
        proto_pred["projected_points"].to_numpy(),
        atol=1e-10,
        rtol=0.0,
    )


def test_goalkeeper_goal_component_unchanged() -> None:
    """Goalkeepers preserve Champion xp_goals and non-bonus components identically."""
    from models import get_model

    proto_mod = _load_module("goal_rate_proto_mod", PROTO_PATH)
    hist_df, feat_df = _build_panel(target_gw=6)

    champ = cast(GlmDefL10SupK8Model, get_model("glm_def_l10_sup_k8"))
    champ.fit(hist_df)
    champ_pred = champ.predict(feat_df, 1)

    proto = proto_mod.PROTOTYPES["goal_rate_blend_l10"]()
    proto.fit(hist_df)
    proto_pred = proto.predict(feat_df, 1)

    gk_mask = feat_df["position_id"].eq(1).to_numpy()
    np.testing.assert_allclose(
        proto_pred.loc[gk_mask, "xp_goals"].to_numpy(),
        champ_pred.loc[gk_mask, "xp_goals"].to_numpy(),
        atol=1e-12,
        rtol=0.0,
    )


def test_cold_start_and_oracle_fallback_match_champion_exactly() -> None:
    """Cold-start (<3 GWs, <200 rows, empty history) and Oracle-state mode fall back to Champion identically."""
    from backtesting.walkforward import LEDGER_COMPONENTS
    from models import get_model

    proto_mod = _load_module("goal_rate_proto_mod", PROTO_PATH)
    hist_df, feat_df = _build_panel(target_gw=6)
    compare_cols = ["projected_points", "projected_minutes", "p_start", "p_sub_in", "p_dnp", *LEDGER_COMPONENTS]

    def _assert_matches_champion(h_df: pd.DataFrame, f_df: pd.DataFrame) -> None:
        champ = cast(GlmDefL10SupK8Model, get_model("glm_def_l10_sup_k8"))
        champ.fit(h_df)
        champ_pred = champ.predict(f_df, 1)

        proto = proto_mod.PROTOTYPES["goal_rate_blend_l10"]()
        proto.fit(h_df)
        proto_pred = proto.predict(f_df, 1)

        for col in compare_cols:
            np.testing.assert_allclose(proto_pred[col].to_numpy(), champ_pred[col].to_numpy(), atol=1e-12, rtol=0.0)

    # (a) < 3 prior GWs (GW1..2 only -> target GW3)
    hist_2gw = hist_df.loc[hist_df["gameweek_id"] <= 2].copy()
    feat_gw3 = feat_df.assign(gameweek_id=3)
    _assert_matches_champion(hist_2gw, feat_gw3)

    # (b) >= 3 prior GWs (GW1..3) but < 200 valid outfield training rows (keep only 4 clubs -> 32 outfield rows/GW)
    small_clubs = [1, 2, 3, 4]
    small_pids = sorted(int(pid) for pid in feat_df.loc[feat_df["club_id"].isin(small_clubs), "player_id"].unique())
    hist_small = hist_df.loc[hist_df["gameweek_id"].le(4) & hist_df["player_id"].isin(small_pids)].copy()
    feat_small = feat_df.loc[feat_df["club_id"].isin(small_clubs)].assign(gameweek_id=5).copy()
    _assert_matches_champion(hist_small, feat_small)

    # (c) Empty history
    _assert_matches_champion(hist_df.iloc[0:0].copy(), feat_df)

    # (d) Oracle state columns active
    feat_oracle = feat_df.copy()
    feat_oracle["oracle_p_start"] = 1.0
    feat_oracle["oracle_p_sub_in"] = 0.0
    feat_oracle["oracle_p_dnp"] = 0.0
    feat_oracle["oracle_minutes"] = 90.0
    feat_oracle["oracle_p_60"] = 1.0
    _assert_matches_champion(hist_df, feat_oracle)

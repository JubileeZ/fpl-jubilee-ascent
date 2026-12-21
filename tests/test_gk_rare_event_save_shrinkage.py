"""Unit tests for isolated Workstream 2.1 candidate subclass (#397)."""

from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model

_ROOT = Path(__file__).resolve().parents[1]
_MOD_PATH = _ROOT / "docs/research/gk-rare-event-save-shrinkage/candidate_model.py"


def _load_candidate_module() -> Any:
    spec = spec_from_file_location("gk_rare_event_save_shrinkage_candidate", _MOD_PATH)
    assert spec is not None and spec.loader is not None
    mod = module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _fixture_frames(*, target_gw: int = 6) -> tuple[pd.DataFrame, pd.DataFrame]:
    clubs = list(range(1, 7))
    roster: list[tuple[int, int, int]] = []
    pid = 1
    for cid in clubs:
        for slot in range(6):
            pos = 1 if slot == 0 else (2 if slot <= 2 else (3 if slot <= 4 else 4))
            roster.append((pid, cid, pos))
            pid += 1

    pairings = [
        [(1, 2), (3, 4), (5, 6)],
        [(1, 3), (2, 5), (4, 6)],
        [(1, 4), (2, 6), (3, 5)],
        [(1, 5), (2, 4), (3, 6)],
        [(1, 6), (2, 3), (4, 5)],
    ]
    hist_rows: list[dict[str, object]] = []
    fid = 1
    for gw in range(1, target_gw):
        for h_club, a_club in pairings[(gw - 1) % len(pairings)]:
            for cid, opp, home in ((h_club, a_club, True), (a_club, h_club, False)):
                for p_id, p_cid, pos in roster:
                    if p_cid != cid:
                        continue
                    # Player 1 (GKP, club 1): Tzolakis-like 1 pen save + 6 saves/90
                    # Player 7 (GKP, club 2): Kinsky-like 1 own goal + 2.5 saves/90
                    # Player 2 (DEF, club 1): outfield own goal
                    pen_saved = 1.0 if (p_id == 1 and gw == 2) else 0.0
                    own_goal = 1.0 if (p_id in (7, 2) and gw == 4) else 0.0
                    if pos == 1:
                        saves = 6.0 if p_id == 1 else 2.5
                    else:
                        saves = 0.0
                    hist_rows.append(
                        {
                            "player_id": p_id,
                            "fixture_id": fid,
                            "gameweek_id": gw,
                            "opponent_club_id": opp,
                            "was_home": home,
                            "minutes": 90.0,
                            "starts": 1.0,
                            "expected_goals": 0.25 if pos == 4 else 0.05,
                            "threat": 10.0,
                            "expected_goals_conceded": 1.2,
                            "penalties_saved": pen_saved,
                            "own_goals": own_goal,
                            "saves": saves,
                        }
                    )
            fid += 1

    feat_rows: list[dict[str, object]] = []
    for h_club, a_club in [(1, 6), (2, 5), (3, 4)]:
        for cid, opp, home in ((h_club, a_club, True), (a_club, h_club, False)):
            for p_id, p_cid, pos in roster:
                if p_cid != cid:
                    continue
                if pos == 1 and p_id == 1:
                    p_pen, p_og, p_sv = 0.14, 0.0, 4.4
                elif pos == 1 and p_id == 7:
                    p_pen, p_og, p_sv = 0.0, 0.14, 2.7
                elif p_id == 2:
                    p_pen, p_og, p_sv = 0.0, 0.14, 0.0
                elif pos == 1:
                    p_pen, p_og, p_sv = 0.0, 0.0, 2.8
                else:
                    p_pen, p_og, p_sv = 0.0, 0.0, 0.0
                feat_rows.append(
                    {
                        "player_id": p_id,
                        "gameweek_id": target_gw,
                        "fixture_id": fid,
                        "position_id": pos,
                        "club_id": cid,
                        "opponent_id": opp,
                        "is_home": home,
                        "difficulty": 3.0,
                        "p_start": 0.90,
                        "p_sub_in": 0.05,
                        "p_dnp": 0.05,
                        "xmins_if_start": 88.0,
                        "xmins_if_sub_in": 15.0,
                        "p_60_if_start": 0.98,
                        "p_60_if_sub_in": 0.0,
                        "per90_xg": 0.25 if pos == 4 else 0.05,
                        "per90_xa": 0.10,
                        "per90_goals_conceded": 1.2,
                        "per90_penalties_saved": p_pen,
                        "per90_own_goals": p_og,
                        "per90_saves": p_sv,
                        "penalties_order": 0.0,
                    }
                )
        fid += 1

    feats = pd.DataFrame(feat_rows)
    feats.attrs["issue_gameweek"] = target_gw
    return pd.DataFrame(hist_rows), feats


def test_noop_subclass_matches_champion_bit_for_bit() -> None:
    mod = _load_candidate_module()
    hist, feats = _fixture_frames()
    champ = GlmDefL10SupK8Model()
    noop = mod.GkRareEventSaveShrinkModel(rare_k=None, saves_k=None)
    champ.fit(hist)
    noop.fit(hist)
    p_champ = champ.predict(feats, horizon=1)
    p_noop = noop.predict(feats, horizon=1)
    pd.testing.assert_frame_equal(p_champ, p_noop)


def test_a1_rare_event_shrinkage_attenuates_gkp_and_outfield_without_leakage() -> None:
    mod = _load_candidate_module()
    hist, feats = _fixture_frames(target_gw=6)
    # Inject a future GW6 spike that must be ignored strictly by cutoff_gw=6
    future_leak = hist.iloc[[0]].copy()
    future_leak["player_id"] = 13
    future_leak["gameweek_id"] = 6
    future_leak["penalties_saved"] = 5.0
    future_leak["own_goals"] = 5.0
    hist_with_future = pd.concat([hist, future_leak], ignore_index=True)

    # Strict causal guard: future GW6 row raises ValueError inside resolve_asof_target_gw
    a1_leak = mod.PREDECLARED_VARIANTS["a1_rare_k3600"]()
    a1_leak.fit(hist_with_future)
    with pytest.raises(ValueError, match="History must precede issue Gameweek"):
        a1_leak.predict(feats, horizon=1)

    champ = GlmDefL10SupK8Model()
    champ.fit(hist)
    pred_champ = champ.predict(feats, horizon=1).set_index("player_id")

    a1_3600 = mod.PREDECLARED_VARIANTS["a1_rare_k3600"]()
    a1_3600.fit(hist)
    pred_3600 = a1_3600.predict(feats, horizon=1).set_index("player_id")

    a1_inf = mod.PREDECLARED_VARIANTS["a1_rare_kinf"]()
    a1_inf.fit(hist)
    pred_inf = a1_inf.predict(feats, horizon=1).set_index("player_id")

    # Tzolakis-like GKP (pid=1) pen-save noise shrinks down sharply
    assert pred_3600.at[1, "projected_points"] < pred_champ.at[1, "projected_points"]
    assert pred_inf.at[1, "projected_points"] < pred_3600.at[1, "projected_points"]

    # Kinsky-like GKP (pid=7) and outfield (pid=2) own-goal drag shrinks back up
    assert pred_3600.at[7, "projected_points"] > pred_champ.at[7, "projected_points"]
    assert pred_inf.at[7, "projected_points"] > pred_3600.at[7, "projected_points"]
    assert pred_3600.at[2, "projected_points"] > pred_champ.at[2, "projected_points"]


def test_a2_save_shrinkage_affects_only_gkps_and_scales_monotonically() -> None:
    mod = _load_candidate_module()
    hist, feats = _fixture_frames()
    champ = GlmDefL10SupK8Model()
    champ.fit(hist)
    pred_champ = champ.predict(feats, horizon=1).set_index("player_id")

    a2_1080 = mod.PREDECLARED_VARIANTS["a2_saves_k1080"]()
    a2_1800 = mod.PREDECLARED_VARIANTS["a2_saves_k1800"]()
    a2_1080.fit(hist)
    a2_1800.fit(hist)
    p1080 = a2_1080.predict(feats, horizon=1).set_index("player_id")
    p1800 = a2_1800.predict(feats, horizon=1).set_index("player_id")

    # High-save GKP (pid=1) shrinks down monotonically with larger K
    assert p1080.at[1, "projected_points"] < pred_champ.at[1, "projected_points"]
    assert p1800.at[1, "projected_points"] < p1080.at[1, "projected_points"]

    # Low-save GKP (pid=7) shrinks up monotonically toward GKP mean
    assert p1080.at[7, "projected_points"] > pred_champ.at[7, "projected_points"]
    assert p1800.at[7, "projected_points"] > p1080.at[7, "projected_points"]

    # Outfield players keep identical non-bonus components; only Plackett-Luce bonus shifts
    # slightly via fixture BPS redistribution when their GKP's save-BPS shrinks.
    outfield_ids = feats.loc[feats["position_id"] != 1, "player_id"].unique()
    non_bonus_cols = [c for c in ("xp_saves", "xp_goals", "xp_assists", "xp_clean_sheet", "xp_conceded") if c in p1080.columns]
    for pid in outfield_ids:
        for col in non_bonus_cols:
            assert p1080.at[pid, col] == pytest.approx(pred_champ.at[pid, col], abs=1e-12)
            assert p1800.at[pid, col] == pytest.approx(pred_champ.at[pid, col], abs=1e-12)
    # GKP xp_saves itself shrinks strictly downward for pid=1 and upward for pid=7
    if "xp_saves" in p1080.columns:
        assert p1800.at[1, "xp_saves"] < p1080.at[1, "xp_saves"] < pred_champ.at[1, "xp_saves"]
        assert p1800.at[7, "xp_saves"] > p1080.at[7, "xp_saves"] > pred_champ.at[7, "xp_saves"]


def test_predeclared_variants_and_bundle_factory_instantiate_cleanly() -> None:
    mod = _load_candidate_module()
    hist, feats = _fixture_frames()
    names: list[str] = []
    for key, factory in mod.PREDECLARED_VARIANTS.items():
        m = factory()
        assert m.name == key
        names.append(m.name)
        m.fit(hist)
        out = m.predict(feats, horizon=1)
        assert len(out) == len(feats)
        assert np.isfinite(out["projected_points"]).all()
    assert len(set(names)) == len(mod.PREDECLARED_VARIANTS)

    bundle = mod.make_bundle_variant(math.inf, 1800.0)()
    assert bundle.name == "gk_shrink_rare_kinf_saves_k1800"
    bundle.fit(hist)
    out_b = bundle.predict(feats, horizon=1)
    assert np.isfinite(out_b["projected_points"]).all()

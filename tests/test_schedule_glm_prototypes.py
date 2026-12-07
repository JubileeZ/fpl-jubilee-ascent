"""Unit tests for the 6 Stage-1 schedule-adjusted Option B and GLM prototype modules."""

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

_PROTO_ROOT: Path = Path(__file__).resolve().parents[1] / "docs/research/candidate-ideation/prototypes"
_PROTO_FILES: tuple[str, ...] = (
    "sched_def_xgc",
    "sched_club_matchup",
    "sched_att_add_debias",
    "sched_glm_def",
    "sched_glm_gls",
    "sched_glm_ast",
)


def _load_proto(folder: str) -> ModuleType:
    path = _PROTO_ROOT / folder / "prototypes.py"
    spec = importlib.util.spec_from_file_location(f"test_proto_{folder}", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _synthetic_history_and_features(target_gw: int = 6) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Construct a realistic multi-club causal panel (>= 200 training rows per group by GW6)."""
    rng = np.random.default_rng(42)
    clubs = list(range(1, 13))  # 12 clubs
    players_per_club = 10  # 120 players total -> GW2..5 yields > 200 GKP/DEF & outfield rows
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

    feat_rows: list[dict[str, object]] = []
    next_pairs = [(1, 12), (2, 11), (3, 10), (4, 9), (5, 8), (6, 7)]
    for h_club, a_club in next_pairs:
        for cid, opp, home in ((h_club, a_club, True), (a_club, h_club, False)):
            for p_id, p_cid, pos, pen in roster:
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


@pytest.mark.parametrize("folder", _PROTO_FILES)
def test_prototype_registry_reconciled_and_active(folder: str) -> None:
    """Every variant subclasses Bundle310All3Model, reconciles components, and is non-inert at GW6."""
    mod = _load_proto(folder)
    hist_df, feat_df = _synthetic_history_and_features(target_gw=6)
    feat_df.attrs["issue_gameweek"] = 6

    champ = get_model("bundle_310_all3")
    champ.fit(hist_df)
    champ_pred = champ.predict(feat_df, 1)

    for name, cls in mod.PROTOTYPES.items():
        assert issubclass(cls, Bundle310All3Model)
        model = cls()
        assert model.name == name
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
        max_diff = float((pred["projected_points"] - champ_pred["projected_points"]).abs().max())
        assert max_diff > 1e-4, f"{name} is inert on synthetic GW6 panel"

        if folder in ("sched_def_xgc", "sched_glm_def", "sched_glm_ast"):
            np.testing.assert_allclose(pred["p_start"].to_numpy(), champ_pred["p_start"].to_numpy(), atol=1e-12)


@pytest.mark.parametrize("folder", ("sched_glm_def", "sched_glm_gls", "sched_glm_ast"))
def test_glm_lanes_exact_gw1_to_3_fallback_and_strict_causality(folder: str) -> None:
    """GLM lanes match Champion exactly in GW1-3 and reject history >= issue."""
    mod = _load_proto(folder)
    hist_full, feat_gw3 = _synthetic_history_and_features(target_gw=3)
    hist_gw3 = hist_full[hist_full["gameweek_id"] < 3].copy()
    feat_gw3.attrs["issue_gameweek"] = 3

    champ = get_model("bundle_310_all3")
    champ.fit(hist_gw3)
    champ_gw3 = champ.predict(feat_gw3, 1)

    hist_6, feat_gw6 = _synthetic_history_and_features(target_gw=6)
    feat_gw6.attrs["issue_gameweek"] = 6
    hist_with_future = pd.concat(
        [hist_6, hist_6[hist_6["gameweek_id"] == 5].assign(gameweek_id=6, expected_goals=99.0, expected_goals_conceded=99.0)],
        ignore_index=True,
    )

    for cls in mod.PROTOTYPES.values():
        m3 = cls()
        m3.fit(hist_gw3)
        pred_gw3 = m3.predict(feat_gw3, 1)
        pd.testing.assert_frame_equal(pred_gw3, champ_gw3, check_exact=False, atol=1e-12)

        m_future = cls()
        m_future.fit(hist_with_future)
        with pytest.raises(ValueError, match="History must precede issue Gameweek"):
            m_future.predict(feat_gw6, 1)

        # Also verify internal cutoff helper excludes >= cutoff_gw rows when called directly
        if hasattr(mod, "_reconstruct_club_history"):
            clean = mod._reconstruct_club_history(hist_6, 5)
            pert = mod._reconstruct_club_history(
                hist_6.assign(
                    expected_goals=np.where(hist_6["gameweek_id"] >= 5, 99.0, hist_6["expected_goals"]),
                ),
                5,
            )
            pd.testing.assert_frame_equal(clean, pert, check_exact=True)


def test_stage2_bundles_reconciled_gw1_to_3_fallback_and_gw4_component_parity() -> None:
    """Stage-2 bundles fall back cleanly in GW1-3, match constituent components in GW4+, and avoid assist double-count."""
    bundles_mod = _load_proto("sched_glm_bundles")
    def_mod = _load_proto("sched_glm_def")
    ast_mod = _load_proto("sched_glm_ast")
    att_mod = _load_proto("sched_att_add_debias")

    hist_3, feat_3 = _synthetic_history_and_features(target_gw=3)
    hist_3 = hist_3[hist_3["gameweek_id"] < 3].copy()
    feat_3.attrs["issue_gameweek"] = 3

    def _run(cls: type, h: pd.DataFrame, f: pd.DataFrame) -> pd.DataFrame:
        m = cls()
        m.fit(h)
        return m.predict(f, 1)

    champ = get_model("bundle_310_all3")
    champ.fit(hist_3)
    champ_3 = champ.predict(feat_3, 1)
    att_3 = _run(att_mod.PROTOTYPES["att_deb_s20"], hist_3, feat_3)

    b_def_ast_3 = _run(bundles_mod.PROTOTYPES["bundle_sched_glm_def_ast"], hist_3, feat_3)
    pd.testing.assert_frame_equal(b_def_ast_3, champ_3, check_exact=False, atol=1e-12)

    for bname in ("bundle_sched_all3", "bundle_sched_def_att", "bundle_sched_ast_att"):
        pred_3 = _run(bundles_mod.PROTOTYPES[bname], hist_3, feat_3)
        pd.testing.assert_frame_equal(pred_3, att_3, check_exact=False, atol=1e-12)

    hist_6, feat_6 = _synthetic_history_and_features(target_gw=6)
    feat_6.attrs["issue_gameweek"] = 6
    champ_6_model = get_model("bundle_310_all3")
    champ_6_model.fit(hist_6)
    champ_6 = champ_6_model.predict(feat_6, 1)
    def_6 = _run(def_mod.PROTOTYPES["glm_def_l10"], hist_6, feat_6)
    ast_6 = _run(ast_mod.PROTOTYPES["glm_ast_l15"], hist_6, feat_6)
    att_6 = _run(att_mod.PROTOTYPES["att_deb_s20"], hist_6, feat_6)

    preds_6: dict[str, pd.DataFrame] = {}
    for bname, cls in bundles_mod.PROTOTYPES.items():
        pred = _run(cls, hist_6, feat_6)
        assert issubclass(cls, Bundle310All3Model)
        np.testing.assert_allclose(pred[list(LEDGER_COMPONENTS)].sum(axis=1).to_numpy(), pred["projected_points"].to_numpy(), atol=1e-4, rtol=0.0)
        assert float((pred["projected_points"] - champ_6["projected_points"]).abs().max()) > 1e-4
        preds_6[bname] = pred

    # bundle_sched_glm_def_ast: glm_def_l10 defence + glm_ast_l15 assists + champion goals
    np.testing.assert_allclose(preds_6["bundle_sched_glm_def_ast"]["xp_clean_sheet"], def_6["xp_clean_sheet"], atol=1e-10)
    np.testing.assert_allclose(preds_6["bundle_sched_glm_def_ast"]["xp_conceded"], def_6["xp_conceded"], atol=1e-10)
    np.testing.assert_allclose(preds_6["bundle_sched_glm_def_ast"]["xp_assists"], ast_6["xp_assists"], atol=1e-10)
    np.testing.assert_allclose(preds_6["bundle_sched_glm_def_ast"]["xp_goals"], champ_6["xp_goals"], atol=1e-10)

    # bundle_sched_all3: glm_def_l10 defence + glm_ast_l15 assists (no att_deb assist double-count) + att_deb_s20 goals
    np.testing.assert_allclose(preds_6["bundle_sched_all3"]["xp_clean_sheet"], def_6["xp_clean_sheet"], atol=1e-10)
    np.testing.assert_allclose(preds_6["bundle_sched_all3"]["xp_conceded"], def_6["xp_conceded"], atol=1e-10)
    np.testing.assert_allclose(preds_6["bundle_sched_all3"]["xp_assists"], ast_6["xp_assists"], atol=1e-10)
    np.testing.assert_allclose(preds_6["bundle_sched_all3"]["xp_goals"], att_6["xp_goals"], atol=1e-10)

    # bundle_sched_def_att (LOO drop glm_ast_l15): glm_def_l10 defence + att_deb_s20 goals & assists
    np.testing.assert_allclose(preds_6["bundle_sched_def_att"]["xp_clean_sheet"], def_6["xp_clean_sheet"], atol=1e-10)
    np.testing.assert_allclose(preds_6["bundle_sched_def_att"]["xp_conceded"], def_6["xp_conceded"], atol=1e-10)
    np.testing.assert_allclose(preds_6["bundle_sched_def_att"]["xp_assists"], att_6["xp_assists"], atol=1e-10)
    np.testing.assert_allclose(preds_6["bundle_sched_def_att"]["xp_goals"], att_6["xp_goals"], atol=1e-10)

    # bundle_sched_ast_att (LOO drop glm_def_l10): champion defence + glm_ast_l15 assists + att_deb_s20 goals
    np.testing.assert_allclose(preds_6["bundle_sched_ast_att"]["xp_clean_sheet"], champ_6["xp_clean_sheet"], atol=1e-10)
    np.testing.assert_allclose(preds_6["bundle_sched_ast_att"]["xp_conceded"], champ_6["xp_conceded"], atol=1e-10)
    np.testing.assert_allclose(preds_6["bundle_sched_ast_att"]["xp_assists"], ast_6["xp_assists"], atol=1e-10)
    np.testing.assert_allclose(preds_6["bundle_sched_ast_att"]["xp_goals"], att_6["xp_goals"], atol=1e-10)

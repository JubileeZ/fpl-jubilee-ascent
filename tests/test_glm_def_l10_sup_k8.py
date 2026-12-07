"""Serving parity for the frozen, historically qualified glm_def_l10_sup_k8 model."""

from __future__ import annotations

from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backtesting.portable_evidence import compute_serving_model_closure
from models import get_model
from models.bundle_310_all3 import Bundle310All3Model

_NAME = "glm_def_l10_sup_k8"
_CHAMPION = "bundle_310_all3"
_ROOT = Path(__file__).resolve().parents[1]
_PROTOTYPE = _ROOT / "docs/research/candidate-ideation/prototypes/sched_glm_def_sup/prototypes.py"
_PROTOTYPE_SHA256 = "d3e86d878e23dbfe55942c2e33ded7d8e71fb8a8ab59a0efdb785b72151483ef"


def _frozen_model() -> Bundle310All3Model:
    assert sha256(_PROTOTYPE.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == _PROTOTYPE_SHA256
    spec = spec_from_file_location("frozen_glm_def_sup_for_parity", _PROTOTYPE)
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    model = module.PROTOTYPES[_NAME]()
    assert isinstance(model, Bundle310All3Model)
    return model


def _fixture_frames(*, target_gw: int = 6) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(7)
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
        for h_club, a_club in pairings_by_gw[(gw - 1) % len(pairings_by_gw)]:
            for cid, opp, home in ((h_club, a_club, True), (a_club, h_club, False)):
                for p_id, p_cid, pos, _ in roster:
                    if p_cid != cid:
                        continue
                    mins = 90.0 if (p_id % 10 != 9 or gw % 2 == 0) else 20.0
                    starts = 1.0 if mins >= 60.0 else 0.0
                    xg_val = float(max(0.0, (0.30 if pos == 4 else 0.08) + rng.uniform(0.0, 0.1)))
                    xgc_val = float((1.9 if opp <= 4 else (0.7 if opp >= 9 else 1.2)) * (mins / 90.0))
                    hist_rows.append(
                        {
                            "player_id": p_id,
                            "fixture_id": fid,
                            "gameweek_id": gw,
                            "opponent_club_id": opp,
                            "was_home": home,
                            "minutes": mins,
                            "starts": starts,
                            "expected_goals": xg_val,
                            "threat": 18.0 if pos == 2 and p_id % 3 == 0 else 6.0,
                            "expected_goals_conceded": xgc_val,
                        }
                    )
            fid += 1

    feat_rows: list[dict[str, object]] = []
    for h_club, a_club in [(1, 12), (2, 11), (3, 10), (4, 9), (5, 8), (6, 7)]:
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
                        "p_start": 0.85,
                        "p_sub_in": 0.10,
                        "p_dnp": 0.05,
                        "xmins_if_start": 84.0,
                        "xmins_if_sub_in": 18.0,
                        "p_60_if_start": 0.95,
                        "p_60_if_sub_in": 0.0,
                        "per90_xg": 0.25 if pos == 4 else 0.08,
                        "per90_xa": 0.10,
                        "per90_goals_conceded": 0.85 if cid <= 4 else 1.70,
                        "penalties_order": pen,
                    }
                )
        fid += 1

    frame = pd.DataFrame(feat_rows)
    frame.attrs["issue_gameweek"] = target_gw
    return pd.DataFrame(hist_rows), frame


@pytest.mark.parametrize("scenario", ["learned", "oracle", "cold_start"])
def test_discovered_model_matches_frozen_prototype_exactly(scenario: str) -> None:
    history, features = _fixture_frames(target_gw=6)
    if scenario == "oracle":
        features = features.assign(
            oracle_p_start=1.0,
            oracle_p_sub_in=0.0,
            oracle_p_dnp=0.0,
            oracle_minutes=75.0,
            oracle_p_60=1.0,
        )
    if scenario == "cold_start":
        history = history.iloc[:0]

    candidate = get_model(_NAME)
    assert isinstance(candidate, Bundle310All3Model)
    prototype = _frozen_model()
    candidate.fit(history)
    prototype.fit(history)
    actual = candidate.predict(features, horizon=6)
    pd.testing.assert_frame_equal(actual, prototype.predict(features, horizon=6), check_exact=True)

    if scenario == "learned":
        champion = Bundle310All3Model()
        champion.fit(history)
        baseline = champion.predict(features, horizon=6)
        assert (actual["p_start"] - baseline["p_start"]).abs().max() == 0.0
        def_rows = features["position_id"].isin((1, 2)) & features["fixture_id"].ge(0)
        assert actual.loc[def_rows, "xp_clean_sheet"].ne(baseline.loc[def_rows, "xp_clean_sheet"]).any()
        assert actual.loc[def_rows, "xp_conceded"].ne(baseline.loc[def_rows, "xp_conceded"]).any()


def test_serving_model_closure_binds_discovered_model_and_champion() -> None:
    models = (_CHAMPION, _NAME)
    closure = compute_serving_model_closure(models)
    assert set(closure.model_runtime_bindings) == set(models)
    binding = closure.model_runtime_bindings[_NAME]
    assert binding["module_name"] == f"models.{_NAME}"
    relative_path = f"models/{_NAME}.py"
    assert binding["module_relpath"] == relative_path
    assert binding["module_sha256"] == closure.closure_files[relative_path]
    assert closure.closure_files[relative_path] == sha256((_ROOT / relative_path).read_bytes()).hexdigest()
    assert all(not path.startswith("docs/research/") for path in closure.closure_files)
    assert closure.serving_model_closure_hash == compute_serving_model_closure(models).serving_model_closure_hash


def test_rejected_refit_preserves_previous_forecast() -> None:
    history, features = _fixture_frames(target_gw=6)
    candidate = get_model(_NAME)
    assert isinstance(candidate, Bundle310All3Model)
    candidate.fit(history)
    expected = candidate.predict(features, horizon=6)
    invalid_history = pd.concat([history, history.iloc[[0]].assign(minutes=90, expected_goals=2.0)])

    with pytest.raises(ValueError, match="unique player-fixture history keys"):
        candidate.fit(invalid_history)

    pd.testing.assert_frame_equal(candidate.predict(features, horizon=6), expected, check_exact=True)

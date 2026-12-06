"""Serving parity for the frozen, historically qualified issue-310 three-lever bundle."""

from __future__ import annotations

from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pandas as pd
import pytest

from backtesting.portable_evidence import compute_serving_model_closure
from models import get_model
from models.bundle_292_minutes_goals import Bundle292MinutesGoalsModel

_NAME = "bundle_310_all3"
_CHAMPION = "bundle_292_minutes_goals"
_ROOT = Path(__file__).resolve().parents[1]
_PROTOTYPE = _ROOT / "docs/research/candidate-ideation/prototypes/afk310_bundles/prototypes.py"
_PROTOTYPE_SHA256 = "53f4fcfb474c100ed053c2b8484d7348c6f7ec5b4f1600d4c9137eac805b4b6c"


def _frozen_model() -> Bundle292MinutesGoalsModel:
    assert sha256(_PROTOTYPE.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == _PROTOTYPE_SHA256
    spec = spec_from_file_location("frozen_bundle_310_for_parity", _PROTOTYPE)
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    model = module.PROTOTYPES[_NAME]()
    assert isinstance(model, Bundle292MinutesGoalsModel)
    return model


def _fixture_frames() -> tuple[pd.DataFrame, pd.DataFrame]:
    history: list[dict[str, int | float | bool]] = []
    features: list[dict[str, int | float | None]] = []
    for player in range(1, 49):
        home = player <= 24
        pos = 1 + player % 4
        # Make even defenders high-threat OOP defenders (threat/90 >= 15) so ext20 triggers.
        high_threat_def = pos == 2 and player % 8 == 2
        for gw in range(1, 16):
            minutes = (0, 12, 42, 75, 90)[(player + 2 * gw) % 5]
            starts = 1 if minutes >= 42 else 0
            xg = (
                0.28 if (high_threat_def and minutes > 0)
                else (0.0 if (player + gw) % 3 else 0.04 * (1 + player % 5))
            )
            threat = (28.0 if high_threat_def else 6.0) * (minutes / 90.0)
            history.append({
                "player_id": player,
                "fixture_id": 100 + gw,
                "gameweek_id": gw,
                "was_home": home,
                "opponent_club_id": 2 if home else 1,
                "starts": starts,
                "minutes": minutes,
                "expected_goals": xg,
                "threat": threat,
            })
        chance: float | None = 75.0 if player % 7 == 0 else (0.0 if player == 47 else 100.0)
        cap: float | None = 0.0 if player == 48 else None
        for gw, fixture in ((16, 216), (17, -1), (18, 218), (18, 219), (21, 221)):
            features.append({
                "player_id": player,
                "fixture_id": fixture,
                "gameweek_id": gw,
                "position_id": pos,
                "club_id": 1 if home else 2,
                "p_start": 0.4 + 0.1 * (player % 4),
                "p_sub_in": 0.15,
                "p_dnp": 0.45 - 0.1 * (player % 4),
                "xmins_if_start": 80.0,
                "xmins_if_sub_in": 20.0,
                "p_60_if_start": 0.8,
                "p_60_if_sub_in": 0.0,
                "per90_xg": 0.12 + 0.03 * (player % 4),
                "per90_xa": 0.05,
                "per90_goals_conceded": 1.2,
                "difficulty": 2.0 + player % 3,
                "chance_of_playing": chance,
                "xmins_cap": cap,
            })
    frame = pd.DataFrame(features)
    frame.attrs["issue_gameweek"] = 16
    return pd.DataFrame(history), frame


@pytest.mark.parametrize("scenario", ["learned", "oracle", "cold_start"])
def test_discovered_bundle_matches_frozen_prototype_exactly(scenario: str) -> None:
    history, features = _fixture_frames()
    if scenario == "oracle":
        features = features.assign(
            oracle_p_start=1.0, oracle_p_sub_in=0.0, oracle_p_dnp=0.0,
            oracle_minutes=75.0, oracle_p_60=1.0,
        )
    if scenario == "cold_start":
        history = history.iloc[:0]

    candidate = get_model(_NAME)
    assert isinstance(candidate, Bundle292MinutesGoalsModel)
    prototype = _frozen_model()
    candidate.fit(history)
    prototype.fit(history)
    actual = candidate.predict(features, horizon=6)
    pd.testing.assert_frame_equal(actual, prototype.predict(features, horizon=6), check_exact=True)

    if scenario == "learned":
        champion = Bundle292MinutesGoalsModel()
        champion.fit(history)
        baseline = champion.predict(features, horizon=6)
        assert (actual["p_start"] - baseline["p_start"]).abs().max() == 0.0
        active_rows = features["fixture_id"].ge(0)
        assert actual.loc[active_rows, "p_sub_in"].ne(baseline.loc[active_rows, "p_sub_in"]).any()
        oop_def = features["position_id"].eq(2) & features["fixture_id"].ge(0)
        assert actual.loc[oop_def, "xp_goals"].ne(baseline.loc[oop_def, "xp_goals"]).any()
        assert actual.loc[active_rows, "xp_bonus"].ne(baseline.loc[active_rows, "xp_bonus"]).any()


def test_serving_model_closure_binds_the_discovered_bundle_and_champion() -> None:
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


def test_rejected_refit_preserves_the_previous_forecast() -> None:
    history, features = _fixture_frames()
    candidate = get_model(_NAME)
    assert isinstance(candidate, Bundle292MinutesGoalsModel)
    candidate.fit(history)
    expected = candidate.predict(features, horizon=6)
    invalid_history = pd.concat([history, history.iloc[[0]].assign(minutes=90, expected_goals=2.0)])

    with pytest.raises(ValueError, match="unique player-fixture history keys"):
        candidate.fit(invalid_history)

    pd.testing.assert_frame_equal(candidate.predict(features, horizon=6), expected, check_exact=True)

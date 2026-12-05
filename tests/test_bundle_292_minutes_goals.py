"""Serving parity for the frozen, historically qualified minutes and goals bundle."""

from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pandas as pd
import pytest

from backtesting.portable_evidence import compute_serving_model_closure
from models import get_model
from models.def_xg_shrink_challenger import DefXgShrinkChallengerModel

_NAME = "bundle_292_minutes_goals"
_ROOT = Path(__file__).resolve().parents[1]
_PROTOTYPE = (
    _ROOT / "docs/research/non-minutes-legacy-retest/evidence/issue-292"
    / _NAME / "prototypes.py"
)
_PROTOTYPE_SHA256 = "377a1cd096bd3f17b723d4b2c3f175d9d93b38cc644c3c4c409b4a1976747c69"


def _frozen_model() -> DefXgShrinkChallengerModel:
    assert sha256(_PROTOTYPE.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == _PROTOTYPE_SHA256
    spec = spec_from_file_location("frozen_bundle_292_for_parity", _PROTOTYPE)
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    model = module.PROTOTYPES[_NAME]()
    assert isinstance(model, DefXgShrinkChallengerModel)
    return model


def _fixture_frames() -> tuple[pd.DataFrame, pd.DataFrame]:
    history: list[dict[str, int | float | bool]] = []
    features: list[dict[str, int | float]] = []
    for player in range(1, 49):
        home = player <= 24
        for gw in range(1, 16):
            minutes = (0, 12, 42, 75, 90)[(player + 2 * gw) % 5]
            history.append({
                "player_id": player,
                "fixture_id": 100 + gw,
                "gameweek_id": gw,
                "was_home": home,
                "opponent_club_id": 2 if home else 1,
                "starts": int(minutes > 45),
                "minutes": minutes,
                "expected_goals": 0.0 if (player + gw) % 3 else 0.04 * (1 + player % 5),
            })
        for gw, fixture in ((16, 216), (17, -1), (18, 218), (18, 219), (21, 221)):
            features.append({
                "player_id": player,
                "fixture_id": fixture,
                "gameweek_id": gw,
                "position_id": 1 + player % 4,
                "club_id": 1 if home else 2,
                "p_start": 0.4 + 0.1 * (player % 4),
                "p_sub_in": 0.15,
                "p_dnp": 0.45 - 0.1 * (player % 4),
                "xmins_if_start": 80.0,
                "xmins_if_sub_in": 20.0,
                "p_60_if_start": 0.8,
                "p_60_if_sub_in": 0.0,
                "per90_xg": 0.1 + 0.03 * (player % 4),
                "per90_xa": 0.05,
                "per90_goals_conceded": 1.2,
                "difficulty": 2.0 + player % 3,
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
    assert isinstance(candidate, DefXgShrinkChallengerModel)
    prototype = _frozen_model()
    candidate.fit(history)
    prototype.fit(history)
    actual = candidate.predict(features, horizon=6)
    pd.testing.assert_frame_equal(actual, prototype.predict(features, horizon=6), check_exact=True)

    if scenario == "learned":
        champion = DefXgShrinkChallengerModel()
        champion.fit(history)
        baseline = champion.predict(features, horizon=6)
        late = actual["gameweek_id"].eq(21)
        assert actual.loc[late, "p_start"].ne(baseline.loc[late, "p_start"]).any()
        outfield = features["position_id"].ne(1) & features["fixture_id"].ge(0)
        assert actual.loc[outfield, "xp_goals"].ne(baseline.loc[outfield, "xp_goals"]).any()


def test_serving_model_closure_binds_the_discovered_bundle_and_champion() -> None:
    models = ("def_xg_shrink_challenger", _NAME)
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
    assert isinstance(candidate, DefXgShrinkChallengerModel)
    candidate.fit(history)
    expected = candidate.predict(features, horizon=6)
    invalid_history = pd.concat([history, history.iloc[[0]].assign(minutes=90, expected_goals=2.0)])

    with pytest.raises(ValueError, match="unique player-fixture history keys"):
        candidate.fit(invalid_history)

    pd.testing.assert_frame_equal(candidate.predict(features, horizon=6), expected, check_exact=True)

import pandas as pd
import pytest

from features.role_persistence import RoleAssessment, RoleCohort
from models.face_value_challenger import FaceValueChallengerModel
from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model
from models.learned_start_challenger import RolePersistenceConfig, target_start_probabilities
from test_bundle_292_minutes_goals import _fixture_frames


def test_explicit_benchmark_matches_champion_exactly() -> None:
    history, features = _fixture_frames()
    benchmark = GlmDefL10SupK8Model()
    candidate = GlmDefL10SupK8Model(role_persistence=RolePersistenceConfig(0.70, {}))
    for model in (benchmark, candidate):
        model.fit(history)
    pd.testing.assert_frame_equal(
        candidate.predict(features, 6), benchmark.predict(features, 6), check_exact=True
    )


def test_verified_roles_change_only_signed_persistence_and_preserve_opening() -> None:
    history, features = _fixture_frames()
    benchmark = GlmDefL10SupK8Model()
    benchmark.fit(history)
    champion = benchmark.predict(features, 6)
    base_model = FaceValueChallengerModel()
    base_model.fit(history)
    base = base_model.predict(features, 6)["p_start"]
    double_gameweek = champion["gameweek_id"].eq(18)
    positive = champion.loc[double_gameweek, "p_start"].gt(base[double_gameweek])
    pool = features.loc[positive.index].assign(positive=positive)
    promotion = pool.loc[pool["positive"]].iloc[0]
    demotion = pool.loc[~pool["positive"]].iloc[0]
    cohorts: tuple[RoleCohort, RoleCohort] = ("confirmed_promotion", "confirmed_demotion")
    roles = {
        int(row.player_id): RoleAssessment(
            player_id=int(row.player_id), club_id=int(row.club_id), cohort=cohort,
            reason="verified", alert=None, reviewed=False, counterpart_id=None,
            support_return_gameweek=None,
        )
        for row, cohort in zip((promotion, demotion), cohorts, strict=True)
    }
    candidate = GlmDefL10SupK8Model(role_persistence=RolePersistenceConfig(0.90, roles))
    candidate.fit(history)
    result = candidate.predict(features, 6)
    pd.testing.assert_frame_equal(
        result.loc[result["gameweek_id"].eq(16)], champion.loc[champion["gameweek_id"].eq(16)], check_exact=True
    )
    for row in (promotion, demotion):
        double = result["player_id"].eq(row.player_id) & result["gameweek_id"].eq(18)
        expected = base[double] + (0.90 / 0.70) ** 2 * (champion.loc[double, "p_start"] - base[double])
        assert result.loc[double, "p_start"].to_numpy() == pytest.approx(expected.to_numpy())
    demotion_double = result["player_id"].eq(demotion.player_id) & result["gameweek_id"].eq(18)
    pd.testing.assert_series_equal(
        result.loc[demotion_double, "p_sub_in"],
        champion.loc[demotion_double, "p_sub_in"], check_exact=False
    )
    assert result[["p_start", "p_sub_in", "p_dnp"]].sum(axis=1).to_numpy() == pytest.approx(1.0)
    pd.testing.assert_frame_equal(
        result[["xmins_if_start", "xmins_if_sub_in"]], champion[["xmins_if_start", "xmins_if_sub_in"]], check_exact=True
    )



@pytest.mark.parametrize(
    ("cohort", "return_gameweek", "expected_rate", "reason"),
    [
        ("temporary_cover", 13, 0.90, None),
        ("temporary_cover", 12, 0.70, "incumbent_return_boundary"),
        ("temporary_cover", None, 0.70, "uncertain_incumbent_return"),
        ("emerging_starter", None, 0.70, "reported"),
        ("potential_demotion", None, 0.70, "reported"),
        ("confirmed_demotion", None, 0.70, "learned_adjustment_sign_mismatch"),
        ("new_signing", None, 0.70, "reported"),
        ("disputed", None, 0.70, "reported"),
        ("unresolved", None, 0.70, "reported"),
    ],
)
def test_role_fallbacks_and_the_bounded_cover_window(
    cohort: RoleCohort, return_gameweek: int | None, expected_rate: float, reason: str | None,
) -> None:
    features = pd.DataFrame([
        {"player_id": player_id, "fixture_id": fixture_id, "gameweek_id": gw,
         "club_id": 1, "p_start": 0.5, "p_sub_in": 0.2, "p_dnp": 0.3}
        for player_id in (1, 2)
        for gw, fixture_id in ((10, 10), (11, -1), (12, 12), (12, 13))
    ])
    assessment = RoleAssessment(1, 1, cohort, "reported", support_return_gameweek=return_gameweek)
    targets = {}
    benchmark = target_start_probabilities(
        features, {1: 0.85, 2: 0.15}, 10, 0.70,
        role_persistence=RolePersistenceConfig(0.90, {1: assessment}), role_targets=targets,
    )
    assert benchmark[1, 10] == targets[1, 10][0]
    assert benchmark[1, 12] == pytest.approx(0.6211375)
    assert targets[1, 12] == targets[1, 13]
    target, detail = targets[1, 12]
    assert target == pytest.approx(0.7247375 if expected_rate == 0.90 else 0.6211375)
    assert detail.applied_decay == expected_rate
    assert detail.fallback_reason == reason
    assert detail.role_classification == ("disputed" if reason == "incumbent_return_boundary" else cohort)

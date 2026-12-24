import pandas as pd
import pytest

from backtesting.role_persistence_evaluation import (
    HARM_METRICS,
    DiagnosticProtocol,
    evaluate_pair,
    require_development_season,
)


def _forecast() -> pd.DataFrame:
    return pd.DataFrame([
        dict(issued_at="2025-08-29T12:00:00Z", player_id=4, fixture_id=fixture,
             club_id=2, gameweek_id=gameweek, forecast_horizon=horizon, input_hash="input",
             snapshot_id="snapshot", p_start=0.5, p_sub_in=0.25, p_dnp=0.25, p_60=0.4,
             expected_minutes=50.0, starter_minutes=85.0, substitute_minutes=30.0,
             expected_points=3.0, role_classification="confirmed_promotion", reviewed=False,
             goalkeeper=False, role_episode_id="episode", fallback_reason="", evidence_status="unreviewed")
        for fixture, gameweek, horizon in [(1, 3, 0), (2, 5, 2), (3, 5, 2), (4, 6, 3)]
    ])


def _outcomes() -> pd.DataFrame:
    return pd.DataFrame(dict(player_id=[4, 4, 4], fixture_id=[1, 2, 3],
                             starts=[1, 1, 0], minutes=[80, 75, 0], points=[5, 3, 0]))


def test_pairs_doubles_and_retains_fallback_but_never_imputes_missing_outcome() -> None:
    candidate = _forecast()
    candidate.loc[1, ["p_start", "p_dnp"]] = [0.6, 0.15]
    candidate.loc[2, "fallback_reason"] = "support_missing"
    report = evaluate_pair(_forecast(), candidate, _outcomes())
    future = next(row for row in report["groups"] if row["cohort"] == "role_change"
                  and row["horizon"] == "future")
    assert future["eligible"] == 3
    assert future["paired"] == 2
    assert future["exclusions"] == {"missing_outcome": 1}
    assert future["candidate_fallbacks"] == {"support_missing": 1}
    assert future["role_episodes"] == 1
    assert future["start_brier_a"] == pytest.approx(0.25)
    assert future["start_brier_b"] == pytest.approx(0.205)
    assert future["relative_start_brier_reduction"] == pytest.approx(0.18)
    assert report["forecast_verdict"] == "inconclusive"


def test_rejects_changed_opening_and_protects_historical_filter_and_live() -> None:
    candidate = _forecast()
    candidate.loc[0, ["p_start", "p_dnp"]] = [0.6, 0.15]
    with pytest.raises(ValueError, match="opening"):
        evaluate_pair(_forecast(), candidate, _outcomes())
    require_development_season("2025-26")
    for season in ("2024-25", "2026-27"):
        with pytest.raises(ValueError, match="development"):
            require_development_season(season)


def test_phase2_is_incremental_on_admissible_records_with_unavailable_fallback() -> None:
    forecast = _forecast()
    unavailable = evaluate_pair(forecast, forecast, _outcomes(), phase2_only=True)
    assert unavailable["status"] == "unavailable"
    candidate = forecast.copy()
    candidate.loc[1, ["p_start", "p_dnp", "evidence_status"]] = [0.6, 0.15, "admissible"]
    result = evaluate_pair(forecast, candidate, _outcomes(), phase2_only=True)
    assert result["admissible_count"] == 1
    assert result["excluded_without_admissible_evidence"] == 3
    assert result["opening_parity"]
    future = next(row for row in result["groups"] if row["cohort"] == "all" and row["horizon"] == "future")
    assert future["paired"] == 1
    assert future["start_brier_b"] == pytest.approx(0.16)


def test_paired_week_blocks_report_supported_harm_and_count_episodes_once() -> None:
    # Four origins with the same two role episodes. Repeated forecasts of the
    # same fixture have distinct issue timestamps, and share the same outcome.
    forecast = pd.concat([
        _forecast().iloc[[1]].assign(
            issued_at=f"2025-09-{gw + 10}T12:00:00Z", forecast_horizon=5-gw,
            player_id=pid, role_episode_id=f"episode-{pid}",
        )
        for gw in range(1, 5) for pid in (4, 5)
    ], ignore_index=True)
    actual = pd.DataFrame(dict(player_id=[4, 5], fixture_id=[2, 2], starts=[1, 1],
                               minutes=[80, 80], points=[3, 3]))
    candidate = forecast.assign(p_start=0.4, p_dnp=0.35)
    rules = DiagnosticProtocol(
        calibration_reference="synthetic-test-protocol", block_length=2, min_gameweeks=3,
        min_players=2, min_role_episodes=2, max_relative_brier_interval_width=0.1,
        material_harm_limits={metric: 0.05 for metric in HARM_METRICS},
    )
    result = evaluate_pair(forecast, candidate, actual, protocol=rules, comparisons=3)
    primary = next(row for row in result["groups"] if row["cohort"] == "role_change"
                   and row["horizon"] == "future")
    assert primary["supported"]
    assert primary["paired"] == 8
    assert primary["role_episodes"] == 2
    assert primary["relative_start_brier_interval_95"] == pytest.approx([-0.44, -0.44])
    assert "start_brier" in primary["material_harm"]
    all_future = next(row for row in result["groups"] if row["cohort"] == "all" and row["horizon"] == "future")
    assert "start_probability_drift" in all_future["material_harm"]
    assert result["forecast_verdict"] == "fail"
    missing = evaluate_pair(forecast, candidate, actual.iloc[:0], protocol=rules, comparisons=3)
    assert missing["forecast_verdict"] == "fail"
    assert missing["reason"] == "material_harm"

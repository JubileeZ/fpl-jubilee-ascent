import json

import pandas as pd
import pytest

from projections.lineup_review_scoring import score_review


def _forecast() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "element_type": [1] * 2 + [2] * 5 + [3] * 5 + [4] * 3,
            "web_name": [f"Player {pid}" for pid in range(1, 16)],
            "8_Pts": [float(pid) for pid in range(1, 16)],
            "8_xMins": 90.0,
            "8_p_dnp": 0.0,
        },
        index=range(1, 16),
    )


def _baseline() -> dict:
    return dict(lineup_ids=[1, 3, 4, 5, 8, 9, 10, 11, 12, 13, 14],
                bench_ids=[2, 6, 7, 15], captain_id=14, vice_id=13)


def test_review_compares_saved_and_optimal_same_forecast() -> None:
    result = score_review(_forecast(), range(1, 16), 8, _baseline(), None)

    assert result["baseline"]["expected_gw_score"] == 104.0
    assert result["optimum"]["expected_gw_score"] == 119.0
    assert result["optimum"]["delta_from_baseline"] == 15.0
    assert result["combined"] == result["optimum"]
    assert len(result["player_inputs"]) == 15
    json.dumps(result, allow_nan=False)


def test_review_groups_only_changes_required_for_legal_armbands() -> None:
    recommended = dict(lineup_ids=[2, 3, 4, 5, 8, 9, 10, 11, 12, 13, 15],
                       bench_ids=[1, 6, 7, 14], captain_id=13, vice_id=15)

    result = score_review(_forecast(), range(1, 16), 8, _baseline(), None, recommended)

    groups = {tuple(change["kind"] for change in row["changes"]): row for row in result["scenarios"]}
    keeper = groups["starter_swap",]
    assert keeper["lineup_ids"][0] == 2
    assert keeper["delta_from_baseline"] == 1.0
    linked = groups["starter_swap", "captain", "vice"]
    assert linked["lineup_ids"][0] == 1
    assert linked["captain_id"] == 13 and linked["vice_id"] == 15
    assert linked["delta_from_baseline"] == 0.0 and linked["near_tie"]
    assert len(groups) == 2
    assert result["combined"]["expected_gw_score"] == 105.0


def test_review_surfaces_a_near_tie_without_a_saved_lineup() -> None:
    forecast = _forecast()
    forecast.loc[14, "8_Pts"] = 14.95

    result = score_review(forecast, range(1, 16), 8, None, None)

    assert result["baseline"] is None
    assert result["optimum"]["delta_from_baseline"] is None
    challenger = next(row for row in result["near_ties"] if row["captain_id"] == 14)
    assert challenger["delta_from_optimum"] == -0.05
    assert challenger["expected_gw_score"] == 119.9


@pytest.mark.parametrize(("chip", "score"), [("benchboost", 119.0), ("triple_captain", 108.0)])
def test_review_preserves_active_chip_and_scores_captain_fallback(chip: str, score: float) -> None:
    forecast = _forecast()
    forecast.loc[14, ["8_Pts", "8_xMins", "8_p_dnp"]] = [0.0, 0.0, 1.0]

    result = score_review(forecast, range(1, 16), 8, _baseline(), chip)

    assert result["baseline"]["expected_gw_score"] == score
    captain = next(row for row in result["player_inputs"] if row["player_id"] == 14)
    assert captain["p_dnp"] == 1.0
    assert captain["p_appear"] == 0.0


def test_review_rejects_an_invalid_saved_assignment() -> None:
    baseline = _baseline()
    baseline["vice_id"] = 15

    with pytest.raises(ValueError, match="Baseline must be a legal assignment"):
        score_review(_forecast(), range(1, 16), 8, baseline, None)


def test_review_scores_bench_order_through_legal_autosubs() -> None:
    forecast = _forecast()
    forecast.loc[8, ["8_Pts", "8_xMins", "8_p_dnp"]] = [0.0, 0.0, 1.0]
    recommendation = {**_baseline(), "bench_ids": [2, 7, 6, 15]}

    result = score_review(forecast, range(1, 16), 8, _baseline(), None, recommendation)

    [bench_order] = result["scenarios"]
    assert bench_order["changes"] == [{"kind": "bench_order", "from_ids": [2, 6, 7, 15],
                                        "to_ids": [2, 7, 6, 15]}]
    assert result["baseline"]["expected_gw_score"] == 102.0
    assert bench_order["expected_gw_score"] == 103.0
    assert bench_order["delta_from_baseline"] == 1.0

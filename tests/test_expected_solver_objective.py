from itertools import permutations
from pathlib import Path

import pandas as pd
import pytest

from projections.expected_gw_score import PlayerGw, expected_gw_score
from solver.scenarios import annotate_plan_with_egs, compute_scenarios_digest
from solver.solver import prep_data, solve_multi_period_fpl
from solver.transfer_plan import serialize_transfer_plan
from test_solver_tightening import _build_synthetic_solver_inputs


@pytest.mark.parametrize("chip", ["", "tc", "bb", "fh"])
def test_expected_objective_scores_submitted_lineup(tmp_path: Path, chip: str) -> None:
    my_data, options, _ = _build_synthetic_solver_inputs(tmp_path, horizon=1)
    projections = pd.read_csv(options["projections_path"])
    projections["6_p_dnp"] = projections["ID"].map({1: 0.65, 2: 0.05, 5: 0.2, 12: 0.3, 15: 0.4}).fillna(0.0)
    projections.loc[projections["ID"] == 6, "6_Pts"] = -2.0
    projections.to_csv(options["projections_path"], index=False)
    squad_ids = set(range(1, 16))
    captain, vice = (2 if chip == "bb" else 12), 9
    if chip == "fh":
        squad_ids = (squad_ids - {7}) | {16}
    options.update(expected_fpl_scoring=True, weekly_hit_limit=0, ft_objective_mode="legacy_diff",
                   ft_value=0.0, ft_value_list={}, ft_use_penalty=0.0, itb_value=0.0,
                   spare_ft_hold_weight=0.0,
                   force_keep_gws=[(p, 6) for p in sorted(squad_ids)],
                   force_bench_gws=[(p, 6) for p in (1, 5, 6, 15)],
                   force_captain_gws=[(captain, 6)], force_vice_gws=[(vice, 6)])
    if chip:
        options[f"use_{chip}"] = [6]
    solution = solve_multi_period_fpl(prep_data(my_data, options), options)[0]
    picks = solution["picks"]
    lineup = picks[picks["lineup"] == 1]
    bench = picks[picks["bench"] >= 0].sort_values("bench")
    assert len(lineup) == 11
    assert list(bench["bench"]) == [0, 1, 2, 3]
    assert set(lineup["id"]) | set(bench["id"]) == squad_ids
    assert lineup["type"].value_counts().to_dict()[1] == 1
    assert lineup["type"].value_counts()[2] >= 3
    assert lineup["type"].value_counts()[3] >= 2
    assert lineup["type"].value_counts()[4] >= 1
    if chip:
        assert set(lineup["chip"]) == {chip.upper()}
    if chip == "bb":
        assert set(bench["multiplier"]) == {1}
    if chip == "fh":
        assert solution["statistics"][6]["pt"] == 0
    forecasts = projections.set_index("ID")
    players = {
        int(row.id): PlayerGw(int(row.id), int(row.type), forecasts.at[row.id, "6_Pts"],
                              1.0 - forecasts.at[row.id, "6_p_dnp"])
        for row in picks.itertuples()
    }
    expected = expected_gw_score(
        lineup_ids=lineup["id"].tolist(),
        bench_ids=bench["id"].tolist(),
        captain_id=int(lineup.loc[lineup["captain"] == 1, "id"].item()),
        vice_id=int(lineup.loc[lineup["vicecaptain"] == 1, "id"].item()),
        players=players,
        chip=chip,
    )
    best_order_score = max(
        expected_gw_score(
            lineup_ids=lineup["id"].tolist(), bench_ids=(1, *order),
            captain_id=captain, vice_id=vice, players=players, chip=chip,
        )
        for order in permutations((5, 6, 15))
    )
    assert solution["solver_certified"]
    assert expected == best_order_score
    assert solution["score"] == pytest.approx(expected, abs=5.1e-5)
    plan = serialize_transfer_plan(solution, champion="fixture", horizon=1, next_gw=6, decay_base=1)
    assert plan["meta"]["scoring_objective"] == "expected_fpl"
    assert annotate_plan_with_egs(plan, {})["horizon_egs"] == pytest.approx(expected, abs=5.1e-5)


def test_expected_free_hit_applies_autosub_objective_to_temporary_squad(tmp_path: Path) -> None:
    my_data, options, _ = _build_synthetic_solver_inputs(tmp_path, horizon=2)
    options.update(expected_fpl_scoring=True, use_fh=[6], force_keep_gws=[(16, 6)],
                   no_future_transfer=True, weekly_hit_limit=0)
    solution = solve_multi_period_fpl(prep_data(my_data, options), options)[0]
    picks = solution["picks"]
    week_one = picks.loc[(picks["week"] == 6) & (picks["squad"] == 1)]
    week_two = picks.loc[(picks["week"] == 7) & (picks["squad"] == 1)]
    assert 16 in set(week_one["id"])
    assert set(week_two["id"]) == {p["element"] for p in my_data["picks"]}
    assert list(sorted(week_one.loc[week_one["bench"] >= 0, "bench"])) == [0, 1, 2, 3]
    assert solution["statistics"][6]["pt"] == 0


def test_expected_scoring_cache_distinguishes_objective_and_forecast(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("solver.scenarios.DATA_DIR", tmp_path)
    forecast = tmp_path / "fixture.csv"
    forecast.write_text("ID,6_Pts,6_xMins,6_p_dnp\n1,2,90,0\n", encoding="utf-8")
    inputs = dict(processed_dir=tmp_path, target_gw=6, horizon=1, champion="fixture")
    baseline = compute_scenarios_digest(**inputs)
    experimental = compute_scenarios_digest(**inputs, expected_fpl_scoring=True)
    forecast.write_text("ID,6_Pts,6_xMins,6_p_dnp\n1,2,75,0.1\n", encoding="utf-8")

    assert experimental != baseline
    assert compute_scenarios_digest(**inputs, expected_fpl_scoring=True) != experimental
    assert compute_scenarios_digest(**inputs) == baseline

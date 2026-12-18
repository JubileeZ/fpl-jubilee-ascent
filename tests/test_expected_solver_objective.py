from itertools import permutations
from pathlib import Path

import highspy
import pandas as pd
import pytest

from projections.expected_gw_score import PlayerGw, expected_gw_score
from solver.autosub_objective import expected_autosub_points, reference_bench_weights
from solver.scenarios import annotate_plan_with_egs, compute_scenarios_digest
from solver.solver import prep_data, solve_multi_period_fpl
from solver.transfer_plan import serialize_transfer_plan
from test_solver_tightening import _build_synthetic_solver_inputs


def test_reference_bench_weights_skip_forward_to_cover_absent_defender() -> None:
    positions = dict(enumerate((1, 1, 2, 2, 2, 2, 2, 3, 3, 3, 3, 3, 4, 4, 4), 1))
    points = dict(enumerate((5, 2, 10, 10, 10, 3, 2, 10, 10, 10, 10, 10, 12, 11, 8), 1))
    dnp = dict.fromkeys(positions, 0.0) | {1: 0.1, 3: 0.2, 6: 0.25}
    weights = reference_bench_weights(list(positions), positions, points, dnp, (3, 2, 1))
    assert weights[0, 1] == pytest.approx(0.1)
    assert weights[1, 4] == 0
    assert weights[2, 2] == pytest.approx(0.2)
    assert weights[3, 2] == pytest.approx(0.05)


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
    baseline = compute_scenarios_digest(**inputs, bench_swap_proxy=False)
    experimental = compute_scenarios_digest(**inputs, expected_fpl_scoring=True)
    forecast.write_text("ID,6_Pts,6_xMins,6_p_dnp\n1,2,75,0.1\n", encoding="utf-8")

    assert experimental != baseline
    assert compute_scenarios_digest(**inputs, expected_fpl_scoring=True) != experimental
    assert compute_scenarios_digest(**inputs, bench_swap_proxy=False) == baseline
    assert compute_scenarios_digest(**inputs) != baseline


@pytest.mark.parametrize("chip", ["bb", "fh"])
def test_proxy_plan_polishes_legal_xi_with_overrides(tmp_path: Path, chip: str) -> None:
    from solver.lineup_selection import polish_transfer_plan

    my_data, options, _ = _build_synthetic_solver_inputs(tmp_path, horizon=2)
    options.update(bench_swap_proxy=True, force_bench_gws=[(1, 6), (15, 6)],
                   force_captain_gws=[(2, 6)], force_vice_gws=[(9, 6)])
    options[f"use_{chip}"] = [6]
    if chip == "fh":
        options.update(force_keep_gws=[(16, 6)], no_future_transfer=True)
    else:
        options["num_transfers"] = 0
    data = prep_data(my_data, options)
    solution = solve_multi_period_fpl(data, options)[0]
    plan = serialize_transfer_plan(solution, champion="fixture", horizon=2, next_gw=6, decay_base=1)
    original = [(w["squad_ids"], w["buy"], w["sell"], w["chip"]) for w in plan["weeks"]]
    polish_transfer_plan(plan, data, options)
    assert original == [(w["squad_ids"], w["buy"], w["sell"], w["chip"]) for w in plan["weeks"]]
    week = plan["weeks"][0]
    assert len(week["lineup_ids"]) == 11
    assert len(week["bench_ids"]) == 4
    assert week["bench_ids"][0] == 1 and 15 in week["bench_ids"]
    assert (week["captain_id"], week["vice_id"]) == (2, 9)
    assert week["expected_gw_score"] == pytest.approx(week["xp"])
    assert week["expected_gw_score"] == expected_gw_score(
        lineup_ids=week["lineup_ids"], bench_ids=week["bench_ids"], captain_id=2, vice_id=9,
        players={p: PlayerGw(p, int(data["merged_data"].at[p, "element_type"]),
                             float(data["merged_data"].at[p, "6_Pts"]), 1.0)
                 for p in week["squad_ids"]},
        chip=chip,
    )
    if chip == "bb":
        assert week["xp"] == 122.0
    else:
        assert 16 in week["squad_ids"]
        assert set(plan["weeks"][1]["squad_ids"]) == set(range(1, 16))


def test_proxy_cli_plan_writer_applies_exact_lineup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json

    from commands.solve import execute_transfer_plan

    my_data, options, _ = _build_synthetic_solver_inputs(tmp_path, horizon=1)
    monkeypatch.setattr("commands.solve.build_my_data_from_parquet", lambda _: my_data)
    monkeypatch.setattr("commands.solve.pad_solver_csv_horizon", lambda *_: None)
    options.update(bench_swap_proxy=True, datasource="fixture")
    output = tmp_path / "solution.json"
    plan = execute_transfer_plan(options, processed_dir=tmp_path, target_gw=6, solution_path=output)
    assert json.loads(output.read_text()) == plan
    assert plan["meta"]["lineup_selection"] == "exact_fixed_squad"
    assert plan["horizon_egs"] == plan["weeks"][0]["expected_gw_score"]
    assert "Buy:" in plan["summary"]


@pytest.mark.parametrize("formation", [(d, m, 10 - d - m) for d in range(3, 6)
                                       for m in range(2, 6) if 1 <= 10 - d - m <= 3])
def test_compressed_autosub_objective_matches_masks_for_every_formation(
    formation: tuple[int, int, int],
) -> None:
    caps = {2: 5, 3: 5, 4: 3}
    positions = [1, *(pos for pos, count in enumerate(formation, 2) for _ in range(count))]
    reserves = [pos for pos, count in reversed(list(enumerate(formation, 2)))
                for _ in range(caps[pos] - count)]
    positions.extend([1, *reserves])
    lineup_ids = tuple(range(11))
    probabilities = [0.4, 0.0, 0.75, 1.0, 0.7, 0.8, 1.0, 0.9, 1.0, 1.0, 0.6,
                     0.6, 0.55, 1.0, 0.0]
    players = {
        p: PlayerGw(p, pos, probabilities[p] * (-3.0 if p == 12 else p + 2.0), probabilities[p])
        for p, pos in enumerate(positions)
    }
    model = highspy.Highs()
    model.setOptionValue("output_flag", False)
    actual, expected = [], []
    for outfield_order in permutations((12, 13, 14)):
        bench_ids = (11, *outfield_order)
        lineup = {p: model.addVariable(lb=int(p < 11), ub=int(p < 11)) for p in players}
        bench = {
            (p, slot): model.addVariable(lb=int(p == bench_ids[slot]), ub=int(p == bench_ids[slot]))
            for p, player in players.items() for slot in ((0,) if player.position_id == 1 else (1, 2, 3))
        }
        actual.append(expected_autosub_points(
            model, lineup=lineup, bench=bench, positions=dict(enumerate(positions)), position_caps=caps,
            points={p: player.xp for p, player in players.items()},
            dnp={p: 1.0 - player.p_appear for p, player in players.items()},
            bench_boost=0, vacancies=(3, 2, 1, 4),
        ))
        full = expected_gw_score(lineup_ids=lineup_ids, bench_ids=bench_ids,
                                 captain_id=2, vice_id=3, players=players)
        without_bench = expected_gw_score(lineup_ids=lineup_ids, bench_ids=(),
                                          captain_id=2, vice_id=3, players=players)
        expected.append(full - without_bench)
    model.maximize(model.qsum(actual))
    assert model.getModelStatus() == highspy.HighsModelStatus.kOptimal
    assert [model.val(term) for term in actual] == pytest.approx(expected, abs=1.01e-4)

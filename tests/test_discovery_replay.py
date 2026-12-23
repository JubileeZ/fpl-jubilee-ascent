import pandas as pd

from commands.evaluate_discovery import role_outcomes


def test_role_outcomes_skip_blanks_count_doubles_and_exclude_incomplete_windows() -> None:
    history = pd.DataFrame([
        {"player_id": pid, "fixture_id": i, "gameweek_id": gw, "kickoff_time": f"2025-09-{i:02d}",
         "starts": int(flag)}
        for pid, flags in [(1, "000001111"), (2, "111111000"), (3, "00000111"), (4, "101010001")]
        for i, (gw, flag) in enumerate(zip([1, 2, 3, 4, 5, 5, 7, 8, 9], flags, strict=False), 1)
    ])
    assert role_outcomes(history, 7) == {1: "gain", 2: "loss", 4: "stable"}


def test_score_preserves_unobserved_players_and_counts_shared_misses() -> None:
    from commands.evaluate_discovery import score

    a, b = score(7, {1, 2, 3}, {"a": {2}, "b": {3}}, {1: "gain", 2: "loss"}, 0)
    assert a["hits"] == a["hit_losses"] == a["missed_by_all"] == 1
    assert b["selected_known"] == 0 and b["missed"] == 2 and b["excluded"] == 1


def test_paired_summary_matches_queue_capacity() -> None:
    from commands.evaluate_discovery import score, summarize

    queues = {"production": {1}, "legacy": {2}, "shadow18": {1}, "shadow30": {1}}
    rows = [r for gw in range(1, 7) for r in score(gw, {1, 2}, queues, {1: "gain", 2: "stable"}, 4)]
    totals = summarize(pd.DataFrame(rows)).set_index("policy")
    assert totals.at["shadow18", "delta_vs_control"] == 1
    assert totals.at["shadow18", "lower"] == 1
    assert totals.at["shadow30", "delta_vs_control"] == 0


def test_audit_samples_outside_union_with_weights_and_blind_order() -> None:
    from features.shadow_queue import audit_sample

    players = pd.DataFrame({
        "club_id": [1, 1, 1, 2, 2], "position_id": [3, 3, 3, 2, 2],
        "next_minutes": [45.0, 45.0, 45.0, 0.0, 80.0],
    }, index=[1, 2, 3, 4, 5])
    audit = audit_sample(players, {1, 6}, gw=5, limit=3)
    assert audit == audit_sample(players.iloc[::-1], {6, 1}, gw=5, limit=3)
    assert len(audit["blind_ids"]) == len(set(audit["blind_ids"])) == 5
    assert {1, 4, 5, 6} <= set(audit["blind_ids"])
    assert sorted(row["probability"] for row in audit["outside"]) == [0.5, 1, 1]
    assert len(audit_sample(players, {1}, gw=5, limit=1)["outside"]) == 1


def test_excluding_injury_leader_restores_live_player_order_on_ties() -> None:
    from commands.evaluate_discovery import discretionary_market

    market = pd.DataFrame({
        "position_id": [3, 3, 3], "band": [4, 5, 4], "next_gw": [6, 4, 4],
        "short": [16, 11, 11], "projected_points": [40, 33, 30], "value": [0.7, 0.4, 0.4],
        "rank": [1, 1, 2],
    }, index=[9, 2, 1])
    roles = pd.DataFrame({"impact": [1, 1], "now_cost": [50, 50]}, index=[2, 1])
    market, roles = discretionary_market(market, roles, {9})
    assert market.index.tolist() == roles.index.tolist() == [1, 2]

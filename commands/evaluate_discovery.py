"""Offline Phase 1 comparison. No planner receipts, solutions or live inputs."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, cast

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
TOPIC = ROOT / "docs/research/transfer-planner-v2"
REPLAY_GAMEWEEKS = range(1, 39)
REPLAY_LAGS = (4, 0)
SHADOW_BUDGETS = (18, 30)
BLOCK_SEED = 413
BLOCK_DRAWS = 2000
BLOCK_LENGTH = 5


def role_outcomes(history: pd.DataFrame, gw: int, lag: int = 0) -> dict[int, str]:
    """Classify independent observed starts. Never pass this table to a queue."""
    ordered = history.sort_values(["kickoff_time", "fixture_id"])
    before = ordered.loc[ordered.gameweek_id < gw].groupby("player_id").tail(6 + lag)
    after = ordered.loc[ordered.gameweek_id >= gw].groupby("player_id").head(3)
    eligible = before.groupby("player_id").starts.count().eq(6 + lag)
    past = before.groupby("player_id").head(6).groupby("player_id").starts.sum()
    future = after.groupby("player_id").starts.agg(["count", "sum"])
    ids = eligible[eligible].index.intersection(future.index[future["count"].eq(3)])
    return {
        int(pid): "gain" if old <= 2 and new >= 2 else "loss" if old >= 4 and new <= 1 else "stable"
        for pid, old, new in zip(ids, past.loc[ids], future.loc[ids, "sum"], strict=True)
    }


def discretionary_market(
    market: pd.DataFrame, role: pd.DataFrame, protected: set[int],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Restore live ID tie order before reranking after mandatory triage."""
    market = market.drop(index=list(protected), errors="ignore").sort_index()
    market["rank"] = market.groupby(["position_id", "band"])[
        ["next_gw", "short", "projected_points"]
    ].rank(ascending=False, method="min").min(axis=1)
    market = market.sort_values(["rank", "value", "next_gw"], ascending=[True, False, False], kind="stable")
    role = role.drop(index=list(protected), errors="ignore").sort_index()
    role["rank"] = market["rank"].reindex(role.index)
    role = role.sort_values(["impact", "rank", "now_cost"], ascending=[False, True, True], kind="stable")
    return market, role


def compare(gw: int, frames: tuple[pd.DataFrame, ...]) -> dict[str, set[int]]:
    from backtesting.discovery_inputs import protected_market
    from commands.transfer_scouting import recent_roles, review_queue
    from features.shadow_queue import build_queue, prepare_discovery

    history, players, fixtures, market, role = frames
    if not history.gameweek_id.lt(gw).all() or not market.index.is_unique:
        raise ValueError("Expected unique market and pre-deadline history")
    protected = protected_market(players)
    sudden = recent_roles(history, cast(pd.Series, market["baseline_xmins"]).dropna(), gw)
    discovery = prepare_discovery(history, players, gw, fixtures, sudden["signal"].to_dict())
    market, role = discretionary_market(market, role, protected)
    queues = {
        name: {row["player_id"] for row in review_queue(market, role, {}, position_quotas=quota)}
        for name, quota in (("production", True), ("legacy", False))
    }
    for budget in SHADOW_BUDGETS:
        limit = budget + len(protected)
        result = build_queue(discovery, market, role, protected, limit)
        if result["unresolved_protected_ids"]:
            raise ValueError("Protected coverage failed")
        ordered = [pid for pid in result["selected_ids"] if pid not in protected]
        if len(set(ordered)) != len(ordered) or len(ordered) > budget:
            raise ValueError("Invalid shadow selection")
        if result != build_queue(discovery, market, role, protected, limit):
            raise ValueError("Non-reproducible shadow selection")
        queues[f"shadow{budget}"] = set(ordered)
    queues["protected"] = protected
    return queues


def score(gw: int, population: set[int], queues: dict[str, set[int]],
          outcomes: dict[int, str], lag: int) -> list[dict[str, Any]]:
    known = population.intersection(outcomes)
    gains = {pid for pid in known if outcomes[pid] == "gain"}
    losses = {pid for pid in known if outcomes[pid] == "loss"}
    changes = gains | losses
    outside = changes.difference(*queues.values())
    result = []
    for name, picks in queues.items():
        if not picks.issubset(population):
            raise ValueError("Queue includes players outside common market")
        capacity = 18 if name in ("legacy", "shadow18") else 30
        result.append(dict(gw=gw, lag=lag, policy=name, population=len(population),
            capacity=capacity, underfilled=int(len(picks) < capacity),
            eligible=len(known), excluded=len(population - known), selected=len(picks),
            selected_known=len(picks & known), gains=len(gains), losses=len(losses),
            hit_gains=len(gains & picks), hit_losses=len(losses & picks),
            hits=len(changes & picks), missed=len(changes - picks), missed_by_all=len(outside)))
    return result


def summarize(frame: pd.DataFrame) -> pd.DataFrame:
    """Paired moving-block interval against the corresponding capacity control."""
    rows = []
    counts = ["population", "eligible", "excluded", "selected", "selected_known", "gains",
              "losses", "hit_gains", "hit_losses", "hits", "missed", "missed_by_all"]
    for lag, group in frame.groupby("lag"):
        hits = group.pivot(index="gw", columns="policy", values="hits")
        base = group[group.policy == "production"].set_index("gw").loc[hits.index]
        total = (base.gains + base.losses).to_numpy()
        rng = np.random.default_rng(BLOCK_SEED)
        blocks = (len(total) + BLOCK_LENGTH - 1) // BLOCK_LENGTH
        starts = rng.integers(0, len(total) - BLOCK_LENGTH + 1, (BLOCK_DRAWS, blocks))
        idx = (starts[:, :, None] + np.arange(BLOCK_LENGTH)).reshape(BLOCK_DRAWS, -1)[:, :len(total)]
        denom = total[idx].sum(axis=1)
        if not total.sum() or hits.isna().any().any():
            raise ValueError("Missing paired deadlines or observable changes")
        for policy in hits.columns:
            control = "legacy" if policy in ("legacy", "shadow18") else "production"
            delta = (hits[policy] - hits[control]).to_numpy()
            valid = denom > 0
            lower, upper = np.quantile(delta[idx].sum(axis=1)[valid] / denom[valid], [0.025, 0.975])
            summed = group.loc[group.policy == policy, counts].sum().to_dict()
            rows.append(dict(lag=lag, policy=policy, control=control, **summed, recall=summed["hits"] / total.sum(),
                             delta_vs_control=delta.sum() / total.sum(), lower=lower, upper=upper))
    return pd.DataFrame(rows)


def write_results(frame: pd.DataFrame, topic: Path = TOPIC) -> None:
    """Refresh companion tables and the results section from the same counts."""
    summary = summarize(frame)
    note = topic / "discovery-replay.md"
    prefix, marker, _ = note.read_text(encoding="utf-8").partition("## Replay results")
    if not marker:
        raise ValueError("Missing replay results heading")
    lines = [
        prefix + marker, "",
        "Source [summary](discovery_summary.csv) by `lag` and `policy`. "
        "See [deadlines](discovery_deadlines.csv) for `underfilled` and protected counts.", "",
        "| Lag | Queue | Gain hits | Loss hits | Hits / changes | Recall | Difference in pp (95% interval) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in summary.sort_values("lag", ascending=False, kind="stable").to_dict("records"):
        delta = "Control" if row["policy"] == row["control"] else (
            f"{100 * row['delta_vs_control']:+.2f} ({100 * row['lower']:+.2f} to {100 * row['upper']:+.2f})"
        )
        lines.append(f"| {row['lag']} | {row['policy']} | {row['hit_gains']} | {row['hit_losses']} | "
                     f"{row['hits']} / {row['gains'] + row['losses']} | {row['recall']:.2%} | {delta} |")
    frame.to_csv(topic / "discovery_deadlines.csv", index=False)
    summary.to_csv(topic / "discovery_summary.csv", index=False)
    note.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(summary.to_string(index=False))


def main() -> None:
    from backtesting.discovery_inputs import inputs, replay_input_manifest
    from features import shadow_discovery, shadow_queue
    from features.live_snapshot import atomic_write_json

    provenance = replay_input_manifest()
    policy_paths = (Path(__file__), Path(shadow_queue.__file__), Path(shadow_discovery.__file__),
                    ROOT / "backtesting/discovery_inputs.py", ROOT / "commands/transfer_scouting.py")
    provenance["policy_sha256"] = {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in policy_paths
    }
    provenance["settings"] = {
        "gameweeks": list(REPLAY_GAMEWEEKS), "lags": REPLAY_LAGS, "shadow_budgets": SHADOW_BUDGETS,
        "bootstrap_seed": BLOCK_SEED, "bootstrap_draws": BLOCK_DRAWS, "block_length": BLOCK_LENGTH,
    }
    history = pd.read_parquet(ROOT / "data/archive/2025-26/processed/player_performances.parquet")
    required = ["player_id", "fixture_id", "gameweek_id", "kickoff_time", "minutes"]
    if (history.duplicated(["player_id", "fixture_id"]).any()
            or not history.gameweek_id.between(1, 38).all()
            or not history.starts.isin([0, 1]).all()
            or not history.minutes.between(0, 90).all()
            or history[required].isna().to_numpy().any()):
        raise ValueError("Unexpected performance records")
    rows = []
    for gw in REPLAY_GAMEWEEKS:
        frames = inputs(gw)
        queues = compare(gw, frames)
        protected = queues.pop("protected")
        for lag in REPLAY_LAGS:
            for row in score(gw, set(frames[3].index) - protected, queues, role_outcomes(history, gw, lag), lag):
                rows.append({**row, "protected": len(protected)})
        print(f"GW{gw} complete", flush=True)
    if provenance["input_sha256"] != replay_input_manifest()["input_sha256"]:
        raise ValueError("Discovery replay inputs changed during the run")
    write_results(pd.DataFrame(rows))
    atomic_write_json(TOPIC / "discovery_manifest.json", provenance)


if __name__ == "__main__":
    main()

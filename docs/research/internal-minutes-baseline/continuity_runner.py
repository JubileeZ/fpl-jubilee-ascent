"""S-1 only. Replay dated Shield interventions against the serving Champion."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime
import json
from pathlib import Path
from typing import Any

import pandas as pd

import track_a_v2_runner as gate
import track_b_v2_runner as forecast
from features import internal_xmins as shield
from features.builder import attach_external_xmins
from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model

OUT = Path(__file__).resolve().parent
CACHE = gate.ROOT / ".tmp/agent/shield-continuity"
SEASON = "2025-26"
WORK = CACHE / SEASON
BASE = "shield"
ARMS = ("fringe_cap", "tenure_floor", "starter_floor")
Minutes = dict[tuple[int, int], float]


def interventions(
    players: pd.DataFrame,
    fixtures: pd.DataFrame,
    history: pd.DataFrame,
    gw: int,
    horizon: int,
    native: Minutes,
    seed_perfs: pd.DataFrame,
    seed_players: pd.DataFrame,
    reference: date,
    availability: pd.DataFrame,
    audit: list[dict[str, Any]],
) -> dict[str, Minutes]:
    """Alter dated injury cells before M1 allocation. Preserve all unrelated Shield rules."""
    assert history.empty or history.gameweek_id.max() < gw
    assert availability.empty or availability.gameweek_id.max() < gw
    weeks = list(range(gw, gw + horizon))
    seed = dict(seed_perfs=seed_perfs, seed_players=seed_players)
    hard, soft, post = shield.build_soft_shield_layers(
        players,
        fixtures,
        history,
        gw,
        horizon,
        **seed,
        native_mins_map=native,
        reference_date=reference,
        availability_history=availability,
    )
    filtered = shield.filter_depressed_post_return(players, fixtures, weeks, post, native)
    overrides = {arm: {**filtered, **soft, **hard} for arm in (BASE, *ARMS)}
    fit, tenure, _, _, priors = shield._fit_baseline_and_tenure(players, history, **seed)
    rates = shield._compute_healthy_start_rates(players, fixtures, history, priors, availability, gw)
    schedule, dates = shield._extract_club_schedule(fixtures, weeks)
    for row in players.loc[players.status == "i"].itertuples():
        pid, club = int(row.id), int(row.club_id)
        first = shield._resolve_return_gw(club, shield.parse_fpl_return_date(row.news, reference), weeks, dates)
        if first is None:
            continue
        steady = min(89.0, fit[pid] * rates[pid])
        peak = 0.0
        for week in range(first, gw + horizon):
            count = len(schedule.get((club, week), []))
            if not count:
                continue
            key = pid, week
            audit.append(
                {
                    "origin": gw,
                    "target": week,
                    "player": pid,
                    "fixtures": count,
                    "return_gw": first,
                    "tenure": tenure[pid],
                    "start_rate": rates[pid],
                    "steady": steady,
                    "native": native[key] / count,
                }
            )
            if not tenure[pid]:
                if week <= first + 1:
                    overrides["fringe_cap"][key] = min(hard[key], native[key])
                continue
            if week <= first + 1:
                # Keep the zero-chance lock and bound the ramp by its destination.
                peak = min(hard[key] / count, steady)
            else:
                peak = min(89.0, max(peak, steady, native[key] / count))
            overrides["tenure_floor"][key] = peak * count
            if rates[pid] >= 0.65:
                overrides["starter_floor"][key] = peak * count
    for values in overrides.values():
        values.update(
            shield.build_sparse_gkp_baseline(
                players,
                fixtures,
                history,
                gw,
                horizon,
                soft_overrides=values,
                **seed,
            )
        )
    return overrides


def prepare_deadline(origin: dict[str, Any], seed: Path) -> int:
    gw, deadline = int(origin["gw"]), origin["deadline_utc"]
    name = f"gw{gw:02d}"
    forecast._prepare_gw_layer1(SEASON, gw, deadline, str(seed), CACHE, model_class=GlmDefL10SupK8Model)
    source = WORK / "verified_inputs" / name
    cached = WORK / "layer1_cache" / name
    players = pd.read_parquet(cached / "snap_players.parquet")
    history = pd.read_parquet(source / "player_performances.parquet")
    native = (
        pd.read_parquet(cached / "native_mins.parquet")
        .set_index(["player_id", "gameweek_id"])
        .projected_minutes.to_dict()
    )
    horizon = min(gate.DEFAULT_HORIZON, 39 - gw)
    fixtures = pd.read_parquet(cached / "snap_fixtures.parquet")
    seed_perfs = pd.read_parquet(seed / "player_performances.parquet")
    seed_players = pd.read_parquet(seed / "players.parquet")
    reference = datetime.fromisoformat(deadline).date()
    availability = forecast.load_empirical_mirror_availability_history(SEASON, gw)
    audit: list[dict[str, Any]] = []
    maps = interventions(
        players,
        fixtures,
        history,
        gw,
        horizon,
        native,
        seed_perfs,
        seed_players,
        reference,
        availability,
        audit,
    )
    assert maps[BASE] == shield.build_frozen_internal_minutes_baseline(
        players,
        fixtures,
        history,
        gw,
        horizon,
        native_mins_map=native,
        seed_perfs=seed_perfs,
        seed_players=seed_players,
        reference_date=reference,
        availability_history=availability,
    )
    for row in audit:
        key = row["player"], row["target"]
        for arm, values in maps.items():
            row[arm] = values.get(key, native[key]) / row["fixtures"]
    (cached / "audit.json").write_text(json.dumps(audit))
    features = pd.read_parquet(cached / "df_feat_base.parquet")
    market = pd.read_parquet(
        source / "market.parquet",
        columns=[
            "player_id",
            "position_id",
            "club_id",
            "now_cost",
            "purchase_eligible",
        ],
    )
    for arm, values in maps.items():
        model = GlmDefL10SupK8Model()
        model.fit(history)
        pred = model.predict(attach_external_xmins(features, values), horizon)
        wide = gate._wide_from_long(market, pred, range(gw, gw + horizon))
        long = gate._normalize_pred_for_minutes_eval(pred, players)
        for kind, frame in (("wide", wide), ("long", long)):
            path = WORK / f"{kind}_{arm}" / f"{name}.parquet"
            path.parent.mkdir(parents=True, exist_ok=True)
            frame.to_parquet(path, index=False)
    return gw


def diagnose() -> None:
    """Count comparable player-week cells, separating mechanical effects from decisions."""
    audit = pd.DataFrame(
        [
            row
            for gw in range(1, 39)
            for row in json.loads((WORK / f"layer1_cache/gw{gw:02d}/audit.json").read_text())
        ]
    )
    ramp = audit.target <= audit.return_gw + 1
    fringe = ~audit.tenure & ramp
    later = audit.tenure & ~ramp
    starters = later & (audit.start_rate >= 0.65)
    rows: list[dict[str, Any]] = []
    for arm in (BASE, *ARMS):
        changed = immediate = points = 0
        for gw in range(1, 39):
            baseline, candidate = [
                pd.read_parquet(WORK / f"wide_{name}/gw{gw:02d}.parquet").set_index("player_id")
                for name in (BASE, arm)
            ]
            delta = (candidate.filter(like="_xMins") - baseline.filter(like="_xMins")).abs()
            changed += int((delta > 1e-9).sum().sum())
            immediate += int((delta[f"{gw}_xMins"] > 1e-9).sum())
            points += int((candidate[f"{gw}_Pts"] != baseline[f"{gw}_Pts"]).sum())
        peak = audit[arm].where(ramp).groupby([audit.origin, audit.player]).transform("max")
        below = audit[arm] < peak - 1e-9
        now = audit.origin == audit.target
        rows.append(
            {
                "arm": arm,
                "fringe_ramp_cells": fringe.sum(),
                "t0_return_cells": now.sum(),
                "t0_zero_returns": (now & (audit[arm] == 0)).sum(),
                "above_native": (fringe & (audit[arm] > audit.native + 1e-9)).sum(),
                "tenured_post_cells": later.sum(),
                "below_ramp": (later & below).sum(),
                "starter_post_cells": starters.sum(),
                "starter_below_ramp": (starters & below).sum(),
                "starter_above_steady": (starters & (audit[arm] > audit.steady + 1e-9)).sum(),
                "t05_changed_xmins": changed,
                "t0_changed_xmins": immediate,
                "t0_changed_xp": points,
            }
        )
    pd.DataFrame(rows).to_csv(OUT / "continuity_diagnosis.csv", index=False)


def stage_one() -> None:
    rows: list[dict[str, Any]] = []
    for arm in (BASE, *ARMS):
        metrics = gate.evaluate_stage1(SEASON, arm, cache_root=CACHE)
        row = {"season": SEASON, "arm": arm, **metrics}
        if arm != BASE:
            guard = gate.compute_stage1_points_mse_guard(SEASON, arm, BASE, cache_root=CACHE)
            result = gate.evaluate_layer2_stage1(
                gate._stage1_metrics_from_dict(metrics),
                gate._stage1_metrics_from_dict(rows[0]),
                t0_xp_rmse_guard=guard,
            )
            row.update(points_mse_guard=guard.status, stage1_pass=result.passed, reasons="|".join(result.reasons))
        rows.append(row)
        print(row, flush=True)
    pd.DataFrame(rows).to_csv(OUT / "continuity_stage1.csv", index=False)


def paired() -> None:
    summaries: list[dict[str, Any]] = []
    deadlines: list[dict[str, Any]] = []
    for arm in ARMS:
        _, report = gate.evaluate_stage2_paired(
            SEASON,
            arm,
            baseline_arm=BASE,
            cache_root=CACHE,
            model_version_prefix="continuity-glm",
            workers=4,
        )
        assert report.gameweeks == tuple(range(1, 39))
        for pair in report.comparisons:
            deadlines.append(
                {
                    "arm": arm,
                    "gw": pair.gameweek,
                    "pre_state_hash": pair.pre_state_hash,
                    "base_status": pair.champion_certificate.termination_status,
                    "arm_status": pair.candidate_certificate.termination_status,
                    "base_gap": pair.champion_certificate.relative_gap,
                    "arm_gap": pair.candidate_certificate.relative_gap,
                    "same_transfers": pair.transfers_identical,
                    "xi_overlap": pair.xi_overlap_count,
                    "same_captain": pair.captain_identical,
                    "base_net": pair.champion_1gw.realized,
                    "arm_net": pair.candidate_1gw.realized,
                    "realized": pair.delta_1gw.realized,
                    "process": pair.delta_1gw.process,
                    "blend50": pair.delta_1gw.blend50,
                }
            )
        row = {
            "season": SEASON,
            "arm": arm,
            "paired_gws": len(report.comparisons),
            "delta_realized": report.sum_delta_realized,
            "delta_process": report.sum_delta_process,
            "delta_blend50": report.sum_delta_blend50,
            "nonzero_gws": report.nonzero_delta_gws_blend50,
            "p_harm_blend50": report.hac_blend50.p_value_harm,
            "hgw_decayed_blend50": report.sum_delta_hgw_decayed_blend50,
            "paired_pass": report.sum_delta_blend50 > 0 and report.sum_delta_realized >= 0,
        }
        print(row, flush=True)
        summaries.append(row)
    pd.DataFrame(summaries).to_csv(OUT / "continuity_paired.csv", index=False)
    pd.DataFrame(deadlines).to_csv(OUT / "continuity_deadlines.csv", index=False)


def main() -> None:
    gate.assert_historical_eval_season(SEASON, purpose="dev")
    print("serial-safe max_concurrent_runs=1, 4 workers per run", flush=True)
    if (WORK / "layer1_cache").exists():
        raise FileExistsError("Use a fresh .tmp/agent/shield-continuity directory")
    manifest, seed = forecast.stage_s1_inputs(WORK)
    anchor = gate.solve_ownership_anchor(
        pd.read_parquet(WORK / "verified_inputs/gw01/market.parquet"),
        SEASON,
        gameweek=1,
        anchor_type="opening",
        schema=gate.UniverseSchema(eligibility_col="purchase_eligible"),
    )
    calendar = [[int(r["gameweek"]), str(r["chip"])] for r in manifest["shared_chip_calendar"]]
    (WORK / "meta.json").write_text(
        json.dumps(
            {
                "season": SEASON,
                "anchor": anchor.to_dict(),
                "chip_calendar": calendar,
            }
        )
    )
    with ProcessPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(prepare_deadline, origin, seed) for origin in manifest["origins"]]
        for job in jobs:
            print("Prepared GW", job.result(), flush=True)
    diagnose()
    stage_one()
    paired()


if __name__ == "__main__":
    main()

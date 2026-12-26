"""Certified ADR 0074 / ADR 0076 qualification runner for ``l1_healthy_frac`` vs ``shield``.

Phases (run strictly in order; S-2 is gated on S-1 + S-1 K=3 passing):
  --phase s1    : 15/15 S-1 projection guards + certified S-1 1-GW paired MILP (600s, gap=0.0, threads=1)
  --phase s1_k3 : S-1 K=3 Multi-Calendar Rolling Guardrail
  --phase s2    : 1 untuned S-2 (2024-25) look: 14/14 guards + certified S-2 1-GW paired MILP
  --phase s2_k3 : S-2 K=3 Multi-Calendar Rolling Guardrail

Zero edits to ``models/``, ``features/``, or ``config/model_selection.json``.
``2026-27`` strictly sealed.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from datetime import datetime
import json
from pathlib import Path
import sys
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
BASELINE_DIR = ROOT / "docs/research/internal-minutes-baseline"
IDEATION_DIR = ROOT / "docs/research/candidate-ideation"
THIS_DIR = Path(__file__).resolve().parent
for _p in (ROOT, BASELINE_DIR, IDEATION_DIR, THIS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import compare_historical_replays as cmp_hr  # noqa: E402
import l1_avail_runner as l1r  # noqa: E402
import stage1_runner as s1  # noqa: E402
import track_a_v2_runner as gate  # noqa: E402
import track_b_v2_runner as forecast  # noqa: E402
from backtesting.historical_qualification import (  # noqa: E402
    HARD_CORE_GUARD_NAMES,
    evaluate_s1_dev_gate,
    evaluate_s2_filter_gate,
    evaluate_tiered_projection_guards,
    guard_applicability_for_season,
)
from backtesting.paired_decision_eval import assert_historical_eval_season  # noqa: E402
from backtesting.promotion_evidence import (  # noqa: E402
    GUARD_SEMANTICS,
    _guards_from_rows,
    derive_s1_guard_margins,
    group_projection_gameweeks,
)
from features import builder as fb  # noqa: E402
from features import internal_xmins as shield  # noqa: E402
from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model  # noqa: E402
from s2_historical_replay_inputs import stage_s2_inputs  # noqa: E402

CACHE = l1r.CACHE
BASE = "shield"
CAND = "l1_healthy_frac"
MODEL_PREFIX = "l1-avail-glm"


def _ensure_meta(season: str, manifest: dict[str, Any]) -> None:
    work = CACHE / season
    meta_path = work / "meta.json"
    if meta_path.is_file():
        return
    market_gw1 = pd.read_parquet(work / "verified_inputs/gw01/market.parquet")
    anchor = gate.solve_ownership_anchor(
        market_gw1,
        season,
        gameweek=1,
        anchor_type="opening",
        schema=gate.UniverseSchema(eligibility_col="purchase_eligible"),
    )
    calendar = [[int(r["gameweek"]), str(r["chip"])] for r in manifest["shared_chip_calendar"]]
    meta_path.write_text(
        json.dumps({"season": season, "anchor": anchor.to_dict(), "chip_calendar": calendar}, indent=2) + "\n",
        encoding="utf-8",
    )


def _prepare_proj_gw(season: str, origin: dict[str, Any], seed_str: str, *, also_wide_long: bool) -> int:
    gw, deadline = int(origin["gw"]), str(origin["deadline_utc"])
    name = f"gw{gw:02d}"
    work = CACHE / season
    seed = Path(seed_str)
    proj_base = work / f"proj_{BASE}" / f"{name}.parquet"
    proj_cand = work / f"proj_{CAND}" / f"{name}.parquet"
    if proj_base.is_file() and proj_cand.is_file() and not also_wide_long:
        return gw

    forecast._prepare_gw_layer1(season, gw, deadline, seed_str, CACHE, model_class=GlmDefL10SupK8Model)
    source = work / "verified_inputs" / name
    cached = work / "layer1_cache" / name
    players = pd.read_parquet(cached / "snap_players.parquet")
    fixtures = pd.read_parquet(cached / "snap_fixtures.parquet")
    history = pd.read_parquet(source / "player_performances.parquet")
    features_base = pd.read_parquet(cached / "df_feat_base.parquet")
    native_base: s1.MinutesMap = (
        pd.read_parquet(cached / "native_mins.parquet")
        .set_index(["player_id", "gameweek_id"])
        .projected_minutes.to_dict()
    )
    market = pd.read_parquet(
        source / "market.parquet",
        columns=["player_id", "position_id", "club_id", "now_cost", "purchase_eligible"],
    )
    seed_perfs = pd.read_parquet(seed / "player_performances.parquet")
    seed_players = pd.read_parquet(seed / "players.parquet")
    reference = datetime.fromisoformat(deadline).date()
    availability = forecast.load_empirical_mirror_availability_history(season, gw)
    horizon = min(gate.DEFAULT_HORIZON, 39 - gw)

    assert history.empty or int(history["gameweek_id"].max()) < gw
    assert availability.empty or int(availability["gameweek_id"].max()) < gw

    # Baseline shield
    if not proj_base.is_file() or also_wide_long:
        shield_map = shield.build_frozen_internal_minutes_baseline(
            players, fixtures, history, gw, horizon,
            native_mins_map=native_base, seed_perfs=seed_perfs, seed_players=seed_players,
            reference_date=reference, availability_history=availability,
        )
        m_base = GlmDefL10SupK8Model()
        m_base.fit(history)
        pred_base = m_base.predict(fb.attach_external_xmins(features_base, shield_map), horizon)
        proj_base.parent.mkdir(parents=True, exist_ok=True)
        pred_base.to_parquet(proj_base, index=False)
        if also_wide_long:
            wide = gate._wide_from_long(market, pred_base, range(gw, gw + horizon))
            long = gate._normalize_pred_for_minutes_eval(pred_base, players)
            for kind, frame in (("wide", wide), ("long", long)):
                p = work / f"{kind}_{BASE}" / f"{name}.parquet"
                p.parent.mkdir(parents=True, exist_ok=True)
                frame.to_parquet(p, index=False)

    # Candidate l1_healthy_frac (2-pass: native -> rebuild SP_Soft_Shield_M1 -> predict)
    if not proj_cand.is_file() or also_wide_long:
        m_nat = l1r._AvailLearnedStartGlmModel(
            mode=CAND, players=players, fixtures=fixtures, availability=availability
        )
        m_nat.fit(history)
        mod_native = s1._native_mins_map(m_nat.predict(features_base, horizon))
        arm_shield = shield.build_frozen_internal_minutes_baseline(
            players, fixtures, history, gw, horizon,
            native_mins_map=mod_native, seed_perfs=seed_perfs, seed_players=seed_players,
            reference_date=reference, availability_history=availability,
        )
        m_fin = l1r._AvailLearnedStartGlmModel(
            mode=CAND, players=players, fixtures=fixtures, availability=availability
        )
        m_fin.fit(history)
        pred_cand = m_fin.predict(fb.attach_external_xmins(features_base, arm_shield), horizon)
        proj_cand.parent.mkdir(parents=True, exist_ok=True)
        pred_cand.to_parquet(proj_cand, index=False)
        if also_wide_long:
            wide = gate._wide_from_long(market, pred_cand, range(gw, gw + horizon))
            long = gate._normalize_pred_for_minutes_eval(pred_cand, players)
            for kind, frame in (("wide", wide), ("long", long)):
                p = work / f"{kind}_{CAND}" / f"{name}.parquet"
                p.parent.mkdir(parents=True, exist_ok=True)
                frame.to_parquet(p, index=False)
    return gw


def _compute_tiered_guards(season: str, margins_override: dict[str, float] | None = None) -> tuple[Any, dict[str, float], pd.DataFrame]:
    work = CACHE / season
    known_players, outcomes = cmp_hr._actuals(season)
    zero = {sem[1]: 0.0 for sem in GUARD_SEMANTICS.values()}
    forecasts: dict[tuple[str, str], list[dict[str, Any]]] = {(season, BASE): [], (season, CAND): []}
    for arm in (BASE, CAND):
        for gw in range(1, 39):
            pred = pd.read_parquet(work / f"proj_{arm}" / f"gw{gw:02d}.parquet")
            pred = pred[pred["player_id"].isin(known_players)]
            for pid, target_gw in pred[["player_id", "gameweek_id"]].drop_duplicates().itertuples(index=False, name=None):
                outcomes.setdefault((season, int(target_gw), int(pid)), zero)
            forecasts[(season, arm)].extend(group_projection_gameweeks(pred, season, gw, outcomes))

    applicability = guard_applicability_for_season(season)
    applicable = {name: GUARD_SEMANTICS[name] for name, status in applicability.items() if status == "required"}
    margins = margins_override if margins_override is not None else derive_s1_guard_margins(forecasts[(season, BASE)])
    protocol = {
        "guard_specs": {
            name: {
                "forecast_field": sem[0],
                "outcome_field": sem[1],
                "loss": sem[2],
                "margin": margins[name],
                "alpha": 0.05,
                "direction": "lower_is_better",
            }
            for name, sem in applicable.items()
        },
        "projection_evaluation": {
            "applicability": {season: dict.fromkeys(applicable, "required")},
            "leads": list(range(6)),
            "weights": [1.0] * 6,
        },
    }
    guards = _guards_from_rows(
        {"candidate_name": CAND, "former_champion": BASE},
        protocol,
        forecasts,
        cluster_by_gw=True,
    )
    assessment = evaluate_tiered_projection_guards(season, guards)
    rows = [
        {
            "season": season,
            "metric_name": g.metric_name,
            "tier": "hard_core" if g.metric_name in HARD_CORE_GUARD_NAMES else "micro_event_tail",
            "status": g.status,
            "passed": bool(g.passed),
            "estimate": round(float(g.estimate), 6),
            "ci_lower": round(float(g.ci_lower), 6),
            "ci_upper": round(float(g.ci_upper), 6),
            "margin": round(float(margins[g.metric_name]), 6),
        }
        for g in guards
    ]
    return assessment, margins, pd.DataFrame(rows)


def _save_deadlines(report: Any, path: Path) -> None:
    rows = [
        {
            "gw": c.gameweek,
            "pre_state_hash": c.pre_state_hash,
            "base_status": c.champion_certificate.termination_status,
            "cand_status": c.candidate_certificate.termination_status,
            "base_gap": c.champion_certificate.relative_gap,
            "cand_gap": c.candidate_certificate.relative_gap,
            "same_transfers": c.transfers_identical,
            "xi_overlap": c.xi_overlap_count,
            "same_captain": c.captain_identical,
            "base_net": c.champion_1gw.realized,
            "cand_net": c.candidate_1gw.realized,
            "delta_realized": c.delta_1gw.realized,
            "delta_process": c.delta_1gw.process,
            "delta_blend50": c.delta_1gw.blend50,
        }
        for c in report.comparisons
    ]
    pd.DataFrame(rows).to_csv(path, index=False)


def _phase_s1() -> None:
    season = "2025-26"
    assert_historical_eval_season(season, purpose="dev")
    manifest, seed = forecast.stage_s1_inputs(CACHE / season)
    _ensure_meta(season, manifest)
    print("S-1: generating full component projections (proj_shield, proj_l1_healthy_frac)...", flush=True)
    with ProcessPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(_prepare_proj_gw, season, o, str(seed), also_wide_long=False) for o in manifest["origins"]]
        for f in futs:
            f.result()

    print("S-1: computing 15/15 ADR 0074 tiered projection guards...", flush=True)
    tiered, margins, guard_df = _compute_tiered_guards(season)
    (THIS_DIR / "s1_guard_margins.json").write_text(json.dumps(margins, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    guard_df.to_csv(THIS_DIR / "s1_projection_guards.csv", index=False)
    print(f"S-1 guards passed={tiered.passed} blocking={list(tiered.blocking_reasons)}", flush=True)

    print("S-1: running certified 1-GW Common-State Paired MILP (600s, gap=0.0, threads=1, workers=4)...", flush=True)
    payload, report = gate.evaluate_stage2_paired(
        season, CAND, baseline_arm=BASE, cache_root=CACHE, model_version_prefix=MODEL_PREFIX, workers=4
    )
    assert len(report.comparisons) == 38
    assert all(c.champion_certificate.termination_status == "OPTIMAL" and c.candidate_certificate.termination_status == "OPTIMAL" for c in report.comparisons)
    assert all(c.champion_certificate.relative_gap <= 1e-8 and c.candidate_certificate.relative_gap <= 1e-8 for c in report.comparisons)

    dev_gate = evaluate_s1_dev_gate(report, tiered)
    _save_deadlines(report, THIS_DIR / "s1_paired_deadlines.csv")
    summary = {
        "season": season,
        "candidate": CAND,
        "baseline": BASE,
        **payload,
        "hac_blend50": asdict(report.hac_blend50),
        "hac_realized": asdict(report.hac_realized),
        "tiered_guards_passed": tiered.passed,
        "tiered_guards_blocking": list(tiered.blocking_reasons),
        "points_mse_ci_upper": tiered.points_mse_ci_upper,
        "s1_dev_gate": asdict(dev_gate),
    }
    (THIS_DIR / "s1_paired_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print("S-1 PAIRED SUMMARY:", json.dumps(summary, indent=2), flush=True)


def _phase_s1_k3() -> None:
    s1_sum = json.loads((THIS_DIR / "s1_paired_summary.json").read_text(encoding="utf-8"))
    status = s1_sum["s1_dev_gate"]["status"]
    if status not in ("finalist_eligible", "bundle_pool_eligible"):
        raise RuntimeError(f"Refusing S-1 K=3: S-1 dev gate status={status}")
    payload, guardrail = gate.evaluate_stage2_k3_guardrail(
        "2025-26", CAND, baseline_arm=BASE, cache_root=CACHE, model_version_prefix=MODEL_PREFIX
    )
    out = {
        "season": "2025-26",
        "candidate": CAND,
        "baseline": BASE,
        **payload,
        "details": asdict(guardrail),
    }
    (THIS_DIR / "s1_k3_guardrail.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print("S-1 K=3 SUMMARY:", json.dumps(out, indent=2), flush=True)


def _phase_s2() -> None:
    s1_sum = json.loads((THIS_DIR / "s1_paired_summary.json").read_text(encoding="utf-8"))
    s1_k3 = json.loads((THIS_DIR / "s1_k3_guardrail.json").read_text(encoding="utf-8"))
    if s1_sum["s1_dev_gate"]["status"] not in ("finalist_eligible", "bundle_pool_eligible"):
        raise RuntimeError("Refusing S-2 look: S-1 dev gate failed")
    if not s1_k3["k3_guardrail_passed"]:
        raise RuntimeError("Refusing S-2 look: S-1 K=3 guardrail failed")

    season = "2024-25"
    assert_historical_eval_season(season, purpose="historical_filter")
    work = CACHE / season
    manifest, seed = stage_s2_inputs(work)
    _ensure_meta(season, manifest)
    print("S-2: generating GW1-38 forecasts (wide/long/proj) for shield & l1_healthy_frac...", flush=True)
    with ProcessPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(_prepare_proj_gw, season, o, str(seed), also_wide_long=True) for o in manifest["origins"]]
        for f in futs:
            f.result()

    margins = json.loads((THIS_DIR / "s1_guard_margins.json").read_text(encoding="utf-8"))
    print("S-2: computing 14/14 ADR 0074 tiered projection guards...", flush=True)
    tiered, _, guard_df = _compute_tiered_guards(season, margins_override=margins)
    guard_df.to_csv(THIS_DIR / "s2_projection_guards.csv", index=False)
    print(f"S-2 guards passed={tiered.passed} blocking={list(tiered.blocking_reasons)}", flush=True)

    print("S-2: running certified 1-GW Common-State Paired MILP (600s, gap=0.0, threads=1, workers=4)...", flush=True)
    payload, report = gate.evaluate_stage2_paired(
        season, CAND, baseline_arm=BASE, cache_root=CACHE, model_version_prefix=MODEL_PREFIX, workers=4
    )
    assert len(report.comparisons) == 38
    assert all(c.champion_certificate.termination_status == "OPTIMAL" and c.candidate_certificate.termination_status == "OPTIMAL" for c in report.comparisons)
    assert all(c.champion_certificate.relative_gap <= 1e-8 and c.candidate_certificate.relative_gap <= 1e-8 for c in report.comparisons)

    s2_gate = evaluate_s2_filter_gate(report, tiered)
    _save_deadlines(report, THIS_DIR / "s2_paired_deadlines.csv")
    summary = {
        "season": season,
        "candidate": CAND,
        "baseline": BASE,
        **payload,
        "hac_blend50": asdict(report.hac_blend50),
        "hac_realized": asdict(report.hac_realized),
        "tiered_guards_passed": tiered.passed,
        "tiered_guards_blocking": list(tiered.blocking_reasons),
        "points_mse_ci_upper": tiered.points_mse_ci_upper,
        "s2_filter_gate": asdict(s2_gate),
    }
    (THIS_DIR / "s2_paired_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print("S-2 PAIRED SUMMARY:", json.dumps(summary, indent=2), flush=True)


def _phase_s2_k3() -> None:
    s2_sum = json.loads((THIS_DIR / "s2_paired_summary.json").read_text(encoding="utf-8"))
    if not s2_sum["s2_filter_gate"]["passed"]:
        raise RuntimeError("Refusing S-2 K=3: S-2 filter gate failed")
    payload, guardrail = gate.evaluate_stage2_k3_guardrail(
        "2024-25", CAND, baseline_arm=BASE, cache_root=CACHE, model_version_prefix=MODEL_PREFIX
    )
    out = {
        "season": "2024-25",
        "candidate": CAND,
        "baseline": BASE,
        **payload,
        "details": asdict(guardrail),
    }
    (THIS_DIR / "s2_k3_guardrail.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print("S-2 K=3 SUMMARY:", json.dumps(out, indent=2), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("s1", "s1_k3", "s2", "s2_k3"), required=True)
    args = parser.parse_args()
    print(f"serial-safe max_concurrent_runs=1, workers=4 | phase={args.phase}", flush=True)
    {"s1": _phase_s1, "s1_k3": _phase_s1_k3, "s2": _phase_s2, "s2_k3": _phase_s2_k3}[args.phase]()


if __name__ == "__main__":
    main()

"""Track 2.4 (#485): Full-row (unfiltered-intercept) Layer 1 l1_unavail_lags S-1 evaluation.

Strictly isolated under ``docs/research/availability-masked-minutes-s1/`` (zero edits to
``models/``, ``features/``, or ``backtesting/native_transfer_solver.py``). Zero S-2 looks;
zero 2026-27 reads.

Arms:
  - shield                   : Reference Champion (glm_def_l10_sup_k8 + SP_Soft_Shield_M1)
  - l1_unavail_lags_fullrow  : Primary — FULL_AVAIL_COVS, filter_unavail_train=False
  - l1_unavail_lags_fullrow_u0: Diagnostic — FULL_AVAIL_COVS + is_unavail, filter_unavail_train=False

Paired S-1 1-GW Common-State MILP (38/38 OPTIMAL, gap=0.0, threads=1, 600s cap):
  1. adr0074_frozen_dnp0 : Frozen ADR 0074 promotion solver (native_strategic_solve, dnp=0.0)
  2. live_f3_dnp0        : Live ADR 0081 F3 solver (starter_xmins_penalty=4.0, dnp=0.0)
  3. live_f3_start_risk  : Live F3 + start-risk solver (starter_dnp_penalty=--eval-weight)
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
BASELINE_DIR = ROOT / "docs/research/internal-minutes-baseline"
IDEATION_DIR = ROOT / "docs/research/candidate-ideation"
START_RISK_DIR = ROOT / "docs/research/strategic-start-risk-calibration"
THIS_DIR = Path(__file__).resolve().parent
for _p in (ROOT, BASELINE_DIR, IDEATION_DIR, THIS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import compare_historical_replays as cmp_hr  # noqa: E402
import l1_avail_runner as l1r  # noqa: E402
import stage1_runner as s1  # noqa: E402
import track_a_v2_runner as gate  # noqa: E402
import track_b_v2_runner as forecast  # noqa: E402

_sr_spec = importlib.util.spec_from_file_location("start_risk_runner", START_RISK_DIR / "runner.py")
assert _sr_spec is not None and _sr_spec.loader is not None
sr_runner = importlib.util.module_from_spec(_sr_spec)
sys.modules["start_risk_runner"] = sr_runner
_sr_spec.loader.exec_module(sr_runner)
from backtesting.historical_qualification import (  # noqa: E402
    HARD_CORE_GUARD_NAMES,
    evaluate_s1_dev_gate,
    evaluate_tiered_projection_guards,
    guard_applicability_for_season,
)
from backtesting.ownership_anchor import UniverseSchema, solve_ownership_anchor  # noqa: E402
from backtesting.paired_decision_eval import (  # noqa: E402
    assert_historical_eval_season,
    build_process_and_blend50_maps,
    evaluate_paired_common_state,
    validate_certified_record,
)
from backtesting.promotion_evidence import (  # noqa: E402
    GUARD_SEMANTICS,
    _guards_from_rows,
    derive_s1_guard_margins,
    group_projection_gameweeks,
)
from backtesting.rolling_replay import (  # noqa: E402
    DEFAULT_CERTIFIED_TIME_LIMIT_SECONDS,
    DEFAULT_HORIZON,
    QualityPolicy,
    ReplayDeadlineRecord,
    execute_replay_deadline,
    refresh_replay_market,
)
from backtesting.season_rules import get_rules  # noqa: E402
from commands.evaluate_minutes import build_minutes_evaluation_frame, compute_minutes_metrics  # noqa: E402
from commands.run_stage_a_and_b import _outcomes_for_gw  # noqa: E402
from features import builder as fb  # noqa: E402
from features import internal_xmins as shield  # noqa: E402
from models.base import resolve_asof_target_gw  # noqa: E402
from models.bundle_310_all3 import _BUNDLE_START_DECAY, _COLD_POS_PRIOR  # noqa: E402
from models.def_xg_shrink_challenger import DefXgShrinkChallengerModel  # noqa: E402
from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model  # noqa: E402
from models.learned_start_challenger import (  # noqa: E402
    learned_start_probabilities,
    target_start_probabilities,
)
from models.participation_state_hybrid import _validate_oracle_state_columns  # noqa: E402

CACHE = ROOT / ".tmp/agent/l1-fullrow-minutes-s1"
SEASON = "2025-26"
WORK = CACHE / SEASON
BASE = "shield"
PRIMARY_CAND = "l1_unavail_lags_fullrow"
DIAG_CAND = "l1_unavail_lags_fullrow_u0"
ARMS = (BASE, PRIMARY_CAND, DIAG_CAND)
MODEL_PREFIX = "l1-fullrow-glm"
FULL_AVAIL_U0_COVS = (*l1r.FULL_AVAIL_COVS, "is_unavail")


class _FullRowUnavailGlmModel(GlmDefL10SupK8Model):
    """Unfiltered-intercept Layer 1 prototype keeping all training rows."""

    def __init__(
        self,
        *,
        mode: str,
        players: pd.DataFrame,
        availability: pd.DataFrame,
    ) -> None:
        super().__init__()
        self._mode = mode
        self._players_snap = players
        self._availability = availability
        self.last_coeffs: dict[str, float] = {}

    def _compute_custom_p_target(self, features_df: pd.DataFrame, issue: int) -> dict[tuple[int, int], float]:
        if self._mode == "baseline":
            return target_start_probabilities(
                features_df,
                learned_start_probabilities(self._raw_history, features_df),
                target_gw=issue,
                decay=_BUNDLE_START_DECAY,
            )
        unavail_hist = s1._unavailable_keys(self._availability, issue, chance_thresh=25.0)
        unavail_now = l1r._unavail_now_pids(self._players_snap)
        cov_cols = l1r.FULL_AVAIL_COVS if self._mode == PRIMARY_CAND else FULL_AVAIL_U0_COVS
        p_learn, coeffs = l1r._fit_and_predict_avail_start(
            self._raw_history,
            features_df,
            unavail_hist,
            unavail_now,
            cov_cols=cov_cols,
            filter_unavail_train=False,
        )
        self.last_coeffs = coeffs
        return target_start_probabilities(features_df, p_learn, target_gw=issue, decay=_BUNDLE_START_DECAY)

    def predict(self, features_df: pd.DataFrame, horizon: int) -> pd.DataFrame:
        if features_df.empty:
            return super().predict(features_df, horizon)
        use_custom = not _validate_oracle_state_columns(features_df)
        issue = resolve_asof_target_gw(features_df, self._raw_history)
        self._def_glm_rates = self._fit_def_glm_rates(features_df, issue) if use_custom else {}
        if use_custom:
            self._custom_p_target = self._compute_custom_p_target(features_df, issue)
        try:
            self._fit_fixture_xg(features_df, issue)
            self._fit_nonstart_stats(features_df, issue)
            roster = features_df[["player_id", "position_id"]].drop_duplicates("player_id")
            self._pos_by_pid = {
                int(pid): int(pos) if pd.notna(pos) else 3
                for pid, pos in zip(roster["player_id"], roster["position_id"], strict=True)
            }
            scaled_features = self._scale_oop_def_xg(features_df, issue)
            return super(DefXgShrinkChallengerModel, self).predict(scaled_features, horizon)
        finally:
            self._custom_p_target = {}
            self._apply_cameo_eb = False
            self._nonstart_stats = {}
            self._pos_nonstart_prior = dict(_COLD_POS_PRIOR)
            self._pos_by_pid = {}
            self._def_glm_rates = {}
            self._club_match_counts = {}


def _save_arm_outputs(
    arm: str,
    gw: int,
    horizon: int,
    players: pd.DataFrame,
    market: pd.DataFrame,
    pred: pd.DataFrame,
) -> None:
    targets = range(gw, gw + horizon)
    wide = gate._wide_from_long(market, pred, targets)
    wide = sr_runner._attach_p_dnp_to_wide(wide, pred, targets)
    long = gate._normalize_pred_for_minutes_eval(pred, players)
    name = f"gw{gw:02d}.parquet"
    for kind, frame in (("wide", wide), ("long", long), ("proj", pred)):
        path = WORK / f"{kind}_{arm}" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(path, index=False)


def _prepare_gw(origin: dict[str, Any], seed_str: str) -> dict[str, Any]:
    gw, deadline = int(origin["gw"]), str(origin["deadline_utc"])
    seed = Path(seed_str)
    name = f"gw{gw:02d}"
    if all((WORK / f"{kind}_{arm}/{name}.parquet").is_file() for arm in ARMS for kind in ("wide", "long", "proj")):
        return {"gw": gw, "proto_parity_diff": 0.0, "coeffs": {}}

    forecast._prepare_gw_layer1(SEASON, gw, deadline, seed_str, CACHE, model_class=GlmDefL10SupK8Model)
    source = WORK / "verified_inputs" / name
    cached = WORK / "layer1_cache" / name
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
    availability = forecast.load_empirical_mirror_availability_history(SEASON, gw)
    horizon = min(gate.DEFAULT_HORIZON, 39 - gw)

    assert history.empty or int(history["gameweek_id"].max()) < gw, f"GW{gw}: history leak"
    assert availability.empty or int(availability["gameweek_id"].max()) < gw, f"GW{gw}: avail leak"

    proto_parity_diff = 0.0
    if gw == 10:
        m_ref = GlmDefL10SupK8Model()
        m_ref.fit(history)
        p_ref = m_ref.predict(features_base, horizon)
        m_proto = _FullRowUnavailGlmModel(mode="baseline", players=players, availability=availability)
        m_proto.fit(history)
        p_proto = m_proto.predict(features_base, horizon)
        proto_parity_diff = float((p_proto["projected_minutes"] - p_ref["projected_minutes"]).abs().max())
        assert proto_parity_diff < 1e-9, f"GW10 proto baseline parity failed: {proto_parity_diff}"

    shield_map = shield.build_frozen_internal_minutes_baseline(
        players, fixtures, history, gw, horizon,
        native_mins_map=native_base, seed_perfs=seed_perfs, seed_players=seed_players,
        reference_date=reference, availability_history=availability,
    )
    m_base = GlmDefL10SupK8Model()
    m_base.fit(history)
    _save_arm_outputs(
        BASE, gw, horizon, players, market,
        m_base.predict(fb.attach_external_xmins(features_base, shield_map), horizon),
    )

    coeffs_out: dict[str, dict[str, float]] = {}
    for arm in ARMS[1:]:
        m_nat = _FullRowUnavailGlmModel(mode=arm, players=players, availability=availability)
        m_nat.fit(history)
        mod_native = s1._native_mins_map(m_nat.predict(features_base, horizon))
        if gw in (20, 38):
            coeffs_out[arm] = m_nat.last_coeffs
        arm_shield = shield.build_frozen_internal_minutes_baseline(
            players, fixtures, history, gw, horizon,
            native_mins_map=mod_native, seed_perfs=seed_perfs, seed_players=seed_players,
            reference_date=reference, availability_history=availability,
        )
        m_fin = _FullRowUnavailGlmModel(mode=arm, players=players, availability=availability)
        m_fin.fit(history)
        pred_fin = m_fin.predict(fb.attach_external_xmins(features_base, arm_shield), horizon)
        _save_arm_outputs(arm, gw, horizon, players, market, pred_fin)

    cohort_pids = s1._returning_cohort_pids(players, history, seed_perfs, seed_players, availability, gw)
    (cached / "cohort_pids.json").write_text(json.dumps(sorted(cohort_pids)), encoding="utf-8")
    return {"gw": gw, "proto_parity_diff": proto_parity_diff, "coeffs": coeffs_out}


def _changed_counts(arm: str) -> tuple[int, int, int]:
    if arm == BASE:
        return 0, 0, 0
    changed = immediate = points = 0
    for gw in range(1, 39):
        base_w = pd.read_parquet(WORK / f"wide_{BASE}/gw{gw:02d}.parquet").set_index("player_id")
        cand_w = pd.read_parquet(WORK / f"wide_{arm}/gw{gw:02d}.parquet").set_index("player_id")
        delta = (cand_w.filter(like="_xMins") - base_w.filter(like="_xMins")).abs()
        changed += int((delta > 1e-9).sum().sum())
        immediate += int((delta[f"{gw}_xMins"] > 1e-9).sum())
        points += int(((cand_w[f"{gw}_Pts"] - base_w[f"{gw}_Pts"]).abs() > 1e-9).sum())
    return changed, immediate, points


def _evaluate_cohort(perfs: pd.DataFrame, arm: str) -> list[dict[str, Any]]:
    t0_frames: list[pd.DataFrame] = []
    t05_frames: list[pd.DataFrame] = []
    for gw in range(1, 39):
        cohort = set(json.loads((WORK / f"layer1_cache/gw{gw:02d}/cohort_pids.json").read_text(encoding="utf-8")))
        if not cohort:
            continue
        long_df = pd.read_parquet(WORK / f"long_{arm}/gw{gw:02d}.parquet")
        long_c = long_df[long_df["player_id"].astype(int).isin(cohort)]
        if long_c.empty:
            continue
        horizon = min(gate.DEFAULT_HORIZON, 39 - gw)
        for step in range(horizon):
            ef = build_minutes_evaluation_frame(long_c, perfs, gw + step)
            if not ef.empty:
                t05_frames.append(ef)
                if step == 0:
                    t0_frames.append(ef)
    rows: list[dict[str, Any]] = []
    for label, frames in (("t0", t0_frames), ("t05", t05_frames)):
        df = pd.concat(frames, ignore_index=True)
        m = compute_minutes_metrics(df)
        active = df[(df["projected_minutes"] > 0.0) | (df["actual_minutes"] > 0.0)]
        signed_bias = float((active["projected_minutes"] - active["actual_minutes"]).mean())
        rows.append({
            "arm": arm,
            "horizon_slice": label,
            "n_rows": int(len(df)),
            "n_active_rows": int(len(active)),
            "n_players": int(df["player_id"].nunique()),
            "active_mae": round(m.mae, 4),
            "signed_bias": round(signed_bias, 4),
            "missed_starter_pct": round(float(m.stratified.get("missed_starter_rate", 0.0)) * 100.0, 3),
            "false_start_pct": round(float(m.stratified.get("false_start_rate", 0.0)) * 100.0, 3),
            "brier": round(m.brier_score, 5),
        })
    return rows


def _compute_tiered_guards(cand: str) -> tuple[Any, dict[str, float], pd.DataFrame]:
    known_players, outcomes = cmp_hr._actuals(SEASON)
    zero = {sem[1]: 0.0 for sem in GUARD_SEMANTICS.values()}
    forecasts: dict[tuple[str, str], list[dict[str, Any]]] = {(SEASON, BASE): [], (SEASON, cand): []}
    for arm in (BASE, cand):
        for gw in range(1, 39):
            pred = pd.read_parquet(WORK / f"proj_{arm}" / f"gw{gw:02d}.parquet")
            pred = pred[pred["player_id"].isin(known_players)]
            for pid, target_gw in pred[["player_id", "gameweek_id"]].drop_duplicates().itertuples(index=False, name=None):
                outcomes.setdefault((SEASON, int(target_gw), int(pid)), zero)
            forecasts[(SEASON, arm)].extend(group_projection_gameweeks(pred, SEASON, gw, outcomes))

    applicability = guard_applicability_for_season(SEASON)
    applicable = {name: GUARD_SEMANTICS[name] for name, status in applicability.items() if status == "required"}
    margins = derive_s1_guard_margins(forecasts[(SEASON, BASE)])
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
            "applicability": {SEASON: dict.fromkeys(applicable, "required")},
            "leads": list(range(6)),
            "weights": [1.0] * 6,
        },
    }
    guards = _guards_from_rows(
        {"candidate_name": cand, "former_champion": BASE},
        protocol,
        forecasts,
        cluster_by_gw=True,
    )
    assessment = evaluate_tiered_projection_guards(SEASON, guards)
    rows = [
        {
            "season": SEASON,
            "candidate": cand,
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


def _make_start_risk_solve_fn(
    cfg: sr_runner.StartRiskConfig,
) -> Callable[[Any, int, pd.DataFrame, dict[str, Any]], tuple[Any, Any]]:
    def _solve(
        state: Any,
        horizon: int,
        forecast_df: pd.DataFrame,
        options: dict[str, Any],
    ) -> tuple[Any, Any]:
        dec, cert, _, _ = sr_runner.solve_start_risk_strategic(
            state,
            horizon,
            forecast_df,
            cfg,
            options["chip_calendar"],
            target_gap=float(options.get("target_gap", 0.0)),
            time_limit_seconds=float(options.get("time_limit_seconds", DEFAULT_CERTIFIED_TIME_LIMIT_SECONDS)),
            require_optimal=True,
        )
        return dec, cert

    return _solve


def _solve_one_paired_custom(args: tuple[int, Any, pd.DataFrame, Any, sr_runner.StartRiskConfig, tuple[tuple[int, str], ...]]) -> tuple[int, ReplayDeadlineRecord]:
    gw, pre_state, forecast_df, outcomes, cfg, calendar = args
    policy = QualityPolicy(mode="certified", target_gap=0.0, time_limit_seconds=DEFAULT_CERTIFIED_TIME_LIMIT_SECONDS)
    eff_state = refresh_replay_market(pre_state, forecast_df)
    rec = execute_replay_deadline(
        eff_state,
        forecast_df,
        outcomes,
        solve_fn=_make_start_risk_solve_fn(cfg),
        horizon=DEFAULT_HORIZON,
        last_gw=38,
        policy=policy,
        chip_calendar=calendar,  # type: ignore[arg-type]
    )
    validate_certified_record(rec)
    return gw, rec


def _run_custom_paired_solver(
    label: str,
    cfg: sr_runner.StartRiskConfig,
    cand: str,
    anchor: Any,
    calendar: tuple[tuple[int, str], ...],
    wide_base: dict[int, pd.DataFrame],
    wide_cand: dict[int, pd.DataFrame],
    outcomes_by_gw: dict[int, Any],
    process_by_gw: dict[int, dict[int, float]],
    blend50_by_gw: dict[int, dict[int, float]],
    *,
    workers: int = 4,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    rules = get_rules(SEASON)
    policy = QualityPolicy(mode="certified", target_gap=0.0, time_limit_seconds=DEFAULT_CERTIFIED_TIME_LIMIT_SECONDS)
    state = anchor.to_replay_state(SEASON, rules_id=rules.rules_id)
    champ_records: dict[int, ReplayDeadlineRecord] = {}
    pre_states: dict[int, Any] = {}
    solve_fn = _make_start_risk_solve_fn(cfg)
    for gw in range(1, 39):
        state = refresh_replay_market(state, wide_base[gw])
        pre_states[gw] = state
        rec = execute_replay_deadline(
            state, wide_base[gw], outcomes_by_gw[gw],
            solve_fn=solve_fn, horizon=DEFAULT_HORIZON, last_gw=38,
            policy=policy, chip_calendar=calendar,  # type: ignore[arg-type]
        )
        validate_certified_record(rec)
        champ_records[gw] = rec
        state = rec.transition_result.state
        if gw % 10 == 0 or gw == 38:
            print(f"[{label} champ bank] GW{gw:02d}/38 OPTIMAL", flush=True)

    cand_records: dict[int, ReplayDeadlineRecord] = {}
    tasks = [(gw, pre_states[gw], wide_cand[gw], outcomes_by_gw[gw], cfg, calendar) for gw in range(1, 39)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(_solve_one_paired_custom, t) for t in tasks]
        for fut in as_completed(futs):
            gw_done, rec_done = fut.result()
            cand_records[gw_done] = rec_done
    print(f"[{label} cand paired] 38/38 OPTIMAL", flush=True)

    report = evaluate_paired_common_state(
        SEASON, cand, BASE, cand_records, champ_records,
        wide_cand, wide_base, outcomes_by_gw, process_by_gw, blend50_by_gw, purpose="dev",
    )
    row = {
        "solver_regime": label,
        "candidate": cand,
        "baseline": BASE,
        "starter_dnp_penalty": cfg.starter_dnp_penalty,
        "starter_xmins_penalty": cfg.starter_xmins_penalty,
        "bench_cover_mode": cfg.bench_cover_mode,
        "include_gk_starter_risk": cfg.include_gk_starter_risk,
        "optimal_gws": sum(
            1
            for c in report.comparisons
            if c.champion_certificate.termination_status == "OPTIMAL"
            and c.candidate_certificate.termination_status == "OPTIMAL"
        ),
        "paired_delta_blend50": round(report.sum_delta_blend50, 4),
        "paired_delta_realized": round(report.sum_delta_realized, 4),
        "paired_delta_process": round(report.sum_delta_process, 4),
        "hgw_decayed_blend50": round(report.sum_delta_hgw_decayed_blend50, 4),
        "hgw_decayed_realized": round(report.sum_delta_hgw_decayed_realized, 4),
        "t_blend50": round(float(report.hac_blend50.t_statistic), 4),
        "p_sup_blend50": round(float(report.hac_blend50.p_value_superiority), 4),
        "p_harm_blend50": round(float(report.hac_blend50.p_value_harm), 4),
        "nz_gws_blend50": int(report.nonzero_delta_gws_blend50),
        "transfer_agreement": round(float(report.transfer_agreement_rate), 4),
        "mean_xi_overlap": round(float(report.mean_xi_overlap), 4),
        "captain_agreement": round(float(report.captain_agreement_rate), 4),
    }
    deadlines = [
        {
            "solver_regime": label,
            "candidate": cand,
            "gw": c.gameweek,
            "base_net": c.champion_1gw.realized,
            "cand_net": c.candidate_1gw.realized,
            "delta_realized": c.delta_1gw.realized,
            "delta_process": c.delta_1gw.process,
            "delta_blend50": c.delta_1gw.blend50,
            "same_transfers": c.transfers_identical,
            "xi_overlap": c.xi_overlap_count,
            "same_captain": c.captain_identical,
        }
        for c in report.comparisons
    ]
    return row, deadlines


def _ensure_meta(manifest: dict[str, Any]) -> tuple[Any, tuple[tuple[int, str], ...]]:
    meta_path = WORK / "meta.json"
    if not meta_path.is_file():
        market_gw1 = pd.read_parquet(WORK / "verified_inputs/gw01/market.parquet")
        anchor = solve_ownership_anchor(
            market_gw1, SEASON, gameweek=1, anchor_type="opening",
            schema=UniverseSchema(eligibility_col="purchase_eligible"),
        )
        calendar = [[int(r["gameweek"]), str(r["chip"])] for r in manifest["shared_chip_calendar"]]
        meta_path.write_text(
            json.dumps({"season": SEASON, "anchor": anchor.to_dict(), "chip_calendar": calendar}, indent=2) + "\n",
            encoding="utf-8",
        )
    from backtesting.ownership_anchor import OwnershipAnchor

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    anchor = OwnershipAnchor.from_dict(meta["anchor"])
    calendar = tuple((int(r[0]), str(r[1])) for r in meta["chip_calendar"])
    return anchor, calendar


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("stage1", "paired", "all"), default="all")
    parser.add_argument("--eval-weight", type=float, required=True, help="Start-risk starter_dnp_penalty to compare against 0.0")
    args = parser.parse_args()

    assert_historical_eval_season(SEASON, purpose="dev")
    print(f"serial-safe max_concurrent_runs=1, workers=4 | phase={args.phase} eval_weight={args.eval_weight}", flush=True)
    manifest, seed = forecast.stage_s1_inputs(WORK)
    anchor, calendar = _ensure_meta(manifest)

    if args.phase in ("stage1", "all"):
        saved_coeffs: dict[str, dict[str, dict[str, float]]] = {}
        with ProcessPoolExecutor(max_workers=4) as pool:
            futs = [pool.submit(_prepare_gw, origin, str(seed)) for origin in manifest["origins"]]
            for fut in futs:
                res = fut.result()
                if res["coeffs"]:
                    saved_coeffs[f"GW{res['gw']:02d}"] = res["coeffs"]
                print(f"Prepared GW{res['gw']:02d} (proto_parity={res['proto_parity_diff']:.2e})", flush=True)

        if saved_coeffs:
            (THIS_DIR / "l1_fullrow_coeffs.json").write_text(json.dumps(saved_coeffs, indent=2) + "\n", encoding="utf-8")

        perfs = pd.read_parquet(ROOT / f"data/archive/{SEASON}/processed/player_performances.parquet")
        stage1_rows: list[dict[str, Any]] = []
        cohort_rows: list[dict[str, Any]] = []
        for arm in ARMS:
            metrics = gate.evaluate_stage1(SEASON, arm, cache_root=CACHE)
            t05_chg, t0_chg, t0_xp_chg = _changed_counts(arm)
            row: dict[str, Any] = {
                "season": SEASON,
                "arm": arm,
                **metrics,
                "t0_changed_xmins": t0_chg,
                "t05_changed_xmins": t05_chg,
                "t0_changed_xp": t0_xp_chg,
            }
            if arm != BASE:
                guard = gate.compute_stage1_points_mse_guard(SEASON, arm, BASE, cache_root=CACHE)
                verdict = gate.evaluate_layer2_stage1(
                    gate._stage1_metrics_from_dict(metrics),
                    gate._stage1_metrics_from_dict(stage1_rows[0]),
                    t0_xp_rmse_guard=guard,
                )
                row.update(
                    points_mse_guard=guard.status,
                    points_mse_delta=round(float(guard.estimate), 6),
                    points_mse_ci_upper=round(float(guard.ci_upper), 6),
                    stage1_pass=bool(verdict.passed),
                    reasons="|".join(verdict.reasons),
                )
            stage1_rows.append(row)
            c_slice = _evaluate_cohort(perfs, arm)
            cohort_rows.extend(c_slice)
            print(
                f"[{arm}] t0_mae={row['t0_active_mae']} t05_mae={row['t05_active_mae']} "
                f"t0_fs={row['t0_false_start_pct']} t05_fs={row['t05_false_start_pct']} "
                f"t0_brier={row['t0_brier']} mse={row.get('points_mse_delta', 0.0)} "
                f"pass={row.get('stage1_pass', 'REF')} | "
                f"cohort_t0_mae={c_slice[0]['active_mae']} bias={c_slice[0]['signed_bias']} "
                f"brier={c_slice[0]['brier']}",
                flush=True,
            )

        pd.DataFrame(stage1_rows).to_csv(THIS_DIR / "l1_fullrow_stage1_summary.csv", index=False)
        pd.DataFrame(cohort_rows).to_csv(THIS_DIR / "l1_fullrow_returning_cohort.csv", index=False)

        base_row = stage1_rows[0]
        for k, v in s1.GATE4_REF.items():
            diff = abs(float(base_row[k]) - v)
            assert diff <= 1e-4, f"Gate 4 parity failed for {k}: {base_row[k]} vs {v}"
        print("GATE4_PARITY_PASS", flush=True)

        tiered, _, guard_df = _compute_tiered_guards(PRIMARY_CAND)
        guard_df.to_csv(THIS_DIR / "l1_fullrow_projection_guards.csv", index=False)
        print(f"S-1 15/15 guards ({PRIMARY_CAND}): passed={tiered.passed} blocking={list(tiered.blocking_reasons)}", flush=True)

    if args.phase in ("paired", "all"):
        # 1. Exact frozen ADR 0074 promotion solver (untouched native_strategic_solve, dnp=0.0)
        print("Running paired [1/3]: adr0074_frozen_dnp0...", flush=True)
        payload_f, report_f = gate.evaluate_stage2_paired(
            SEASON, PRIMARY_CAND, baseline_arm=BASE, cache_root=CACHE, model_version_prefix=MODEL_PREFIX, workers=4
        )
        tiered, _, _ = _compute_tiered_guards(PRIMARY_CAND)
        dev_gate_f = evaluate_s1_dev_gate(report_f, tiered)
        frozen_row = {
            "solver_regime": "adr0074_frozen_dnp0",
            "candidate": PRIMARY_CAND,
            "baseline": BASE,
            "starter_dnp_penalty": 0.0,
            "starter_xmins_penalty": 10.0,
            "bench_cover_mode": "legacy_15",
            "include_gk_starter_risk": False,
            "optimal_gws": sum(
                1
                for c in report_f.comparisons
                if c.champion_certificate.termination_status == "OPTIMAL"
                and c.candidate_certificate.termination_status == "OPTIMAL"
            ),
            "paired_delta_blend50": round(report_f.sum_delta_blend50, 4),
            "paired_delta_realized": round(report_f.sum_delta_realized, 4),
            "paired_delta_process": round(report_f.sum_delta_process, 4),
            "hgw_decayed_blend50": round(report_f.sum_delta_hgw_decayed_blend50, 4),
            "hgw_decayed_realized": round(report_f.sum_delta_hgw_decayed_realized, 4),
            "t_blend50": round(float(report_f.hac_blend50.t_statistic), 4),
            "p_sup_blend50": round(float(report_f.hac_blend50.p_value_superiority), 4),
            "p_harm_blend50": round(float(report_f.hac_blend50.p_value_harm), 4),
            "nz_gws_blend50": int(report_f.nonzero_delta_gws_blend50),
            "transfer_agreement": round(float(report_f.transfer_agreement_rate), 4),
            "mean_xi_overlap": round(float(report_f.mean_xi_overlap), 4),
            "captain_agreement": round(float(report_f.captain_agreement_rate), 4),
            "s1_dev_gate_status": dev_gate_f.status,
        }
        del payload_f
        deadlines_all: list[dict[str, Any]] = [
            {
                "solver_regime": "adr0074_frozen_dnp0",
                "candidate": PRIMARY_CAND,
                "gw": c.gameweek,
                "base_net": c.champion_1gw.realized,
                "cand_net": c.candidate_1gw.realized,
                "delta_realized": c.delta_1gw.realized,
                "delta_process": c.delta_1gw.process,
                "delta_blend50": c.delta_1gw.blend50,
                "same_transfers": c.transfers_identical,
                "xi_overlap": c.xi_overlap_count,
                "same_captain": c.captain_identical,
            }
            for c in report_f.comparisons
        ]

        # Prepare shared wide forecasts + process/blend50 maps for live F3 vs start-risk paired comparisons
        outcomes_by_gw = {gw: _outcomes_for_gw(SEASON, gw) for gw in range(1, 39)}
        perfs_df = pd.read_parquet(ROOT / f"data/archive/{SEASON}/processed/player_performances.parquet")
        players_df = pd.read_parquet(ROOT / f"data/archive/{SEASON}/processed/players.parquet")
        process_by_gw, blend50_by_gw = build_process_and_blend50_maps(
            perfs_df, players_df, outcomes_by_gw, rules_version=SEASON
        )
        wide_base = {gw: pd.read_parquet(WORK / f"wide_{BASE}/gw{gw:02d}.parquet") for gw in range(1, 39)}
        wide_cand = {gw: pd.read_parquet(WORK / f"wide_{PRIMARY_CAND}/gw{gw:02d}.parquet") for gw in range(1, 39)}

        # 2. Live F3 baseline (starter_dnp_penalty=0.0)
        print("Running paired [2/3]: live_f3_dnp0...", flush=True)
        cfg_f3 = sr_runner.cfg_for_weight(0.0)
        row_f3, dl_f3 = _run_custom_paired_solver(
            "live_f3_dnp0", cfg_f3, PRIMARY_CAND, anchor, calendar,
            wide_base, wide_cand, outcomes_by_gw, process_by_gw, blend50_by_gw, workers=4,
        )
        row_f3["s1_dev_gate_status"] = "n/a (live F3 comparison)"
        deadlines_all.extend(dl_f3)

        # 3. Live F3 + start-risk (starter_dnp_penalty=args.eval_weight)
        print(f"Running paired [3/3]: live_f3_start_risk (w={args.eval_weight})...", flush=True)
        cfg_sr = sr_runner.cfg_for_weight(float(args.eval_weight))
        row_sr, dl_sr = _run_custom_paired_solver(
            f"live_f3_dnp_{args.eval_weight:.1f}".replace(".", "p"), cfg_sr, PRIMARY_CAND, anchor, calendar,
            wide_base, wide_cand, outcomes_by_gw, process_by_gw, blend50_by_gw, workers=4,
        )
        row_sr["s1_dev_gate_status"] = "n/a (live F3+start-risk comparison)"
        deadlines_all.extend(dl_sr)

        comp_df = pd.DataFrame([frozen_row, row_f3, row_sr])
        comp_df.to_csv(THIS_DIR / "l1_fullrow_paired_comparison.csv", index=False)
        pd.DataFrame(deadlines_all).to_csv(THIS_DIR / "l1_fullrow_paired_deadlines.csv", index=False)
        print("\n=== L1 FULL-ROW PAIRED MILP COMPARISON ===")
        print(comp_df.to_string(index=False))
        print("FULLROW_COMPLETE=true", flush=True)


if __name__ == "__main__":
    main()

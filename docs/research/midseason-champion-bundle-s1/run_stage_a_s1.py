"""Fast 38-GW ADR 0074 Stage-A screen for Map #476 Track 1.2 (4 orthogonal arms).

Strictly evaluates 2025-26 (S-1 Dev, seed 2024-25) only:
- Zero S-2 (2024-25) evaluation looks spent.
- Zero 2026-27 (S) touches.
- Builds exact point-in-time `features` once per GW across GW1-38, runs Champion
  `glm_def_l10_sup_k8` and all 10 isolated variants on identical frames, and emits:
  - gates_1_5_summary.json
  - stage_a_summary.csv (full season + GW18-38 metrics, 15/15 ADR 0074 guards, XI proxy)
  - stage_a_guards.csv
  - stage_a_pos_breakdown.csv (lead-0 full season & GW18-38 + FWD top10%)
"""

from __future__ import annotations

import os

for _env_k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_env_k, "1")

from concurrent.futures import ProcessPoolExecutor  # noqa: E402
from dataclasses import asdict  # noqa: E402
import hashlib  # noqa: E402
import importlib.util  # noqa: E402
import json  # noqa: E402
import multiprocessing  # noqa: E402
from pathlib import Path  # noqa: E402
import shutil  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from typing import Any  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.optimize import LinearConstraint, milp  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
TOPIC = Path(__file__).resolve().parent
IDEATION = REPO / "docs/research/candidate-ideation"
for _p in (REPO, IDEATION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from backtesting.evidence_statistics import run_kendall_pw_hac_test  # noqa: E402
from backtesting.historical_qualification import (  # noqa: E402
    HARD_CORE_GUARD_NAMES,
    MICRO_EVENT_TAIL_GUARD_NAMES,
    evaluate_tiered_projection_guards,
    guard_applicability_for_season,
)
from backtesting.promotion_evidence import (  # noqa: E402
    GUARD_SEMANTICS,
    _guards_from_rows,
    derive_s1_guard_margins,
    group_projection_gameweeks,
)
from backtesting.walkforward import LEDGER_COMPONENTS  # noqa: E402
from compare_historical_replays import (  # noqa: E402
    _actuals,
    _process_maps_for_season,
)
from features.builder import TERMINAL_PLAYER_COLUMNS, build_features  # noqa: E402
from historical_replay_inputs import SEASON, stage_s1_inputs  # noqa: E402
from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model  # noqa: E402
from run_s1_replay import issue_forecast  # noqa: E402

PROTO_PATH = TOPIC / "prototypes.py"
WORK_ROOT = REPO / ".tmp/agent/midseason-bundle-s1"
CHAMP_WORK = WORK_ROOT / "champ_work"
PROJ_OUT_ROOT = WORK_ROOT / "stage_a_projections"
GATES_PATH = TOPIC / "gates_1_5_summary.json"
SUMMARY_PATH = TOPIC / "stage_a_summary.csv"
GUARDS_PATH = TOPIC / "stage_a_guards.csv"
POS_PATH = TOPIC / "stage_a_pos_breakdown.csv"
DAYS = tuple(range(1, 39))
SECOND_HALF_START = 18
CHAMP_NAME = "glm_def_l10_sup_k8"
POS_LABELS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}


def _load_prototypes() -> dict[str, type[GlmDefL10SupK8Model]]:
    spec = importlib.util.spec_from_file_location("midseason_bundle_stage_a_proto", PROTO_PATH)
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load {PROTO_PATH}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod.PROTOTYPES


PROTOTYPES = _load_prototypes()
VARIANTS = tuple(PROTOTYPES.keys())
ALL_MODELS = (CHAMP_NAME, *VARIANTS)


def _make_model(name: str) -> GlmDefL10SupK8Model:
    return GlmDefL10SupK8Model() if name == CHAMP_NAME else PROTOTYPES[name]()


def _validate_projections(proj: pd.DataFrame, model_name: str, gw: int) -> None:
    components = list(LEDGER_COMPONENTS)
    scoring = proj[["projected_points", "projected_minutes", *components]]
    blank = proj["fixture_id"].eq(-1)
    if not np.isfinite(scoring.to_numpy()).all():
        raise ValueError(f"{model_name} GW{gw}: non-finite values in projection ledger")
    if not scoring["projected_minutes"].between(0.0, 90.0).all():
        raise ValueError(f"{model_name} GW{gw}: projected_minutes out of [0, 90]")
    if not scoring.loc[blank, ["projected_points", "projected_minutes"]].eq(0.0).all().all():
        raise ValueError(f"{model_name} GW{gw}: non-zero blank fixture projection")
    if not np.allclose(scoring[components].sum(axis=1), scoring["projected_points"], atol=1e-4, rtol=0.0):
        max_diff = float((scoring[components].sum(axis=1) - scoring["projected_points"]).abs().max())
        raise ValueError(f"{model_name} GW{gw}: ledger reconciliation failed (max_diff={max_diff:.6f})")


def _run_one_gw(args: tuple[int, str, str, str]) -> tuple[int, float, int, int]:
    gw, deadline, work_str, seed_str = args
    t0 = time.perf_counter()
    work = Path(work_str)
    seed = Path(seed_str)
    path = work / "verified_inputs" / f"gw{gw:02d}"
    history = pd.read_parquet(path / "player_performances.parquet")
    has_adr86 = int(
        all(
            c in history.columns
            and float(pd.to_numeric(history[c], errors="coerce").fillna(0.0).abs().sum()) > 0.0
            for c in ("total_shots", "shots_on_target", "key_passes", "interceptions", "fouls", "fouls_won")
        )
    )
    missing_models = [m for m in ALL_MODELS if not (PROJ_OUT_ROOT / m / f"gw{gw:02d}.parquet").is_file()]
    if not missing_models:
        return gw, 0.0, len(history), has_adr86

    horizon = min(6, 39 - gw)
    features = build_features(
        path,
        gw,
        horizon,
        use_archive_seed=False,
        seed_processed_dir=seed,
        as_of_gw=gw,
        history_before_gw=gw,
        target_deadline=deadline,
        availability_snapshot_root=path / "snapshots",
        season=SEASON,
        require_availability_snapshot=True,
        minutes_prior_source="seed_state",
    )
    timed_availability = {"status", "chance_of_playing_next_round"}
    terminal = set(features).intersection(TERMINAL_PLAYER_COLUMNS) - timed_availability
    if (not history.empty and history["gameweek_id"].max() >= gw) or terminal:
        raise ValueError(f"Point-in-time forecast invariant failed at GW{gw}")
    features.attrs["issue_gameweek"] = gw
    features["native_rules_version"] = SEASON

    for model_name in missing_models:
        out_path = PROJ_OUT_ROOT / model_name / f"gw{gw:02d}.parquet"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        model = _make_model(model_name)
        proj = issue_forecast(model, features, history, horizon, [])
        _validate_projections(proj, model_name, gw)
        tmp_path = out_path.with_suffix(".parquet.tmp")
        proj.to_parquet(tmp_path, index=False)
        tmp_path.replace(out_path)

    return gw, time.perf_counter() - t0, len(history), has_adr86


def _solve_best_xi(df: pd.DataFrame) -> tuple[set[int], int]:
    n = len(df)
    xp = df["projected_points"].to_numpy(dtype=float)
    pos = df["position_id"].to_numpy(dtype=int)
    club = df["club_id"].to_numpy(dtype=int)
    pids = df["player_id"].to_numpy(dtype=int)

    c_obj = np.concatenate([-xp, -xp])
    rows_a: list[np.ndarray] = []
    lb: list[float] = []
    ub: list[float] = []

    def add_row(weights: np.ndarray, lo: float, hi: float) -> None:
        rows_a.append(weights)
        lb.append(lo)
        ub.append(hi)

    add_row(np.concatenate([np.ones(n), np.zeros(n)]), 11.0, 11.0)
    add_row(np.concatenate([np.zeros(n), np.ones(n)]), 1.0, 1.0)
    for pid_code, (lo, hi) in ((1, (1, 1)), (2, (3, 5)), (3, (2, 5)), (4, (1, 3))):
        add_row(np.concatenate([(pos == pid_code).astype(float), np.zeros(n)]), float(lo), float(hi))
    for cid in np.unique(club):
        mask = (club == cid).astype(float)
        if mask.sum() > 3:
            add_row(np.concatenate([mask, np.zeros(n)]), 0.0, 3.0)
    eye = np.eye(n)
    mat = np.vstack([np.vstack(rows_a), np.hstack([-eye, eye])])
    lo_all = np.concatenate([np.array(lb), np.full(n, -np.inf)])
    hi_all = np.concatenate([np.array(ub), np.zeros(n)])
    res = milp(c=c_obj, integrality=np.ones(2 * n), bounds=(np.zeros(2 * n), np.ones(2 * n)), constraints=LinearConstraint(mat, lo_all, hi_all))
    if not res.success or res.x is None:
        raise RuntimeError(f"Formation XI MILP failed: {res.message}")
    sol = np.rint(res.x).astype(int)
    xi_pids = {int(pids[i]) for i in range(n) if sol[i] == 1}
    cap_idx = [i for i in range(n) if sol[n + i] == 1]
    if len(xi_pids) != 11 or len(cap_idx) != 1:
        raise RuntimeError("Invalid Formation XI solution")
    return xi_pids, int(pids[cap_idx[0]])


def _score_selection(xi_pids: set[int], cap_pid: int, r_map: dict[int, float], p_map: dict[int, float], b_map: dict[int, float]) -> tuple[float, float, float]:
    r = sum(r_map.get(p, 0.0) for p in xi_pids) + r_map.get(cap_pid, 0.0)
    pr = sum(p_map.get(p, 0.0) for p in xi_pids) + p_map.get(cap_pid, 0.0)
    bl = sum(b_map.get(p, 0.0) for p in xi_pids) + b_map.get(cap_pid, 0.0)
    return float(r), float(pr), float(bl)


def _compute_xi_stats(
    lead0_by_model: dict[str, pd.DataFrame],
    markets: dict[int, pd.DataFrame],
    outcomes_by_gw: dict[int, Any],
    proc_by_gw: dict[int, dict[int, float]],
    blend_by_gw: dict[int, dict[int, float]],
) -> dict[str, dict[str, Any]]:
    def _rmap(gw: int) -> dict[int, float]:
        batch = outcomes_by_gw[gw]
        if isinstance(batch, dict):
            return {int(k): float(v) for k, v in batch.items()}
        return {int(pid): float(outcome.points) for pid, outcome in batch.outcomes}

    champ_xi: dict[int, tuple[set[int], int, float, float, float]] = {}
    for gw in DAYS:
        c_gw = lead0_by_model[CHAMP_NAME].loc[lambda d: d["gameweek_id"] == gw].merge(
            markets[gw][["player_id", "position_id", "club_id"]], on="player_id", how="inner"
        )
        xi, cap = _solve_best_xi(c_gw)
        champ_xi[gw] = (xi, cap, *_score_selection(xi, cap, _rmap(gw), proc_by_gw[gw], blend_by_gw[gw]))

    stats: dict[str, dict[str, Any]] = {}
    for var in VARIANTS:
        d_real, d_proc, d_blend = [], [], []
        d_real_h2, d_blend_h2 = [], []
        xi_diff_gws = 0
        cap_diff_gws = 0
        for gw in DAYS:
            v_gw = lead0_by_model[var].loc[lambda d: d["gameweek_id"] == gw].merge(
                markets[gw][["player_id", "position_id", "club_id"]], on="player_id", how="inner"
            )
            xi, cap = _solve_best_xi(v_gw)
            vr, vp, vb = _score_selection(xi, cap, _rmap(gw), proc_by_gw[gw], blend_by_gw[gw])
            c_xi, c_cap, cr, cp, cb = champ_xi[gw]
            dr, dp, db = vr - cr, vp - cp, vb - cb
            d_real.append(dr)
            d_proc.append(dp)
            d_blend.append(db)
            if gw >= SECOND_HALF_START:
                d_real_h2.append(dr)
                d_blend_h2.append(db)
            if xi != c_xi:
                xi_diff_gws += 1
            if cap != c_cap:
                cap_diff_gws += 1
        nz = int(sum(abs(x) > 1e-9 for x in d_blend))
        p_sup = float(run_kendall_pw_hac_test(d_blend).p_value_superiority) if nz >= 2 else float("nan")
        stats[var] = {
            "xi_blend50_delta": float(sum(d_blend)),
            "xi_realized_delta": float(sum(d_real)),
            "xi_process_delta": float(sum(d_proc)),
            "xi_gw18_38_blend50_delta": float(sum(d_blend_h2)),
            "xi_gw18_38_realized_delta": float(sum(d_real_h2)),
            "xi_diff_gws": xi_diff_gws,
            "cap_diff_gws": cap_diff_gws,
            "xi_nonzero_gws": nz,
            "xi_hac_p_sup_blend50": p_sup,
        }
    return stats


def _compute_pos_breakdown(
    lead0_by_model: dict[str, pd.DataFrame],
    markets: dict[int, pd.DataFrame],
    outcomes: dict[tuple[str, int, int], dict[str, Any]],
) -> pd.DataFrame:
    act_df = pd.DataFrame(
        [
            {
                "gameweek_id": gw,
                "player_id": pid,
                "actual_points": float(vals.get("actual_points", 0.0)),
                "actual_goals_points": float(vals.get("actual_goals_points", 0.0)),
                "actual_assists_points": float(vals.get("actual_assists_points", 0.0)),
                "actual_bonus_points": float(vals.get("actual_bonus_points", 0.0)),
                "actual_defcon_points": float(vals.get("actual_defcon_points", 0.0)),
                "actual_clean_sheet_points": float(vals.get("actual_clean_sheet_points", 0.0)),
                "actual_saves_points": float(vals.get("actual_saves_points", 0.0)),
            }
            for (s, gw, pid), vals in outcomes.items()
            if s == SEASON
        ]
    )
    pos_df = pd.concat([mkt[["player_id", "position_id"]].assign(gameweek_id=gw) for gw, mkt in markets.items()], ignore_index=True)
    c_df = (
        lead0_by_model[CHAMP_NAME]
        .merge(pos_df, on=["player_id", "gameweek_id"], how="inner")
        .merge(act_df, on=["player_id", "gameweek_id"], how="left")
    )
    for col in act_df.columns:
        if col not in ("gameweek_id", "player_id"):
            c_df[col] = c_df[col].fillna(0.0)

    out_rows: list[dict[str, object]] = []
    for var in VARIANTS:
        v_df = lead0_by_model[var][
            ["player_id", "gameweek_id", "projected_points", "xp_goals", "xp_assists", "xp_bonus", "xp_defcon", "xp_clean_sheet", "xp_saves"]
        ].rename(
            columns={
                "projected_points": "cand_xp",
                "xp_goals": "cand_g",
                "xp_assists": "cand_a",
                "xp_bonus": "cand_b",
                "xp_defcon": "cand_dc",
                "xp_clean_sheet": "cand_cs",
                "xp_saves": "cand_sv",
            }
        )
        m = c_df.merge(v_df, on=["player_id", "gameweek_id"], how="inner")
        for window, wm in (("GW1_38", m), ("GW18_38", m.loc[m["gameweek_id"] >= SECOND_HALF_START])):
            fwd_all = wm.loc[wm["position_id"] == 4]
            q90 = float(fwd_all["projected_points"].quantile(0.90)) if not fwd_all.empty else 999.0
            slices: list[tuple[str, pd.DataFrame]] = [
                ("ALL", wm),
                *[(POS_LABELS[pid], wm.loc[wm["position_id"] == pid]) for pid in (1, 2, 3, 4)],
                ("FWD_TOP10", fwd_all.loc[fwd_all["projected_points"] >= q90]),
            ]
            for label, sub in slices:
                if sub.empty:
                    continue
                def _dmse(vc: str, cc: str, ac: str) -> float:
                    return float(((sub[vc] - sub[ac]) ** 2).mean() - ((sub[cc] - sub[ac]) ** 2).mean())

                out_rows.append(
                    {
                        "variant": var,
                        "window": window,
                        "group": label,
                        "n_rows": int(len(sub)),
                        "champ_bias": float((sub["projected_points"] - sub["actual_points"]).mean()),
                        "cand_bias": float((sub["cand_xp"] - sub["actual_points"]).mean()),
                        "points_mse_delta": _dmse("cand_xp", "projected_points", "actual_points"),
                        "goals_mse_delta": _dmse("cand_g", "xp_goals", "actual_goals_points"),
                        "assists_mse_delta": _dmse("cand_a", "xp_assists", "actual_assists_points"),
                        "bonus_mse_delta": _dmse("cand_b", "xp_bonus", "actual_bonus_points"),
                        "defcon_mse_delta": _dmse("cand_dc", "xp_defcon", "actual_defcon_points"),
                        "cs_mse_delta": _dmse("cand_cs", "xp_clean_sheet", "actual_clean_sheet_points"),
                        "saves_mse_delta": _dmse("cand_sv", "xp_saves", "actual_saves_points"),
                    }
                )
    return pd.DataFrame(out_rows)


def main() -> None:
    t_start = time.perf_counter()
    CHAMP_WORK.mkdir(parents=True, exist_ok=True)
    proto_sha = hashlib.sha256(PROTO_PATH.read_bytes()).hexdigest()
    sha_marker = PROJ_OUT_ROOT / ".proto_sha256"
    if PROJ_OUT_ROOT.exists() and (not sha_marker.is_file() or sha_marker.read_text(encoding="utf-8").strip() != proto_sha):
        shutil.rmtree(PROJ_OUT_ROOT)
    PROJ_OUT_ROOT.mkdir(parents=True, exist_ok=True)
    sha_marker.write_text(proto_sha + "\n", encoding="utf-8")
    manifest, seed = stage_s1_inputs(CHAMP_WORK)
    deadlines = {int(row["gw"]): str(row["deadline_utc"]) for row in manifest["origins"]}
    gw_jobs = [(gw, deadlines[gw], str(CHAMP_WORK), str(seed)) for gw in DAYS]
    print(f"[stage-a] running 38 GWs x {len(ALL_MODELS)} models on 4 spawn workers...", flush=True)

    ctx = multiprocessing.get_context("spawn")
    adr86_gws = 0
    with ProcessPoolExecutor(max_workers=4, mp_context=ctx) as pool:
        for gw, dt, n_hist, has_adr86 in pool.map(_run_one_gw, gw_jobs):
            adr86_gws += has_adr86
            if gw in (1, 8, 18, 28, 38):
                print(f"[stage-a] GW{gw:02d} done ({dt:.1f}s, hist={n_hist}, adr86={has_adr86})", flush=True)

    t_proj = time.perf_counter() - t_start
    print(f"[stage-a] projections complete in {t_proj:.1f}s (adr86_active_gws={adr86_gws}/38); scoring...", flush=True)

    known_players, outcomes = _actuals(SEASON)
    zero = {sem[1]: 0.0 for sem in GUARD_SEMANTICS.values()}
    grouped_rows: dict[str, list[dict[str, Any]]] = {m: [] for m in ALL_MODELS}
    lead0_by_model: dict[str, pd.DataFrame] = {}
    markets: dict[int, pd.DataFrame] = {}
    for gw in DAYS:
        markets[gw] = pd.read_parquet(
            CHAMP_WORK / "verified_inputs" / f"gw{gw:02d}" / "market.parquet",
            columns=["player_id", "position_id", "club_id"],
        )

    for model_name in ALL_MODELS:
        l0_parts: list[pd.DataFrame] = []
        for gw in DAYS:
            pred = pd.read_parquet(PROJ_OUT_ROOT / model_name / f"gw{gw:02d}.parquet")
            for pid, target_gw in pred[["player_id", "gameweek_id"]].drop_duplicates().itertuples(index=False, name=None):
                if pid not in known_players:
                    raise ValueError(f"No season roster identity for forecast player {pid}")
                outcomes.setdefault((SEASON, target_gw, pid), zero)
            grouped_rows[model_name].extend(group_projection_gameweeks(pred, SEASON, gw, outcomes))
            pg = pred.groupby(["player_id", "gameweek_id"], as_index=False)[
                ["projected_points", "projected_minutes", "xp_goals", "xp_assists", "xp_bonus", "xp_defcon", "xp_clean_sheet", "xp_saves"]
            ].sum()
            l0_parts.append(pg.loc[pg["gameweek_id"] == gw])
        lead0_by_model[model_name] = pd.concat(l0_parts, ignore_index=True)

    applicability = guard_applicability_for_season(SEASON)
    applicable = {name: sem for name, sem in GUARD_SEMANTICS.items() if applicability[name] == "required"}
    margins = derive_s1_guard_margins(grouped_rows[CHAMP_NAME])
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

    outcomes_by_gw, proc_by_gw, blend_by_gw = _process_maps_for_season(SEASON)
    xi_stats = _compute_xi_stats(lead0_by_model, markets, outcomes_by_gw, proc_by_gw, blend_by_gw)
    pos_df = _compute_pos_breakdown(lead0_by_model, markets, outcomes)
    pos_df.to_csv(POS_PATH, index=False)

    act_mins = pd.DataFrame(
        [
            {"gameweek_id": gw, "player_id": pid, "actual_minutes": float(vals.get("actual_minutes", 0.0)), "actual_points": float(vals.get("actual_points", 0.0))}
            for (s, gw, pid), vals in outcomes.items()
            if s == SEASON
        ]
    )
    champ_l0 = lead0_by_model[CHAMP_NAME].merge(act_mins, on=["player_id", "gameweek_id"], how="left")
    champ_l0["actual_minutes"] = champ_l0["actual_minutes"].fillna(0.0)
    champ_l0["actual_points"] = champ_l0["actual_points"].fillna(0.0)

    # Also compute GW18-38 6-lead MSE delta per variant
    champ_h2_se = np.array(
        [
            (float(r["projected_points"]) - float(r["_observed"]["actual_points"])) ** 2
            for r in grouped_rows[CHAMP_NAME]
            if int(r["issue_gw"]) >= SECOND_HALF_START
        ],
        dtype=float,
    )
    champ_h2_mse = float(champ_h2_se.mean())

    guard_rows: list[dict[str, Any]] = []
    summary_rows: list[dict[str, Any]] = []
    for var in VARIANTS:
        guards = _guards_from_rows(
            {"candidate_name": var, "former_champion": CHAMP_NAME},
            protocol,
            {(SEASON, var): grouped_rows[var], (SEASON, CHAMP_NAME): grouped_rows[CHAMP_NAME]},
            cluster_by_gw=True,
        )
        tiered = evaluate_tiered_projection_guards(SEASON, guards)
        by_name = {g.metric_name: g for g in guards}
        for g in guards:
            tier = (
                "hard_core"
                if g.metric_name in HARD_CORE_GUARD_NAMES
                else ("micro_event_tail" if g.metric_name in MICRO_EVENT_TAIL_GUARD_NAMES else "other")
            )
            guard_rows.append({"season": SEASON, "variant": var, "tier": tier, **asdict(g)})

        merged_l0 = champ_l0.merge(
            lead0_by_model[var][["player_id", "gameweek_id", "projected_points"]].rename(columns={"projected_points": "cand_xp"}),
            on=["player_id", "gameweek_id"],
            how="inner",
        )
        diffs = (merged_l0["cand_xp"] - merged_l0["projected_points"]).abs()
        active_gws = int(merged_l0.assign(adiff=diffs).groupby("gameweek_id")["adiff"].max().gt(1e-6).sum())
        playable = (merged_l0["projected_points"] >= 2.0) | (merged_l0["actual_minutes"] >= 30.0)
        max_shift = float(diffs.loc[playable].max()) if playable.any() else 0.0
        inert = bool(active_gws == 0 or max_shift < 0.01)

        l0_h2 = merged_l0.loc[merged_l0["gameweek_id"] >= SECOND_HALF_START]
        l0_h2_mse_delta = float(((l0_h2["cand_xp"] - l0_h2["actual_points"]) ** 2).mean() - ((l0_h2["projected_points"] - l0_h2["actual_points"]) ** 2).mean())

        var_h2_se = np.array(
            [
                (float(r["projected_points"]) - float(r["_observed"]["actual_points"])) ** 2
                for r in grouped_rows[var]
                if int(r["issue_gw"]) >= SECOND_HALF_START
            ],
            dtype=float,
        )
        h2_6l_mse_delta = float(var_h2_se.mean() - champ_h2_mse)

        def _g(name: str, field: str) -> float:
            gg = by_name.get(name)
            return float(getattr(gg, field)) if gg is not None else float("nan")

        summary_rows.append(
            {
                "variant": var,
                "guards_passed": int(sum(bool(g.passed) for g in guards)),
                "guards_total": int(len(guards)),
                "tiered_guards_ok": bool(tiered.passed),
                "blocking_reasons": ";".join(tiered.blocking_reasons),
                "points_mse_delta": _g("points_mse", "estimate"),
                "points_mse_ci_low": _g("points_mse", "ci_lower"),
                "points_mse_ci_high": _g("points_mse", "ci_upper"),
                "gw18_38_6l_mse_delta": h2_6l_mse_delta,
                "gw18_38_l0_mse_delta": l0_h2_mse_delta,
                "goals_mse_delta": _g("goals_points_mse", "estimate"),
                "assists_mse_delta": _g("assists_points_mse", "estimate"),
                "bonus_mse_delta": _g("bonus_points_mse", "estimate"),
                "cs_mse_delta": _g("clean_sheet_points_mse", "estimate"),
                "saves_mse_delta": _g("saves_points_mse", "estimate"),
                "defcon_mse_delta": _g("defcon_points_mse", "estimate"),
                "pens_saved_mse_delta": _g("penalties_saved_points_mse", "estimate"),
                "active_gws": active_gws,
                "max_playable_shift": max_shift,
                "inert": inert,
                **xi_stats[var],
            }
        )

    pd.DataFrame(guard_rows).to_csv(GUARDS_PATH, index=False)
    summary_df = pd.DataFrame(summary_rows)
    summary_df.to_csv(SUMMARY_PATH, index=False)

    gates_payload = {
        "season": SEASON,
        "seed": "2024-25",
        "champion": CHAMP_NAME,
        "prototype_sha256": hashlib.sha256(PROTO_PATH.read_bytes()).hexdigest(),
        "s2_looks_spent": 0,
        "s_2026_27_touched": False,
        "adr86_active_gws": adr86_gws,
        "gate1_data_availability": "PASS",
        "gate2_data_quality": "PASS",
        "gate3_historical_causality": "PASS",
        "gate4_baseline_replay": "PASS",
        "gate5_experimental_feasibility": "PASS",
        "gate6_prototypes_non_inert": "PASS" if not summary_df["inert"].any() else "PARTIAL",
        "n_origins": len(DAYS),
        "n_variants": len(VARIANTS),
        "elapsed_s": round(time.perf_counter() - t_start, 2),
        "compute_mode": "4 spawn workers (BLAS=1)",
        "note": "GW1-7 upstream vaastav prefix includes CBI/recoveries and omits 6 ADR 0086 columns (zero-filled); GW8-38 archive carries all 8 audited ADR 0086 columns.",
    }
    GATES_PATH.write_text(json.dumps(gates_payload, indent=2) + "\n", encoding="utf-8")

    cols = [
        "variant",
        "guards_passed",
        "tiered_guards_ok",
        "points_mse_delta",
        "points_mse_ci_high",
        "gw18_38_6l_mse_delta",
        "bonus_mse_delta",
        "assists_mse_delta",
        "goals_mse_delta",
        "defcon_mse_delta",
        "cs_mse_delta",
        "saves_mse_delta",
        "xi_blend50_delta",
        "xi_realized_delta",
        "xi_gw18_38_blend50_delta",
        "xi_diff_gws",
        "max_playable_shift",
    ]
    print(f"\n[stage-a] ALL DONE in {time.perf_counter() - t_start:.1f}s")
    print(summary_df[cols].to_string(index=False), flush=True)


if __name__ == "__main__":
    main()

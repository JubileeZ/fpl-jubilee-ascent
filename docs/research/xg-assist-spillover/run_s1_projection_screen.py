"""Stage A: Fast 38-GW exact ADR 0074 projection-guard & decision-proxy screen on S-1 (2025-26).

Strictly evaluates 2025-26 (S-1 Dev, seed 2024-25) only: zero S-2 (2024-25) looks, zero 2026-27 touches.
Builds exact point-in-time `features` once per GW across GW1-38, fits and predicts Champion
`glm_def_l10_sup_k8` and all 3 isolated candidates on that exact shared frame using 4 forked workers,
then computes official ADR 0074 15 tiered projection guards, position-stratified accuracy/bias, and
weekly legal Formation XI + Captain decision-proxy deltas (realized, process, blend50).
"""

from __future__ import annotations

import os

for _env_k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_env_k, "1")

from concurrent.futures import ProcessPoolExecutor  # noqa: E402
from dataclasses import asdict  # noqa: E402
import importlib.util  # noqa: E402
import multiprocessing  # noqa: E402
from pathlib import Path  # noqa: E402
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

CANDIDATE_MODEL_PATH = TOPIC / "candidate_model.py"
WORK_ROOT = REPO / ".tmp/agent/xg-assist-spillover-s1"
CHAMP_WORK = WORK_ROOT / "champ_work"
PROJ_OUT_ROOT = WORK_ROOT / "stage_a_projections"
SUMMARY_PATH = TOPIC / "s1_stage_a_projection_summary.csv"
GUARDS_PATH = TOPIC / "s1_stage_a_guards.csv"
POS_PATH = TOPIC / "s1_stage_a_pos_breakdown.csv"
LEAD_PATH = TOPIC / "s1_stage_a_lead_breakdown.csv"
DAYS = tuple(range(1, 39))
CHAMP_NAME = "glm_def_l10_sup_k8"
VARIANTS = ("xg_ast_spill_full", "xg_ast_spill_half", "xg_ast_glm_l10")
ALL_MODELS = (CHAMP_NAME, *VARIANTS)
POS_LABELS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}


def _load_prototypes() -> dict[str, type[GlmDefL10SupK8Model]]:
    spec = importlib.util.spec_from_file_location("xg_assist_spillover_stage_a_proto", CANDIDATE_MODEL_PATH)
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load {CANDIDATE_MODEL_PATH}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod.PROTOTYPES


PROTOTYPES = _load_prototypes()


def _make_model(name: str) -> GlmDefL10SupK8Model:
    if name == CHAMP_NAME:
        return GlmDefL10SupK8Model()
    return PROTOTYPES[name]()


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


def _run_one_gw(args: tuple[int, str, str, str]) -> tuple[int, float]:
    gw, deadline, work_str, seed_str = args
    t0 = time.perf_counter()
    missing_models = [
        m for m in ALL_MODELS if not (PROJ_OUT_ROOT / m / f"gw{gw:02d}.parquet").is_file()
    ]
    if not missing_models:
        return gw, 0.0
    work = Path(work_str)
    seed = Path(seed_str)
    path = work / "verified_inputs" / f"gw{gw:02d}"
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
    history = pd.read_parquet(path / "player_performances.parquet")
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

    return gw, time.perf_counter() - t0


def _solve_best_xi(df: pd.DataFrame) -> tuple[set[int], int]:
    """Exact optimal FPL starting XI (1 GK, 3-5 DEF, 2-5 MID, 1-3 FWD, max 3/club) + 2x captain."""
    n = len(df)
    xp = df["projected_points"].to_numpy(dtype=float)
    pos = df["position_id"].to_numpy(dtype=int)
    club = df["club_id"].to_numpy(dtype=int)
    pids = df["player_id"].to_numpy(dtype=int)

    # Variables: [x_0..x_{n-1}, c_0..c_{n-1}] maximize sum(xp * x + xp * c).
    c_obj = np.concatenate([-xp, -xp])
    rows_a: list[np.ndarray] = []
    lb: list[float] = []
    ub: list[float] = []

    def add_row(weights: np.ndarray, lo: float, hi: float) -> None:
        rows_a.append(weights)
        lb.append(lo)
        ub.append(hi)

    # Total XI = 11, Captain = 1.
    add_row(np.concatenate([np.ones(n), np.zeros(n)]), 11.0, 11.0)
    add_row(np.concatenate([np.zeros(n), np.ones(n)]), 1.0, 1.0)
    # Position bounds: GK=1, DEF 3-5, MID 2-5, FWD 1-3.
    for pid_code, (lo, hi) in ((1, (1, 1)), (2, (3, 5)), (3, (2, 5)), (4, (1, 3))):
        add_row(np.concatenate([(pos == pid_code).astype(float), np.zeros(n)]), float(lo), float(hi))
    # Max 3 per club.
    for cid in np.unique(club):
        mask = (club == cid).astype(float)
        if mask.sum() > 3:
            add_row(np.concatenate([mask, np.zeros(n)]), 0.0, 3.0)
    # c_i <= x_i.
    eye = np.eye(n)
    mat_cx = np.hstack([-eye, eye])
    mat_top = np.vstack(rows_a)
    mat = np.vstack([mat_top, mat_cx])
    lo_all = np.concatenate([np.array(lb), np.full(n, -np.inf)])
    hi_all = np.concatenate([np.array(ub), np.zeros(n)])

    res = milp(
        c=c_obj,
        integrality=np.ones(2 * n),
        bounds=(np.zeros(2 * n), np.ones(2 * n)),
        constraints=LinearConstraint(mat, lo_all, hi_all),
    )
    if not res.success or res.x is None:
        raise RuntimeError(f"Formation XI MILP failed: {res.message}")
    sol = np.rint(res.x).astype(int)
    xi_pids = set(int(pids[i]) for i in range(n) if sol[i] == 1)
    cap_idx = [i for i in range(n) if sol[n + i] == 1]
    if len(xi_pids) != 11 or len(cap_idx) != 1:
        raise RuntimeError("Invalid Formation XI solution")
    return xi_pids, int(pids[cap_idx[0]])


def _score_selection(
    xi_pids: set[int],
    cap_pid: int,
    realized_map: dict[int, float],
    process_map: dict[int, float],
    blend_map: dict[int, float],
) -> tuple[float, float, float]:
    r = sum(realized_map.get(p, 0.0) for p in xi_pids) + realized_map.get(cap_pid, 0.0)
    pr = sum(process_map.get(p, 0.0) for p in xi_pids) + process_map.get(cap_pid, 0.0)
    bl = sum(blend_map.get(p, 0.0) for p in xi_pids) + blend_map.get(cap_pid, 0.0)
    return float(r), float(pr), float(bl)


def _compute_xi_and_topn(
    lead0_by_model: dict[str, pd.DataFrame],
    markets: dict[int, pd.DataFrame],
    outcomes_by_gw: dict[int, Any],
    proc_by_gw: dict[int, dict[int, float]],
    blend_by_gw: dict[int, dict[int, float]],
) -> dict[str, dict[str, Any]]:
    stats: dict[str, dict[str, Any]] = {}
    champ_xi_by_gw: dict[int, tuple[set[int], int, float, float, float]] = {}
    champ_top15_by_gw: dict[int, tuple[set[int], float, float]] = {}
    champ_top5_fwd_by_gw: dict[int, tuple[set[int], float, float]] = {}

    def _realized_map(gw: int) -> dict[int, float]:
        batch = outcomes_by_gw[gw]
        if isinstance(batch, dict):
            return {int(k): float(v) for k, v in batch.items()}
        return {int(pid): float(outcome.points) for pid, outcome in batch.outcomes}

    for gw in DAYS:
        market = markets[gw]
        r_map = _realized_map(gw)
        p_map = proc_by_gw[gw]
        b_map = blend_by_gw[gw]
        c_df = lead0_by_model[CHAMP_NAME]
        c_gw = c_df.loc[c_df["gameweek_id"] == gw].merge(
            market[["player_id", "position_id", "club_id"]], on="player_id", how="inner"
        )
        xi, cap = _solve_best_xi(c_gw)
        champ_xi_by_gw[gw] = (xi, cap, *_score_selection(xi, cap, r_map, p_map, b_map))
        c_out = c_gw.loc[c_gw["position_id"].isin((2, 3, 4))].sort_values("projected_points", ascending=False)
        t15 = set(int(p) for p in c_out.head(15)["player_id"])
        t5f = set(int(p) for p in c_out.loc[c_out["position_id"] == 4].head(5)["player_id"])
        champ_top15_by_gw[gw] = (t15, sum(r_map.get(p, 0.0) for p in t15), sum(b_map.get(p, 0.0) for p in t15))
        champ_top5_fwd_by_gw[gw] = (t5f, sum(r_map.get(p, 0.0) for p in t5f), sum(b_map.get(p, 0.0) for p in t5f))

    for var in VARIANTS:
        v_df = lead0_by_model[var]
        d_real: list[float] = []
        d_proc: list[float] = []
        d_blend: list[float] = []
        xi_diff_gws = 0
        cap_diff_gws = 0
        t15_real_delta = 0.0
        t15_blend_delta = 0.0
        t5f_real_delta = 0.0
        t5f_blend_delta = 0.0
        for gw in DAYS:
            market = markets[gw]
            r_map = _realized_map(gw)
            p_map = proc_by_gw[gw]
            b_map = blend_by_gw[gw]
            v_gw = v_df.loc[v_df["gameweek_id"] == gw].merge(
                market[["player_id", "position_id", "club_id"]], on="player_id", how="inner"
            )
            xi, cap = _solve_best_xi(v_gw)
            vr, vp, vb = _score_selection(xi, cap, r_map, p_map, b_map)
            c_xi, c_cap, cr, cp, cb = champ_xi_by_gw[gw]
            d_real.append(vr - cr)
            d_proc.append(vp - cp)
            d_blend.append(vb - cb)
            if xi != c_xi:
                xi_diff_gws += 1
            if cap != c_cap:
                cap_diff_gws += 1
            v_out = v_gw.loc[v_gw["position_id"].isin((2, 3, 4))].sort_values("projected_points", ascending=False)
            t15 = set(int(p) for p in v_out.head(15)["player_id"])
            t5f = set(int(p) for p in v_out.loc[v_out["position_id"] == 4].head(5)["player_id"])
            t15_real_delta += sum(r_map.get(p, 0.0) for p in t15) - champ_top15_by_gw[gw][1]
            t15_blend_delta += sum(b_map.get(p, 0.0) for p in t15) - champ_top15_by_gw[gw][2]
            t5f_real_delta += sum(r_map.get(p, 0.0) for p in t5f) - champ_top5_fwd_by_gw[gw][1]
            t5f_blend_delta += sum(b_map.get(p, 0.0) for p in t5f) - champ_top5_fwd_by_gw[gw][2]

        nonzero_blend = int(sum(abs(x) > 1e-9 for x in d_blend))
        if nonzero_blend >= 2:
            hac = run_kendall_pw_hac_test(d_blend)
            p_sup = float(hac.p_value_superiority)
        else:
            p_sup = float("nan")
        stats[var] = {
            "xi_realized_delta": float(sum(d_real)),
            "xi_process_delta": float(sum(d_proc)),
            "xi_blend50_delta": float(sum(d_blend)),
            "xi_diff_gws": xi_diff_gws,
            "cap_diff_gws": cap_diff_gws,
            "xi_nonzero_delta_gws": nonzero_blend,
            "xi_hac_p_sup_blend50": p_sup,
            "xi_hac_p_harm_blend50": (1.0 - p_sup) if np.isfinite(p_sup) else float("nan"),
            "top15_realized_delta": float(t15_real_delta),
            "top15_blend50_delta": float(t15_blend_delta),
            "top5_fwd_realized_delta": float(t5f_real_delta),
            "top5_fwd_blend50_delta": float(t5f_blend_delta),
        }
    return stats


def _compute_pos_breakdown(
    lead0_by_model: dict[str, pd.DataFrame],
    markets: dict[int, pd.DataFrame],
    outcomes: dict[tuple[str, int, int], dict[str, Any]],
) -> pd.DataFrame:
    actual_rows = [
        {
            "gameweek_id": gw,
            "player_id": pid,
            "actual_points": float(vals.get("actual_points", 0.0)),
            "actual_minutes": float(vals.get("actual_minutes", 0.0)),
            "actual_assists_points": float(vals.get("actual_assists_points", 0.0)),
            "actual_goals_points": float(vals.get("actual_goals_points", 0.0)),
            "actual_bonus_points": float(vals.get("actual_bonus_points", 0.0)),
        }
        for (s, gw, pid), vals in outcomes.items()
        if s == SEASON
    ]
    act_df = pd.DataFrame(actual_rows)
    pos_frames = [
        mkt[["player_id", "position_id"]].assign(gameweek_id=gw)
        for gw, mkt in markets.items()
    ]
    pos_df = pd.concat(pos_frames, ignore_index=True)

    c_df = (
        lead0_by_model[CHAMP_NAME]
        .merge(pos_df, on=["player_id", "gameweek_id"], how="inner")
        .merge(act_df, on=["player_id", "gameweek_id"], how="left")
    )
    for col in ("actual_points", "actual_minutes", "actual_assists_points", "actual_goals_points", "actual_bonus_points"):
        c_df[col] = c_df[col].fillna(0.0)

    out_rows: list[dict[str, object]] = []
    for var in VARIANTS:
        v_df = lead0_by_model[var][["player_id", "gameweek_id", "projected_points", "xp_assists", "xp_bonus"]].rename(
            columns={
                "projected_points": "cand_xp",
                "xp_assists": "cand_xp_assists",
                "xp_bonus": "cand_xp_bonus",
            }
        )
        m = c_df.merge(v_df, on=["player_id", "gameweek_id"], how="inner")
        groups: list[tuple[str, pd.DataFrame]] = [
            ("ALL", m),
            ("OUTFIELD", m.loc[m["position_id"].isin((2, 3, 4))]),
            *[(POS_LABELS[pid], m.loc[m["position_id"] == pid]) for pid in (1, 2, 3, 4)],
        ]
        for label, sub in groups:
            if sub.empty:
                continue
            pts_mse_c = float(((sub["projected_points"] - sub["actual_points"]) ** 2).mean())
            pts_mse_v = float(((sub["cand_xp"] - sub["actual_points"]) ** 2).mean())
            ast_mse_c = float(((sub["xp_assists"] - sub["actual_assists_points"]) ** 2).mean())
            ast_mse_v = float(((sub["cand_xp_assists"] - sub["actual_assists_points"]) ** 2).mean())
            bon_mse_c = float(((sub["xp_bonus"] - sub["actual_bonus_points"]) ** 2).mean())
            bon_mse_v = float(((sub["cand_xp_bonus"] - sub["actual_bonus_points"]) ** 2).mean())
            out_rows.append(
                {
                    "variant": var,
                    "group": label,
                    "n_rows": int(len(sub)),
                    "champ_points_bias": float((sub["projected_points"] - sub["actual_points"]).mean()),
                    "cand_points_bias": float((sub["cand_xp"] - sub["actual_points"]).mean()),
                    "champ_assists_bias": float((sub["xp_assists"] - sub["actual_assists_points"]).mean()),
                    "cand_assists_bias": float((sub["cand_xp_assists"] - sub["actual_assists_points"]).mean()),
                    "points_mse_delta": pts_mse_v - pts_mse_c,
                    "assists_points_mse_delta": ast_mse_v - ast_mse_c,
                    "bonus_points_mse_delta": bon_mse_v - bon_mse_c,
                }
            )
    return pd.DataFrame(out_rows)


def _compute_lead_breakdown(
    all_leads_by_model: dict[str, pd.DataFrame],
    outcomes: dict[tuple[str, int, int], dict[str, Any]],
) -> pd.DataFrame:
    act_df = pd.DataFrame(
        [
            {
                "gameweek_id": gw,
                "player_id": pid,
                "actual_points": float(vals.get("actual_points", 0.0)),
                "actual_assists_points": float(vals.get("actual_assists_points", 0.0)),
                "actual_bonus_points": float(vals.get("actual_bonus_points", 0.0)),
            }
            for (s, gw, pid), vals in outcomes.items()
            if s == SEASON
        ]
    )
    c_df = all_leads_by_model[CHAMP_NAME].merge(act_df, on=["player_id", "gameweek_id"], how="left")
    for col in ("actual_points", "actual_assists_points", "actual_bonus_points"):
        c_df[col] = c_df[col].fillna(0.0)

    out_rows: list[dict[str, object]] = []
    for var in VARIANTS:
        v_df = all_leads_by_model[var][
            ["player_id", "gameweek_id", "issue_gw", "projected_points", "xp_assists", "xp_bonus"]
        ].rename(
            columns={
                "projected_points": "cand_xp",
                "xp_assists": "cand_xp_assists",
                "xp_bonus": "cand_xp_bonus",
            }
        )
        m = c_df.merge(v_df, on=["player_id", "gameweek_id", "issue_gw"], how="inner")
        for lead, sub in sorted(m.groupby("lead"), key=lambda item: int(item[0])):
            pts_mse_c = float(((sub["projected_points"] - sub["actual_points"]) ** 2).mean())
            pts_mse_v = float(((sub["cand_xp"] - sub["actual_points"]) ** 2).mean())
            ast_mse_c = float(((sub["xp_assists"] - sub["actual_assists_points"]) ** 2).mean())
            ast_mse_v = float(((sub["cand_xp_assists"] - sub["actual_assists_points"]) ** 2).mean())
            bon_mse_c = float(((sub["xp_bonus"] - sub["actual_bonus_points"]) ** 2).mean())
            bon_mse_v = float(((sub["cand_xp_bonus"] - sub["actual_bonus_points"]) ** 2).mean())
            out_rows.append(
                {
                    "variant": var,
                    "lead": int(lead),
                    "n_rows": int(len(sub)),
                    "champ_points_bias": float((sub["projected_points"] - sub["actual_points"]).mean()),
                    "cand_points_bias": float((sub["cand_xp"] - sub["actual_points"]).mean()),
                    "points_mse_delta": pts_mse_v - pts_mse_c,
                    "assists_points_mse_delta": ast_mse_v - ast_mse_c,
                    "bonus_points_mse_delta": bon_mse_v - bon_mse_c,
                }
            )
    return pd.DataFrame(out_rows)


def main() -> None:
    t_start = time.perf_counter()
    CHAMP_WORK.mkdir(parents=True, exist_ok=True)
    manifest, seed = stage_s1_inputs(CHAMP_WORK)
    deadlines = {int(row["gw"]): str(row["deadline_utc"]) for row in manifest["origins"]}
    gw_jobs = [(gw, deadlines[gw], str(CHAMP_WORK), str(seed)) for gw in DAYS]
    print(f"[stage-a] running 38 GWs x {len(ALL_MODELS)} models on 4 forked workers...", flush=True)

    ctx = multiprocessing.get_context("fork")
    with ProcessPoolExecutor(max_workers=4, mp_context=ctx) as pool:
        for gw, dt in pool.map(_run_one_gw, gw_jobs):
            if gw in (1, 10, 20, 30, 38):
                print(f"[stage-a] GW{gw:02d} done ({dt:.1f}s)", flush=True)

    t_proj = time.perf_counter() - t_start
    print(f"[stage-a] projections complete in {t_proj:.1f}s; computing ADR 0074 guards & proxies...", flush=True)

    known_players, outcomes = _actuals(SEASON)
    zero = {sem[1]: 0.0 for sem in GUARD_SEMANTICS.values()}
    grouped_rows: dict[str, list[dict[str, Any]]] = {m: [] for m in ALL_MODELS}
    lead0_by_model: dict[str, pd.DataFrame] = {}
    all_leads_by_model: dict[str, pd.DataFrame] = {}
    markets: dict[int, pd.DataFrame] = {}

    for gw in DAYS:
        markets[gw] = pd.read_parquet(
            CHAMP_WORK / "verified_inputs" / f"gw{gw:02d}" / "market.parquet",
            columns=["player_id", "position_id", "club_id", "now_cost", "purchase_eligible"],
        )

    for model_name in ALL_MODELS:
        lead0_parts: list[pd.DataFrame] = []
        all_lead_parts: list[pd.DataFrame] = []
        for gw in DAYS:
            pred = pd.read_parquet(PROJ_OUT_ROOT / model_name / f"gw{gw:02d}.parquet")
            for pid, target_gw in (
                pred[["player_id", "gameweek_id"]].drop_duplicates().itertuples(index=False, name=None)
            ):
                if pid not in known_players:
                    raise ValueError(f"No season roster identity for forecast player {pid}")
                outcomes.setdefault((SEASON, target_gw, pid), zero)
            grouped_rows[model_name].extend(group_projection_gameweeks(pred, SEASON, gw, outcomes))
            grouped_pg = pred.groupby(["player_id", "gameweek_id"], as_index=False)[
                ["projected_points", "projected_minutes", "xp_assists", "xp_goals", "xp_bonus"]
            ].sum()
            grouped_pg["issue_gw"] = gw
            grouped_pg["lead"] = grouped_pg["gameweek_id"] - gw
            all_lead_parts.append(grouped_pg)
            lead0_parts.append(grouped_pg.loc[grouped_pg["gameweek_id"] == gw].drop(columns=["issue_gw", "lead"]))
        lead0_by_model[model_name] = pd.concat(lead0_parts, ignore_index=True)
        all_leads_by_model[model_name] = pd.concat(all_lead_parts, ignore_index=True)

    applicability = guard_applicability_for_season(SEASON)
    applicable = {
        name: sem for name, sem in GUARD_SEMANTICS.items() if applicability[name] == "required"
    }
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
    xi_stats = _compute_xi_and_topn(lead0_by_model, markets, outcomes_by_gw, proc_by_gw, blend_by_gw)
    pos_df = _compute_pos_breakdown(lead0_by_model, markets, outcomes)
    pos_df.to_csv(POS_PATH, index=False)
    lead_df = _compute_lead_breakdown(all_leads_by_model, outcomes)
    lead_df.to_csv(LEAD_PATH, index=False)

    act_mins = pd.DataFrame(
        [
            {"gameweek_id": gw, "player_id": pid, "actual_minutes": float(vals.get("actual_minutes", 0.0))}
            for (s, gw, pid), vals in outcomes.items()
            if s == SEASON
        ]
    )
    champ_l0 = lead0_by_model[CHAMP_NAME].merge(act_mins, on=["player_id", "gameweek_id"], how="left")
    champ_l0["actual_minutes"] = champ_l0["actual_minutes"].fillna(0.0)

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
            lead0_by_model[var][["player_id", "gameweek_id", "projected_points"]].rename(
                columns={"projected_points": "cand_xp"}
            ),
            on=["player_id", "gameweek_id"],
            how="inner",
        )
        diffs = (merged_l0["cand_xp"] - merged_l0["projected_points"]).abs()
        active_gws = int(
            merged_l0.assign(adiff=diffs).groupby("gameweek_id")["adiff"].max().gt(1e-6).sum()
        )
        playable = (merged_l0["projected_points"] >= 2.0) | (merged_l0["actual_minutes"] >= 30.0)
        max_shift = float(diffs.loc[playable].max()) if playable.any() else 0.0
        inert = bool(active_gws == 0 or max_shift < 0.01)

        def _g(name: str, field: str) -> float:
            gg = by_name.get(name)
            return float(getattr(gg, field)) if gg is not None else float("nan")

        summary_rows.append(
            {
                "variant": var,
                "champion": CHAMP_NAME,
                "guards_passed_count": int(sum(bool(g.passed) for g in guards)),
                "guards_total_count": int(len(guards)),
                "tiered_projection_guards_ok": bool(tiered.passed),
                "hard_core_guards_ok": bool(tiered.hard_core_passed),
                "micro_event_tail_ok": bool(tiered.micro_event_tail_passed),
                "blocking_reasons": ";".join(tiered.blocking_reasons),
                "points_mse_delta": _g("points_mse", "estimate"),
                "points_mse_ci_low": _g("points_mse", "ci_lower"),
                "points_mse_ci_high": _g("points_mse", "ci_upper"),
                "points_mae_delta": _g("points_mae", "estimate"),
                "assists_points_mse_delta": _g("assists_points_mse", "estimate"),
                "assists_points_mse_ci_high": _g("assists_points_mse", "ci_upper"),
                "bonus_points_mse_delta": _g("bonus_points_mse", "estimate"),
                "goals_points_mse_delta": _g("goals_points_mse", "estimate"),
                "minutes_mae_delta": _g("minutes_mae", "estimate"),
                "active_gws": active_gws,
                "max_playable_shift": max_shift,
                "inert": inert,
                **xi_stats[var],
            }
        )

    guards_df = pd.DataFrame(guard_rows)
    summary_df = pd.DataFrame(summary_rows)
    guards_df.to_csv(GUARDS_PATH, index=False)
    summary_df.to_csv(SUMMARY_PATH, index=False)

    total_s = time.perf_counter() - t_start
    print(f"[stage-a] ALL DONE in {total_s:.1f}s", flush=True)
    print(f"[stage-a] wrote {SUMMARY_PATH}, {GUARDS_PATH}, {POS_PATH}, {LEAD_PATH}", flush=True)
    show_cols = [
        "variant",
        "guards_passed_count",
        "tiered_projection_guards_ok",
        "points_mse_delta",
        "points_mae_delta",
        "assists_points_mse_delta",
        "bonus_points_mse_delta",
        "max_playable_shift",
        "xi_blend50_delta",
        "xi_realized_delta",
        "xi_diff_gws",
        "cap_diff_gws",
        "xi_hac_p_sup_blend50",
        "top15_realized_delta",
        "top5_fwd_realized_delta",
    ]
    print(summary_df[show_cols].to_string(index=False), flush=True)


if __name__ == "__main__":
    main()

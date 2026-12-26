"""S-1 (2025-26) Gates 1-5 feasibility audit and Stage 1 prototype screen.

Evaluates Mechanisms 1 (availability-masked state), 2 (post-return confirmation gate),
and 3 (relaxed pure-history Trailing Start Window) standalone and combined against the
serving Champion (``glm_def_l10_sup_k8`` + ``SP_Soft_Shield_M1``). Strictly outside
``models/`` and ``features/``. Zero S-2 looks; zero 2026-27 reads.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime
import json
from pathlib import Path
import sys
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
BASELINE_DIR = ROOT / "docs/research/internal-minutes-baseline"
IDEATION_DIR = ROOT / "docs/research/candidate-ideation"
for _p in (ROOT, BASELINE_DIR, IDEATION_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import track_a_v2_runner as gate  # noqa: E402
import track_b_v2_runner as forecast  # noqa: E402
from commands.evaluate_minutes import (  # noqa: E402
    build_minutes_evaluation_frame,
    compute_minutes_metrics,
)
from features import builder as fb  # noqa: E402
from features import internal_xmins as shield  # noqa: E402
from features.availability_snapshots import filter_causal_availability_history  # noqa: E402
from features.expected_role_prior import minutes_if_appearance  # noqa: E402
from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model  # noqa: E402

OUT = Path(__file__).resolve().parent
CACHE = ROOT / ".tmp/agent/avail-masked-minutes-s1"
SEASON = "2025-26"
WORK = CACHE / SEASON
BASE = "shield"
ARMS = (
    BASE,
    "m1_avail_le25",
    "m1_avail_le50",
    "m1_avail_no_ramp",
    "m2_ret_conf_1s",
    "m2_ret_conf_no_ramp",
    "m3_tsw_2of3",
    "m3_tsw_grad",
    "comb_m2_m3_2of3",
    "comb_m2noramp_m3_2of3",
    "comb_m2noramp_m3_grad",
)
UNAVAIL_STATUSES = frozenset({"i", "s", "u", "n"})
STATE_COLS = (
    "p_dnp",
    "p_start",
    "p_sub_in",
    "xmins_if_start",
    "xmins_if_sub_in",
    "p_60_if_start",
    "p_60_if_sub_in",
    "appearance_probability",
    "minutes_if_appearance",
    "avg_mins_3gw",
)
GATE4_REF = {
    "t0_active_mae": 17.0511,
    "t05_active_mae": 20.4913,
    "t0_false_start_pct": 15.990,
    "t0_brier": 0.23410,
    "t0_xp_rmse": 1.9261,
}
MinutesMap = dict[tuple[int, int], float]


def _is_cleared_outfielder(row: Any) -> bool:
    pos = int(row.position_id) if pd.notna(row.position_id) else 0
    if pos not in (2, 3, 4):
        return False
    status = str(row.status or "").strip().lower()
    if status != "a":
        return False
    chance = getattr(row, "chance_of_playing_next_round", np.nan)
    return bool(pd.isna(chance) or float(chance) >= 100.0)


def _unavailable_keys(
    availability: pd.DataFrame,
    target_gw: int,
    *,
    chance_thresh: float = 25.0,
) -> set[tuple[int, int]]:
    causal = filter_causal_availability_history(availability, target_gw)
    if causal.empty:
        return set()
    status = causal["status"].astype(str).str.strip().str.lower()
    chance = pd.to_numeric(causal["chance_of_playing_next_round"], errors="coerce")
    mask = status.isin(UNAVAIL_STATUSES) | (chance.notna() & (chance <= chance_thresh))
    return {
        (int(r.player_id), int(r.gameweek_id))
        for r in causal.loc[mask, ["player_id", "gameweek_id"]].itertuples(index=False)
    }


def _last_unavail_gw_by_pid(unavail: set[tuple[int, int]]) -> dict[int, int]:
    out: dict[int, int] = {}
    for pid, gw in unavail:
        if pid not in out or gw > out[pid]:
            out[pid] = gw
    return out


def _post_return_info(
    club_rows: pd.DataFrame,
    last_unavail_gw: int,
) -> tuple[int, set[int]]:
    """Return ``(starts_since_return, ramp_cameo_fixture_ids)`` strictly after ``last_unavail_gw``."""
    if club_rows.empty:
        return 0, set()
    sort_cols = [c for c in ("gameweek_id", "fixture_id") if c in club_rows.columns]
    after = club_rows[club_rows["gameweek_id"] > last_unavail_gw].sort_values(sort_cols, kind="stable")
    if after.empty:
        return 0, set()
    mins = pd.to_numeric(after["minutes"], errors="coerce").fillna(0.0)
    starts = pd.to_numeric(
        after["starts"] if "starts" in after.columns else pd.Series(0.0, index=after.index),
        errors="coerce",
    ).fillna(0.0)
    starts_since_return = int((starts > 0.0).sum())
    ramp_fids: set[int] = set()
    seen_start = False
    for m_val, s_val, fid in zip(mins.tolist(), starts.tolist(), after["fixture_id"].tolist()):
        if s_val > 0.0:
            seen_start = True
            break
        if not seen_start and m_val > 0.0:
            ramp_fids.add(int(fid))
    return starts_since_return, ramp_fids


def _apply_tsw_mode(
    club_rows: pd.DataFrame,
    full_summary: dict[str, float],
    state_prior: fb.StateStats,
    mode: str,
) -> dict[str, float]:
    """Apply default, 2-of-3, or graduated Trailing Start Window blending."""
    if club_rows.empty:
        return full_summary
    sort_cols = [c for c in ("gameweek_id", "fixture_id") if c in club_rows.columns]
    ordered = club_rows.sort_values(sort_cols, kind="stable")
    streak = fb._trailing_start_count(ordered)

    win_rows: pd.DataFrame | None = None
    weight = 0.0
    if mode == "default":
        if streak >= fb.TRAILING_START_WINDOW_K:
            win_rows = ordered.iloc[-fb.TRAILING_START_WINDOW_K :]
            weight = fb.TRAILING_START_WINDOW_WEIGHT
    elif mode == "2of3":
        if streak >= 3:
            win_rows = ordered.iloc[-3:]
            weight = 0.90
        elif len(ordered) >= 3:
            last3 = ordered.iloc[-3:]
            mins3 = pd.to_numeric(last3["minutes"], errors="coerce").fillna(0.0)
            starts3 = pd.to_numeric(
                last3["starts"] if "starts" in last3.columns else pd.Series(0.0, index=last3.index),
                errors="coerce",
            ).fillna(0.0)
            n_starts3 = int(((mins3 > 0.0) & (starts3 > 0.0)).sum())
            if n_starts3 >= 2:
                win_rows = last3
                weight = 0.55
    elif mode == "grad":
        if streak >= 3:
            win_rows = ordered.iloc[-3:]
            weight = 0.90
        elif streak == 2:
            win_rows = ordered.iloc[-2:]
            weight = 0.60
        elif streak == 1:
            win_rows = ordered.iloc[-1:]
            weight = 0.25
    else:
        raise ValueError(f"Unknown TSW mode: {mode!r}")

    if win_rows is None or win_rows.empty or weight <= 0.0:
        return full_summary
    win_state = fb._summarize_state_rows(win_rows, recency_decay=1.0)
    win_summary = fb._state_probability_summary(win_state, state_prior, fb.STATE_PRIOR_STRENGTH)
    return fb._blend_state_summaries(win_summary, full_summary, weight)


def _recompute_state_features(
    df_feat_base: pd.DataFrame,
    players: pd.DataFrame,
    fixtures: pd.DataFrame,
    history: pd.DataFrame,
    *,
    tsw_mode: str,
) -> pd.DataFrame:
    """Recompute Layer 1 Participation State features purely from ``< target_gw`` history."""
    if history.empty or df_feat_base.empty:
        return df_feat_base
    hist_ctx = fb._attach_fixture_clubs(history, fixtures)
    state_priors_by_band, state_priors_by_position = fb._aggregate_state_priors(
        hist_ctx, players, fb.STATE_RECENCY_DECAY
    )
    roster = df_feat_base[["player_id", "position_id", "now_cost", "club_id"]].drop_duplicates("player_id")
    updates: dict[int, dict[str, float]] = {}
    for row in roster.itertuples(index=False):
        pid = int(row.player_id)
        pos_id = int(row.position_id)
        band = fb._price_band(float(row.now_cost)) if pd.notna(row.now_cost) else 0
        club_id = int(row.club_id) if pd.notna(row.club_id) else None
        club_rows = fb._player_club_rows(hist_ctx, pid, club_id)
        cur_state = fb._summarize_state_rows(club_rows, fb.STATE_RECENCY_DECAY)
        state_prior = (
            state_priors_by_band.get((pos_id, band))
            or state_priors_by_position.get(pos_id)
            or fb._empty_state_stats()
        )
        full_summary = fb._state_probability_summary(cur_state, state_prior, fb.STATE_PRIOR_STRENGTH)
        summary = _apply_tsw_mode(club_rows, full_summary, state_prior, tsw_mode)
        mia = minutes_if_appearance(
            summary["p_start"], summary["p_sub_in"], summary["xmins_if_start"], summary["xmins_if_sub_in"]
        )
        updates[pid] = {
            "p_dnp": float(summary["p_dnp"]),
            "p_start": float(summary["p_start"]),
            "p_sub_in": float(summary["p_sub_in"]),
            "xmins_if_start": float(summary["xmins_if_start"]),
            "xmins_if_sub_in": float(summary["xmins_if_sub_in"]),
            "p_60_if_start": float(summary["p_60_if_start"]),
            "p_60_if_sub_in": float(summary["p_60_if_sub_in"]),
            "appearance_probability": float(1.0 - summary["p_dnp"]),
            "minutes_if_appearance": float(mia),
            "avg_mins_3gw": float(mia),
        }

    out = df_feat_base.copy()
    pid_series = out["player_id"].astype(int)
    for col in STATE_COLS:
        if col in out.columns:
            mapped = pid_series.map({k: v[col] for k, v in updates.items()})
            out[col] = mapped.where(mapped.notna(), out[col])
    if "chance_of_playing_next_round" in out.columns and "chance_of_playing" in out.columns:
        api_chance = pd.to_numeric(out["chance_of_playing_next_round"], errors="coerce")
        out["chance_of_playing"] = api_chance.where(
            api_chance.notna(),
            out["appearance_probability"].fillna(1.0) * 100.0,
        )
        if "status" in out.columns:
            out["chance_of_playing"] = out["chance_of_playing"].where(
                ~out["status"].isin({"u", "n"}), 0.0
            )
    return out


def _native_mins_map(model_pred: pd.DataFrame) -> MinutesMap:
    agg = model_pred.groupby(["player_id", "gameweek_id"], as_index=False)["projected_minutes"].sum()
    return {
        (int(r.player_id), int(r.gameweek_id)): float(r.projected_minutes)
        for r in agg.itertuples(index=False)
    }


def _shield_layers(
    players: pd.DataFrame,
    fixtures: pd.DataFrame,
    history: pd.DataFrame,
    gw: int,
    horizon: int,
    native: MinutesMap,
    seed_perfs: pd.DataFrame,
    seed_players: pd.DataFrame,
    reference: date,
    availability: pd.DataFrame,
) -> tuple[MinutesMap, MinutesMap, MinutesMap]:
    hard, soft, post = shield.build_soft_shield_layers(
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
    planning_gws = list(range(gw, gw + horizon))
    filtered_post = shield.filter_depressed_post_return(players, fixtures, planning_gws, post, native)
    return hard, soft, filtered_post


def _finalize_with_gkp(
    players: pd.DataFrame,
    fixtures: pd.DataFrame,
    history: pd.DataFrame,
    gw: int,
    horizon: int,
    combined: MinutesMap,
    seed_perfs: pd.DataFrame,
    seed_players: pd.DataFrame,
) -> MinutesMap:
    gkp = shield.build_sparse_gkp_baseline(
        players,
        fixtures,
        history,
        gw,
        horizon,
        soft_overrides=combined,
        seed_perfs=seed_perfs,
        seed_players=seed_players,
    )
    return {**combined, **gkp}


def _m1_overlay(
    players: pd.DataFrame,
    fixtures: pd.DataFrame,
    history: pd.DataFrame,
    gw: int,
    horizon: int,
    native: MinutesMap,
    availability: pd.DataFrame,
    locked_keys: set[tuple[int, int]],
    *,
    chance_thresh: float = 25.0,
    exclude_ramp_if_returned: bool = False,
) -> MinutesMap:
    """Mechanism 1: recompute Participation State excluding Unavailable GWs (and optionally ramp cameos)."""
    if history.empty:
        return {}
    unavail = _unavailable_keys(availability, gw, chance_thresh=chance_thresh)
    last_unavail = _last_unavail_gw_by_pid(unavail)
    if not last_unavail:
        return {}

    hist_ctx = fb._attach_fixture_clubs(history, fixtures)
    state_priors_by_band, state_priors_by_position = fb._aggregate_state_priors(
        hist_ctx, players, fb.STATE_RECENCY_DECAY
    )
    planning_gws = list(range(gw, gw + horizon))
    club_gw_fixtures, _ = shield._extract_club_schedule(fixtures, planning_gws)

    out: MinutesMap = {}
    for row in players.itertuples(index=False):
        if not _is_cleared_outfielder(row):
            continue
        pid = int(row.id)
        if pid not in last_unavail:
            continue
        cid = int(row.club_id)
        pos_id = int(row.position_id)
        band = fb._price_band(float(row.now_cost)) if pd.notna(row.now_cost) else 0
        club_rows = fb._player_club_rows(hist_ctx, pid, cid)
        if club_rows.empty:
            continue

        masked = club_rows[~club_rows["gameweek_id"].apply(lambda g: (pid, int(g)) in unavail)]
        if exclude_ramp_if_returned:
            starts_back, ramp_fids = _post_return_info(club_rows, last_unavail[pid])
            if starts_back >= 1 and ramp_fids:
                masked = masked[~masked["fixture_id"].astype(int).isin(ramp_fids)]
        if masked.empty:
            continue

        state_prior = (
            state_priors_by_band.get((pos_id, band))
            or state_priors_by_position.get(pos_id)
            or fb._empty_state_stats()
        )
        cur_state = fb._summarize_state_rows(masked, fb.STATE_RECENCY_DECAY)
        full_summary = fb._state_probability_summary(cur_state, state_prior, fb.STATE_PRIOR_STRENGTH)
        summary = _apply_tsw_mode(masked, full_summary, state_prior, "default")
        per_fix_target = (
            summary["p_start"] * summary["xmins_if_start"]
            + summary["p_sub_in"] * summary["xmins_if_sub_in"]
        )
        for target_gw in planning_gws:
            key = (pid, target_gw)
            if key in locked_keys:
                continue
            n_fix = len(club_gw_fixtures.get((cid, target_gw), []))
            if n_fix == 0:
                continue
            target_m = float(per_fix_target * n_fix)
            if target_m > float(native.get(key, 0.0)):
                out[key] = target_m
    return out


def _m2_overlay(
    players: pd.DataFrame,
    fixtures: pd.DataFrame,
    history: pd.DataFrame,
    gw: int,
    horizon: int,
    native: MinutesMap,
    seed_perfs: pd.DataFrame,
    seed_players: pd.DataFrame,
    availability: pd.DataFrame,
    locked_keys: set[tuple[int, int]],
    *,
    exclude_ramp_cameos: bool = False,
) -> MinutesMap:
    """Mechanism 2: post-return confirmation gate (``starts_since_return >= 1``)."""
    if history.empty:
        return {}
    unavail = _unavailable_keys(availability, gw, chance_thresh=25.0)
    last_unavail = _last_unavail_gw_by_pid(unavail)
    if not last_unavail:
        return {}

    fit_mins_map, _, _, _, seed_priors = shield._fit_baseline_and_tenure(
        players, history, seed_perfs, seed_players
    )
    stats_map = shield._compute_healthy_participation_stats(
        players, fixtures, history, seed_priors, availability, gw
    )
    hist_ctx = fb._attach_fixture_clubs(history, fixtures)
    club_gw_fids = shield._build_club_gw_fixture_history(fixtures, gw)
    started_fids_by_pid: dict[int, set[int]] = {}
    st_rows = history[pd.to_numeric(history["starts"], errors="coerce").fillna(0) > 0]
    for r in st_rows[["player_id", "fixture_id"]].itertuples(index=False):
        started_fids_by_pid.setdefault(int(r.player_id), set()).add(int(r.fixture_id))

    planning_gws = list(range(gw, gw + horizon))
    club_gw_fixtures, _ = shield._extract_club_schedule(fixtures, planning_gws)

    out: MinutesMap = {}
    for row in players.itertuples(index=False):
        if not _is_cleared_outfielder(row):
            continue
        pid = int(row.id)
        if pid not in last_unavail:
            continue
        cid = int(row.club_id)
        club_rows = fb._player_club_rows(hist_ctx, pid, cid)
        starts_back, ramp_fids = _post_return_info(club_rows, last_unavail[pid])
        if starts_back < 1:
            continue

        if exclude_ramp_cameos:
            past_pairs = club_gw_fids.get(cid, [])
            healthy_fids = [
                fid for p_gw, fid in past_pairs
                if (pid, p_gw) not in unavail and fid not in ramp_fids
            ]
            n_healthy = len(healthy_fids)
            started_set = started_fids_by_pid.get(pid, set())
            healthy_starts = sum(1 for fid in healthy_fids if fid in started_set)
            seed_rate, _, seed_starts = seed_priors.get(pid, (0.0, 0.0, 0))
            if n_healthy >= 3:
                start_rate = healthy_starts / n_healthy
            elif seed_starts >= 5:
                start_rate = (healthy_starts + 3.0 * seed_rate) / (n_healthy + 3.0)
            elif n_healthy >= 1:
                start_rate = healthy_starts / n_healthy
            else:
                start_rate = 0.0
        else:
            start_rate = stats_map[pid].start_rate

        per_fix_target = min(89.0, float(fit_mins_map[pid]) * min(0.85, float(start_rate)))
        for target_gw in planning_gws:
            key = (pid, target_gw)
            if key in locked_keys:
                continue
            n_fix = len(club_gw_fixtures.get((cid, target_gw), []))
            if n_fix == 0:
                continue
            target_m = float(per_fix_target * n_fix)
            if target_m > float(native.get(key, 0.0)):
                out[key] = target_m
    return out


def _returning_cohort_pids(
    players: pd.DataFrame,
    history: pd.DataFrame,
    seed_perfs: pd.DataFrame,
    seed_players: pd.DataFrame,
    availability: pd.DataFrame,
    gw: int,
) -> set[int]:
    """Causal Returning-Starter Cohort at origin ``gw``."""
    unavail = _unavailable_keys(availability, gw, chance_thresh=25.0)
    last_unavail = _last_unavail_gw_by_pid(unavail)
    if not last_unavail:
        return set()
    _, _, prior_starts_count, _, seed_priors = shield._fit_baseline_and_tenure(
        players, history, seed_perfs, seed_players
    )
    cohort: set[int] = set()
    for row in players.itertuples(index=False):
        if not _is_cleared_outfielder(row):
            continue
        pid = int(row.id)
        if pid not in last_unavail:
            continue
        seed_rate, _, seed_starts = seed_priors.get(pid, (0.0, 0.0, 0))
        if prior_starts_count.get(pid, 0) >= 1 or (seed_starts >= 5 and seed_rate >= 0.50):
            cohort.add(pid)
    return cohort


def _save_arm_outputs(
    arm: str,
    gw: int,
    horizon: int,
    players: pd.DataFrame,
    market: pd.DataFrame,
    features_df: pd.DataFrame,
    history: pd.DataFrame,
    xmins_map: MinutesMap,
) -> None:
    model = GlmDefL10SupK8Model()
    model.fit(history)
    pred = model.predict(fb.attach_external_xmins(features_df, xmins_map), horizon)
    wide = gate._wide_from_long(market, pred, range(gw, gw + horizon))
    long = gate._normalize_pred_for_minutes_eval(pred, players)
    name = f"gw{gw:02d}.parquet"
    for kind, frame in (("wide", wide), ("long", long)):
        path = WORK / f"{kind}_{arm}" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(path, index=False)


def prepare_deadline(origin: dict[str, Any], seed_str: str) -> dict[str, Any]:
    gw, deadline = int(origin["gw"]), str(origin["deadline_utc"])
    seed = Path(seed_str)
    name = f"gw{gw:02d}"
    forecast._prepare_gw_layer1(SEASON, gw, deadline, seed_str, CACHE, model_class=GlmDefL10SupK8Model)

    source = WORK / "verified_inputs" / name
    cached = WORK / "layer1_cache" / name
    players = pd.read_parquet(cached / "snap_players.parquet")
    fixtures = pd.read_parquet(cached / "snap_fixtures.parquet")
    history = pd.read_parquet(source / "player_performances.parquet")
    features_base = pd.read_parquet(cached / "df_feat_base.parquet")
    native_base: MinutesMap = (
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

    # Gate 3: strict historical causality assertions
    assert history.empty or int(history["gameweek_id"].max()) < gw, f"GW{gw}: history leak"
    assert availability.empty or int(availability["gameweek_id"].max()) < gw, f"GW{gw}: avail leak"

    # Parity check for Layer 1 state recomputation helper on mid-season GW10
    tsw_parity_max_diff = 0.0
    if gw == 10:
        parity_feat = _recompute_state_features(features_base, players, fixtures, history, tsw_mode="default")
        tsw_parity_max_diff = float((parity_feat["p_start"] - features_base["p_start"]).abs().max())
        assert tsw_parity_max_diff < 1e-4, f"TSW default parity failed on GW10: max_diff={tsw_parity_max_diff}"

    # Base Shield layers & Gate 4 parity assertion
    hard0, soft0, post0 = _shield_layers(
        players, fixtures, history, gw, horizon, native_base, seed_perfs, seed_players, reference, availability
    )
    locked0 = set(hard0) | set(soft0) | set(post0)
    shield_map = _finalize_with_gkp(
        players, fixtures, history, gw, horizon, {**post0, **soft0, **hard0}, seed_perfs, seed_players
    )
    expected_shield = shield.build_frozen_internal_minutes_baseline(
        players, fixtures, history, gw, horizon,
        native_mins_map=native_base,
        seed_perfs=seed_perfs,
        seed_players=seed_players,
        reference_date=reference,
        availability_history=availability,
    )
    assert shield_map == expected_shield, f"GW{gw}: Shield baseline mismatch"

    _save_arm_outputs(BASE, gw, horizon, players, market, features_base, history, shield_map)

    # Mechanism 1 & 2 (Layer 2 on base features)
    for arm, ov in (
        ("m1_avail_le25", _m1_overlay(players, fixtures, history, gw, horizon, native_base, availability, locked0, chance_thresh=25.0)),
        ("m1_avail_le50", _m1_overlay(players, fixtures, history, gw, horizon, native_base, availability, locked0, chance_thresh=50.0)),
        ("m1_avail_no_ramp", _m1_overlay(players, fixtures, history, gw, horizon, native_base, availability, locked0, chance_thresh=25.0, exclude_ramp_if_returned=True)),
        ("m2_ret_conf_1s", _m2_overlay(players, fixtures, history, gw, horizon, native_base, seed_perfs, seed_players, availability, locked0, exclude_ramp_cameos=False)),
        ("m2_ret_conf_no_ramp", _m2_overlay(players, fixtures, history, gw, horizon, native_base, seed_perfs, seed_players, availability, locked0, exclude_ramp_cameos=True)),
    ):
        comb = {**ov, **post0, **soft0, **hard0}
        fmap = _finalize_with_gkp(players, fixtures, history, gw, horizon, comb, seed_perfs, seed_players)
        _save_arm_outputs(arm, gw, horizon, players, market, features_base, history, fmap)

    # Mechanism 3 (Layer 1 pure-history) + Combinations
    for mode, base_arm, combo_specs in (
        (
            "2of3",
            "m3_tsw_2of3",
            (("comb_m2_m3_2of3", False), ("comb_m2noramp_m3_2of3", True)),
        ),
        (
            "grad",
            "m3_tsw_grad",
            (("comb_m2noramp_m3_grad", True),),
        ),
    ):
        mod_feat = _recompute_state_features(features_base, players, fixtures, history, tsw_mode=mode)
        m_nat = GlmDefL10SupK8Model()
        m_nat.fit(history)
        mod_native = _native_mins_map(m_nat.predict(mod_feat, horizon))
        h_m, s_m, p_m = _shield_layers(
            players, fixtures, history, gw, horizon, mod_native, seed_perfs, seed_players, reference, availability
        )
        locked_m = set(h_m) | set(s_m) | set(p_m)
        base_fmap = _finalize_with_gkp(
            players, fixtures, history, gw, horizon, {**p_m, **s_m, **h_m}, seed_perfs, seed_players
        )
        _save_arm_outputs(base_arm, gw, horizon, players, market, mod_feat, history, base_fmap)

        for c_arm, no_ramp in combo_specs:
            ov = _m2_overlay(
                players, fixtures, history, gw, horizon, mod_native, seed_perfs, seed_players,
                availability, locked_m, exclude_ramp_cameos=no_ramp,
            )
            comb = {**ov, **p_m, **s_m, **h_m}
            fmap = _finalize_with_gkp(players, fixtures, history, gw, horizon, comb, seed_perfs, seed_players)
            _save_arm_outputs(c_arm, gw, horizon, players, market, mod_feat, history, fmap)

    cohort_pids = _returning_cohort_pids(players, history, seed_perfs, seed_players, availability, gw)
    (cached / "cohort_pids.json").write_text(json.dumps(sorted(cohort_pids)), encoding="utf-8")

    unavail_25 = _unavailable_keys(availability, gw, chance_thresh=25.0)
    unavail_50 = _unavailable_keys(availability, gw, chance_thresh=50.0)
    cleared_outfield = sum(1 for r in players.itertuples(index=False) if _is_cleared_outfielder(r))
    return {
        "gw": gw,
        "total_players": int(len(players)),
        "outfielders": int(players["position_id"].isin((2, 3, 4)).sum()),
        "cleared_outfielders": int(cleared_outfield),
        "hist_rows": int(len(history)),
        "hist_max_gw": int(history["gameweek_id"].max()) if not history.empty else 0,
        "avail_rows": int(len(availability)),
        "avail_max_gw": int(availability["gameweek_id"].max()) if not availability.empty else 0,
        "unavail_keys_le25": int(len(unavail_25)),
        "unavail_keys_le50": int(len(unavail_50)),
        "cohort_players": int(len(cohort_pids)),
        "tsw_parity_max_diff": tsw_parity_max_diff,
    }


def _evaluate_cohort_slice(perfs: pd.DataFrame, arm: str) -> list[dict[str, Any]]:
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
            eval_gw = gw + step
            ef = build_minutes_evaluation_frame(long_c, perfs, eval_gw)
            if not ef.empty:
                t05_frames.append(ef)
                if step == 0:
                    t0_frames.append(ef)

    rows: list[dict[str, Any]] = []
    for label, frames in (("t0", t0_frames), ("t05", t05_frames)):
        df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        if df.empty:
            rows.append({
                "arm": arm, "horizon_slice": label, "n_rows": 0, "n_active_rows": 0,
                "n_players": 0, "active_mae": np.nan, "signed_bias": np.nan,
                "missed_starter_pct": np.nan, "false_start_pct": np.nan, "brier": np.nan,
            })
            continue
        m = compute_minutes_metrics(df)
        active = df[(df["projected_minutes"] > 0.0) | (df["actual_minutes"] > 0.0)]
        signed_bias = float((active["projected_minutes"] - active["actual_minutes"]).mean()) if not active.empty else np.nan
        rows.append({
            "arm": arm,
            "horizon_slice": label,
            "n_rows": int(len(df)),
            "n_active_rows": int(len(active)),
            "n_players": int(df["player_id"].nunique()),
            "active_mae": round(m.mae, 4),
            "signed_bias": round(signed_bias, 4) if np.isfinite(signed_bias) else np.nan,
            "missed_starter_pct": round(float(m.stratified.get("missed_starter_rate", 0.0)) * 100.0, 3),
            "false_start_pct": round(float(m.stratified.get("false_start_rate", 0.0)) * 100.0, 3),
            "brier": round(m.brier_score, 5),
        })
    return rows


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


def main() -> None:
    gate.assert_historical_eval_season(SEASON, purpose="dev")
    OUT.mkdir(parents=True, exist_ok=True)
    if (WORK / "layer1_cache").exists():
        raise FileExistsError(f"Remove existing scratch dir first: {CACHE}")

    print("serial-safe max_concurrent_runs=1, max_workers=4", flush=True)
    manifest, seed = forecast.stage_s1_inputs(WORK)
    origins = manifest["origins"]
    assert len(origins) == 38, f"Expected 38 origins, got {len(origins)}"

    # Gate 1 checks: files & bootstrap schema
    bdir = ROOT / f"data/reports/empirical_mirrors/{SEASON}/bootstraps"
    bootstrap_files = sorted(bdir.glob("gw*.json.xz"))
    assert len(bootstrap_files) == 38, f"Expected 38 bootstrap files, got {len(bootstrap_files)}"
    for req_dir in (
        ROOT / f"data/archive/{SEASON}/processed",
        ROOT / "data/archive/2024-25/processed",
    ):
        for fname in ("players.parquet", "player_performances.parquet", "fixtures.parquet"):
            assert (req_dir / fname).is_file(), f"Missing {req_dir / fname}"

    audit_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(prepare_deadline, origin, str(seed)) for origin in origins]
        for fut in futures:
            res = fut.result()
            audit_rows.append(res)
            print(
                f"Prepared GW{res['gw']:02d} (cohort={res['cohort_players']}, "
                f"unavail25={res['unavail_keys_le25']}, parity={res['tsw_parity_max_diff']:.2e})",
                flush=True,
            )
    audit_df = pd.DataFrame(audit_rows).sort_values("gw").reset_index(drop=True)
    audit_df.to_csv(OUT / "gates_1_5_audit.csv", index=False)

    # Evaluate Stage 1 metrics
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
        c_slice = _evaluate_cohort_slice(perfs, arm)
        cohort_rows.extend(c_slice)
        print(
            f"[{arm}] t0_mae={row['t0_active_mae']} t05_mae={row['t05_active_mae']} "
            f"t0_fs={row['t0_false_start_pct']} t0_brier={row['t0_brier']} "
            f"pass={row.get('stage1_pass', 'REF')} | "
            f"cohort_t0_mae={c_slice[0]['active_mae']} bias={c_slice[0]['signed_bias']}",
            flush=True,
        )

    stage1_df = pd.DataFrame(stage1_rows)
    stage1_df.to_csv(OUT / "s1_stage1_summary.csv", index=False)
    cohort_df = pd.DataFrame(cohort_rows)
    cohort_df.to_csv(OUT / "s1_returning_cohort.csv", index=False)

    # Gate 4 parity vs continuity_stage1.csv
    base_row = stage1_rows[0]
    gate4_diffs = {k: round(abs(float(base_row[k]) - v), 6) for k, v in GATE4_REF.items()}
    gate4_pass = all(d <= 1e-4 for d in gate4_diffs.values())

    # Gate 5 cohort support
    c0_base = next(r for r in cohort_rows if r["arm"] == BASE and r["horizon_slice"] == "t0")
    c05_base = next(r for r in cohort_rows if r["arm"] == BASE and r["horizon_slice"] == "t05")
    gws_with_cohort = int((audit_df["cohort_players"] > 0).sum())
    gate5_pass = int(c0_base["n_active_rows"]) >= 200 and gws_with_cohort >= 20

    summary = {
        "season": SEASON,
        "gate1_data_availability": {"status": "PASS", "origins": 38, "bootstrap_files": len(bootstrap_files)},
        "gate2_data_quality": {
            "status": "PASS",
            "gws_with_avail": int((audit_df["avail_rows"] > 0).sum()),
            "total_unavail_le25_gw38": int(audit_df.loc[audit_df["gw"] == 38, "unavail_keys_le25"].iloc[0]),
            "total_unavail_le50_gw38": int(audit_df.loc[audit_df["gw"] == 38, "unavail_keys_le50"].iloc[0]),
            "tsw_default_parity_gw10_max_diff": float(audit_df.loc[audit_df["gw"] == 10, "tsw_parity_max_diff"].iloc[0]),
        },
        "gate3_historical_causality": {
            "status": "PASS",
            "all_history_lt_gw": bool((audit_df["hist_max_gw"] < audit_df["gw"]).all()),
            "all_avail_lt_gw": bool((audit_df["avail_max_gw"] < audit_df["gw"]).all()),
        },
        "gate4_baseline_replay": {
            "status": "PASS" if gate4_pass else "FAIL",
            "ref": GATE4_REF,
            "actual": {k: float(base_row[k]) for k in GATE4_REF},
            "abs_diffs": gate4_diffs,
        },
        "gate5_experimental_feasibility": {
            "status": "PASS" if gate5_pass else "FAIL",
            "t0_cohort_rows": int(c0_base["n_rows"]),
            "t0_cohort_active_rows": int(c0_base["n_active_rows"]),
            "t0_cohort_players": int(c0_base["n_players"]),
            "t05_cohort_rows": int(c05_base["n_rows"]),
            "t05_cohort_active_rows": int(c05_base["n_active_rows"]),
            "gws_with_cohort": gws_with_cohort,
            "thresholds": {"min_t0_active_rows": 200, "min_gws_with_cohort": 20},
        },
    }
    (OUT / "gates_1_5_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print("DONE:", json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()

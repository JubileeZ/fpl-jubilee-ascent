"""Step A: S-1 (2025-26) Stage 1 screen of causal Unavailable GW covariates inside Layer 1 learned_start.

Subclasses ``GlmDefL10SupK8Model`` strictly inside this research runner (zero edits to
``models/`` or ``features/``) to test whether mass-preserving ridge-logistic regression
learns calibrated discounts for returning starters without breaching false-start guards.
Zero S-2 looks; zero 2026-27 reads.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
import json
from pathlib import Path
import sys
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
BASELINE_DIR = ROOT / "docs/research/internal-minutes-baseline"
IDEATION_DIR = ROOT / "docs/research/candidate-ideation"
THIS_DIR = Path(__file__).resolve().parent
for _p in (ROOT, BASELINE_DIR, IDEATION_DIR, THIS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import stage1_runner as s1  # noqa: E402
import track_a_v2_runner as gate  # noqa: E402
import track_b_v2_runner as forecast  # noqa: E402
from features import builder as fb  # noqa: E402
from features import internal_xmins as shield  # noqa: E402
from models.base import resolve_asof_target_gw  # noqa: E402
from models.bundle_310_all3 import _BUNDLE_START_DECAY, _COLD_POS_PRIOR  # noqa: E402
from models.def_xg_shrink_challenger import DefXgShrinkChallengerModel  # noqa: E402
from models.face_value_challenger import FaceValueChallengerModel  # noqa: E402
from models.glm_def_l10_sup_k8 import GlmDefL10SupK8Model  # noqa: E402
from models.learned_start_challenger import (  # noqa: E402
    _COVARIATES,
    _LAGS,
    _MIN_ROWS,
    _MIN_TARGET_GW,
    _MIN_TRAIN_GW,
    _RIDGE_LAMBDA,
    _covariates,
    _fit_logistic,
    _panel,
    learned_start_probabilities,
    preserve_mass,
    target_start_probabilities,
)
from models.participation_state_hybrid import _validate_oracle_state_columns  # noqa: E402

CACHE = ROOT / ".tmp/agent/l1-avail-minutes-s1"
SEASON = "2025-26"
WORK = CACHE / SEASON
BASE = "shield"
ARMS = (BASE, "l1_healthy_frac", "l1_unavail_lags", "l1_avail_mass_h", "l1_avail_hdecay85")

HEALTHY_FRAC_COVS = tuple("healthy_club_frac" if c == "club_frac" else c for c in _COVARIATES)
FULL_AVAIL_COVS = (
    *HEALTHY_FRAC_COVS,
    "unavail_lag1",
    "unavail_lag2",
    "unavail_last3",
    "since_healthy_start",
)
UNAVAIL_STATUSES = frozenset({"i", "s", "u", "n"})


def _unavail_now_pids(players: pd.DataFrame) -> set[int]:
    if players.empty:
        return set()
    status = players["status"].astype(str).str.strip().str.lower()
    chance = pd.to_numeric(players["chance_of_playing_next_round"], errors="coerce")
    mask = status.isin(UNAVAIL_STATUSES) | (chance.notna() & (chance <= 25.0))
    return {int(pid) for pid in players.loc[mask, "id"].tolist()}


def _augment_panel_covariates(
    panel: pd.DataFrame,
    positions: pd.Series,
    unavail_hist: set[tuple[int, int]],
    unavail_now: set[int],
    target_gw: int,
) -> pd.DataFrame:
    """Build baseline ``learned_start`` covariates plus causal availability features."""
    panel = panel.sort_values(["player_id", "gameweek_id"], kind="stable").reset_index(drop=True)
    cov = _covariates(panel, positions)

    pids = panel["player_id"].to_numpy(dtype=np.int64)
    gws = panel["gameweek_id"].to_numpy(dtype=np.int64)
    started = panel["started"].to_numpy(dtype=float)
    clubs = panel["club"].to_numpy()
    u_flag = np.array(
        [
            (1.0 if int(pid) in unavail_now else 0.0)
            if int(gw) == target_gw
            else (1.0 if (int(pid), int(gw)) in unavail_hist else 0.0)
            for pid, gw in zip(pids, gws)
        ],
        dtype=float,
    )
    cov["is_unavail"] = u_flag

    # Causal lagged availability features (strictly earlier panel rows)
    u_series = pd.Series(u_flag)
    grp_u = u_series.groupby(panel["player_id"], sort=False)
    cov["unavail_lag1"] = grp_u.shift(1).fillna(0.0).to_numpy(dtype=float)
    cov["unavail_lag2"] = grp_u.shift(2).fillna(0.0).to_numpy(dtype=float)
    cov["unavail_last3"] = (
        cov["unavail_lag1"] + cov["unavail_lag2"] + grp_u.shift(3).fillna(0.0).to_numpy(dtype=float)
    )

    # Count of non-unavailable panel rows strictly between last start and current row (cap 6)
    since_h = np.zeros(len(panel), dtype=float)
    prev_pid = -1
    cur = 0
    for idx in range(len(panel)):
        pid = int(pids[idx])
        if pid != prev_pid:
            prev_pid = pid
            cur = 0
        since_h[idx] = float(min(_LAGS, cur))
        if np.isfinite(started[idx]) and started[idx] >= 1.0:
            cur = 0
        elif u_flag[idx] < 0.5:
            cur += 1
    cov["since_healthy_start"] = since_h

    # healthy_club_frac = prior_starts / max(1, prior_available_club_gws)
    club_gws = panel[["club", "gameweek_id"]].dropna().drop_duplicates()
    club_gw_sets: dict[Any, np.ndarray] = {
        c: np.sort(g["gameweek_id"].to_numpy(dtype=np.int64))
        for c, g in club_gws.groupby("club")
    }
    club_unavail_by_pid: dict[tuple[int, Any], list[int]] = {}
    for pid, gw, c in zip(pids, gws, clubs):
        if pd.isna(c) or int(gw) >= target_gw:
            continue
        if (int(pid), int(gw)) in unavail_hist:
            c_arr = club_gw_sets.get(c)
            if c_arr is not None:
                pos_idx = int(np.searchsorted(c_arr, int(gw)))
                if pos_idx < len(c_arr) and int(c_arr[pos_idx]) == int(gw):
                    club_unavail_by_pid.setdefault((int(pid), c), []).append(int(gw))
    club_unavail_sorted = {k: np.sort(np.array(v, dtype=np.int64)) for k, v in club_unavail_by_pid.items()}

    started_filled = panel["started"].fillna(0.0)
    prior_starts = (started_filled.groupby(panel["player_id"]).cumsum() - started_filled).to_numpy(dtype=float)
    n_avail_club = np.zeros(len(panel), dtype=float)
    for idx in range(len(panel)):
        c = clubs[idx]
        if pd.isna(c) or c not in club_gw_sets:
            continue
        gw = int(gws[idx])
        n_club = int(np.searchsorted(club_gw_sets[c], gw))
        u_arr = club_unavail_sorted.get((int(pids[idx]), c))
        n_u = int(np.searchsorted(u_arr, gw)) if u_arr is not None else 0
        n_avail_club[idx] = float(max(0, n_club - n_u))

    healthy_frac = np.where(
        n_avail_club > 0.0,
        np.clip(prior_starts / np.maximum(n_avail_club, 1.0), 0.0, 1.0),
        cov["club_frac"].to_numpy(dtype=float),
    )
    cov["healthy_club_frac"] = healthy_frac
    return cov


def _fit_and_predict_avail_start(
    history_df: pd.DataFrame,
    features_df: pd.DataFrame,
    unavail_hist: set[tuple[int, int]],
    unavail_now: set[int],
    *,
    cov_cols: tuple[str, ...],
    filter_unavail_train: bool,
) -> tuple[dict[int, float], dict[str, float]]:
    if history_df.empty or features_df.empty:
        return {}, {}
    target_gw = resolve_asof_target_gw(features_df, history_df)
    if target_gw < _MIN_TARGET_GW:
        return {}, {}

    current = features_df[["player_id", "position_id", "club_id"]].drop_duplicates(subset=["player_id"])
    positions = current.set_index("player_id")["position_id"]
    panel = _panel(history_df)
    panel = panel[panel["gameweek_id"] < target_gw]
    seen = current[current["player_id"].isin(panel["player_id"])]
    future = pd.DataFrame({
        "player_id": seen["player_id"],
        "gameweek_id": target_gw,
        "started": np.nan,
        "minutes": np.nan,
        "club": seen["club_id"],
    })
    cov = _augment_panel_covariates(
        pd.concat([panel, future], ignore_index=True),
        positions,
        unavail_hist,
        unavail_now,
        target_gw,
    )
    mask = cov["started"].notna() & cov["gameweek_id"].ge(_MIN_TRAIN_GW) & cov["n_prior"].ge(1) & cov["has_pos"]
    if filter_unavail_train:
        mask = mask & cov["is_unavail"].lt(0.5)
    train = cov.loc[mask]
    if len(train) < _MIN_ROWS:
        return {}, {}

    x_train = train[list(cov_cols)].to_numpy(dtype=float)
    y_train = train["started"].to_numpy(dtype=float)
    beta, mean, std = _fit_logistic(x_train, y_train, _RIDGE_LAMBDA)
    if not np.all(np.isfinite(beta)):
        raise ValueError(f"Non-finite beta at GW{target_gw}: {beta}")

    pred = cov[cov["gameweek_id"].eq(target_gw) & cov["started"].isna() & cov["n_prior"].ge(1)]
    x_pred = (pred[list(cov_cols)].to_numpy(dtype=float) - mean) / std
    p = 1.0 / (1.0 + np.exp(-np.clip(beta[0] + x_pred @ beta[1:], -30.0, 30.0)))
    coeffs = {"intercept": round(float(beta[0]), 6)}
    coeffs.update({col: round(float(b), 6) for col, b in zip(cov_cols, beta[1:], strict=True)})
    return {int(pid): float(v) for pid, v in zip(pred["player_id"], p)}, coeffs


def _avail_masked_champ_p_start(
    features_df: pd.DataFrame,
    players: pd.DataFrame,
    fixtures: pd.DataFrame,
    history: pd.DataFrame,
    unavail_hist: set[tuple[int, int]],
) -> dict[int, float]:
    """Per-player healthy-only baseline ``p_start`` excluding Unavailable GWs (cleared outfielders only)."""
    if history.empty or not unavail_hist:
        return {}
    unavail_pids = {pid for pid, _ in unavail_hist}
    hist_ctx = fb._attach_fixture_clubs(history, fixtures)
    state_priors_by_band, state_priors_by_position = fb._aggregate_state_priors(
        hist_ctx, players, fb.STATE_RECENCY_DECAY
    )
    out: dict[int, float] = {}
    for row in players.itertuples(index=False):
        if not s1._is_cleared_outfielder(row):
            continue
        pid = int(row.id)
        if pid not in unavail_pids:
            continue
        cid = int(row.club_id)
        pos_id = int(row.position_id)
        band = fb._price_band(float(row.now_cost)) if pd.notna(row.now_cost) else 0
        club_rows = fb._player_club_rows(hist_ctx, pid, cid)
        if club_rows.empty:
            continue
        masked = club_rows[~club_rows["gameweek_id"].apply(lambda g: (pid, int(g)) in unavail_hist)]
        if masked.empty:
            continue
        prior = (
            state_priors_by_band.get((pos_id, band))
            or state_priors_by_position.get(pos_id)
            or fb._empty_state_stats()
        )
        cur = fb._summarize_state_rows(masked, fb.STATE_RECENCY_DECAY)
        full_sum = fb._state_probability_summary(cur, prior, fb.STATE_PRIOR_STRENGTH)
        summary = s1._apply_tsw_mode(masked, full_sum, prior, "default")
        out[pid] = float(summary["p_start"])
    return out


def _target_avail_mass_preserved(
    features_df: pd.DataFrame,
    p_learn: dict[int, float],
    *,
    target_gw: int,
    decay: float,
    unavail_now: set[int] | None,
    p_champ_override: dict[int, float] | None = None,
) -> dict[tuple[int, int], float]:
    """Mass-preserving start probabilities, optionally restricting scaling to available players."""
    if not p_learn or features_df.empty:
        return {}
    rows = features_df[features_df["player_id"].isin(p_learn) & pd.to_numeric(features_df["fixture_id"]).ge(0)]
    if rows.empty:
        return {}
    frame = rows[["player_id", "fixture_id", "gameweek_id"]].copy()
    frame["p_champ"] = [FaceValueChallengerModel._state_probabilities(row)[1] for _, row in rows.iterrows()]
    frame["p_new"] = frame["player_id"].map(p_learn).to_numpy(dtype=float)

    if p_champ_override:
        frame["p_base_h"] = [
            float(p_champ_override.get(int(pid), pc))
            for pid, pc in zip(frame["player_id"], frame["p_champ"])
        ]
    else:
        frame["p_base_h"] = frame["p_champ"]

    for _, group in frame.groupby("gameweek_id", dropna=False):
        if unavail_now is not None:
            avail_mask = ~group["player_id"].astype(int).isin(unavail_now)
            avail_idx = group.index[avail_mask]
            unavail_idx = group.index[~avail_mask]
            if len(avail_idx) > 0:
                target_mass = float(frame.loc[avail_idx, "p_champ"].sum())
                frame.loc[avail_idx, "p_new"] = preserve_mass(
                    frame.loc[avail_idx, "p_new"].to_numpy(dtype=float), target_mass
                )
                if p_champ_override:
                    frame.loc[avail_idx, "p_base_h"] = preserve_mass(
                        frame.loc[avail_idx, "p_base_h"].to_numpy(dtype=float), target_mass
                    )
            if len(unavail_idx) > 0:
                frame.loc[unavail_idx, "p_new"] = frame.loc[unavail_idx, "p_champ"]
                frame.loc[unavail_idx, "p_base_h"] = frame.loc[unavail_idx, "p_champ"]
        else:
            frame.loc[group.index, "p_new"] = preserve_mass(
                group["p_new"].to_numpy(dtype=float), float(group["p_champ"].sum())
            )

    h = (pd.to_numeric(frame["gameweek_id"]) - target_gw).clip(lower=0).to_numpy(dtype=float)
    w = decay ** h
    frame["p_out"] = frame["p_base_h"] + w * (frame["p_new"] - frame["p_base_h"])
    return {
        (int(pid), int(fid)): float(p)
        for pid, fid, p in zip(frame["player_id"], frame["fixture_id"], frame["p_out"])
    }


class _AvailLearnedStartGlmModel(GlmDefL10SupK8Model):
    """Research prototype overriding only ``_custom_p_target`` on ``GlmDefL10SupK8Model``."""

    def __init__(
        self,
        *,
        mode: str,
        players: pd.DataFrame,
        fixtures: pd.DataFrame,
        availability: pd.DataFrame,
    ) -> None:
        super().__init__()
        self._mode = mode
        self._players_snap = players
        self._fixtures_snap = fixtures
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
        unavail_now = _unavail_now_pids(self._players_snap)

        if self._mode == "l1_healthy_frac":
            p_learn, coeffs = _fit_and_predict_avail_start(
                self._raw_history,
                features_df,
                unavail_hist,
                unavail_now,
                cov_cols=HEALTHY_FRAC_COVS,
                filter_unavail_train=False,
            )
            self.last_coeffs = coeffs
            return target_start_probabilities(features_df, p_learn, target_gw=issue, decay=_BUNDLE_START_DECAY)

        p_learn, coeffs = _fit_and_predict_avail_start(
            self._raw_history,
            features_df,
            unavail_hist,
            unavail_now,
            cov_cols=FULL_AVAIL_COVS,
            filter_unavail_train=True,
        )
        self.last_coeffs = coeffs
        decay = 0.85 if self._mode == "l1_avail_hdecay85" else _BUNDLE_START_DECAY
        p_champ_h = (
            _avail_masked_champ_p_start(
                features_df, self._players_snap, self._fixtures_snap, self._raw_history, unavail_hist
            )
            if self._mode == "l1_avail_mass_h"
            else None
        )
        return _target_avail_mass_preserved(
            features_df,
            p_learn,
            target_gw=issue,
            decay=decay,
            unavail_now=unavail_now,
            p_champ_override=p_champ_h,
        )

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


def _save_pred(arm: str, gw: int, horizon: int, players: pd.DataFrame, market: pd.DataFrame, pred: pd.DataFrame) -> None:
    wide = gate._wide_from_long(market, pred, range(gw, gw + horizon))
    long = gate._normalize_pred_for_minutes_eval(pred, players)
    name = f"gw{gw:02d}.parquet"
    for kind, frame in (("wide", wide), ("long", long)):
        path = WORK / f"{kind}_{arm}" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(path, index=False)


def _changed_counts_local(arm: str) -> tuple[int, int, int]:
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


def _evaluate_cohort_local(perfs: pd.DataFrame, arm: str) -> list[dict[str, Any]]:
    from commands.evaluate_minutes import build_minutes_evaluation_frame, compute_minutes_metrics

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

    # GW10 exact parity check for _AvailLearnedStartGlmModel(mode="baseline")
    proto_parity_diff = 0.0
    if gw == 10:
        m_ref = GlmDefL10SupK8Model()
        m_ref.fit(history)
        p_ref = m_ref.predict(features_base, horizon)
        m_proto = _AvailLearnedStartGlmModel(
            mode="baseline", players=players, fixtures=fixtures, availability=availability
        )
        m_proto.fit(history)
        p_proto = m_proto.predict(features_base, horizon)
        proto_parity_diff = float((p_proto["projected_minutes"] - p_ref["projected_minutes"]).abs().max())
        assert proto_parity_diff < 1e-9, f"GW10 proto baseline parity failed: {proto_parity_diff}"

    # Baseline shield arm
    shield_map = shield.build_frozen_internal_minutes_baseline(
        players, fixtures, history, gw, horizon,
        native_mins_map=native_base, seed_perfs=seed_perfs, seed_players=seed_players,
        reference_date=reference, availability_history=availability,
    )
    m_base = GlmDefL10SupK8Model()
    m_base.fit(history)
    _save_pred(BASE, gw, horizon, players, market, m_base.predict(fb.attach_external_xmins(features_base, shield_map), horizon))

    # Candidate Layer 1 arms (2-pass: native -> rebuild SP_Soft_Shield_M1 -> predict)
    coeffs_out: dict[str, dict[str, float]] = {}
    for arm in ARMS[1:]:
        m_nat = _AvailLearnedStartGlmModel(
            mode=arm, players=players, fixtures=fixtures, availability=availability
        )
        m_nat.fit(history)
        mod_native = s1._native_mins_map(m_nat.predict(features_base, horizon))
        if gw in (20, 38) and arm in ("l1_healthy_frac", "l1_unavail_lags"):
            coeffs_out[arm] = m_nat.last_coeffs
        arm_shield = shield.build_frozen_internal_minutes_baseline(
            players, fixtures, history, gw, horizon,
            native_mins_map=mod_native, seed_perfs=seed_perfs, seed_players=seed_players,
            reference_date=reference, availability_history=availability,
        )
        m_fin = _AvailLearnedStartGlmModel(
            mode=arm, players=players, fixtures=fixtures, availability=availability
        )
        m_fin.fit(history)
        pred_fin = m_fin.predict(fb.attach_external_xmins(features_base, arm_shield), horizon)
        _save_pred(arm, gw, horizon, players, market, pred_fin)

    cohort_pids = s1._returning_cohort_pids(players, history, seed_perfs, seed_players, availability, gw)
    (cached / "cohort_pids.json").write_text(json.dumps(sorted(cohort_pids)), encoding="utf-8")
    return {"gw": gw, "proto_parity_diff": proto_parity_diff, "coeffs": coeffs_out}


def main() -> None:
    gate.assert_historical_eval_season(SEASON, purpose="dev")
    THIS_DIR.mkdir(parents=True, exist_ok=True)
    if (WORK / "layer1_cache").exists():
        raise FileExistsError(f"Remove existing scratch dir first: {CACHE}")

    print("serial-safe max_concurrent_runs=1, max_workers=4", flush=True)
    manifest, seed = forecast.stage_s1_inputs(WORK)
    origins = manifest["origins"]
    assert len(origins) == 38

    saved_coeffs: dict[str, dict[str, dict[str, float]]] = {}
    with ProcessPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(prepare_deadline, origin, str(seed)) for origin in origins]
        for fut in futs:
            res = fut.result()
            if res["coeffs"]:
                saved_coeffs[f"GW{res['gw']:02d}"] = res["coeffs"]
            print(f"Prepared GW{res['gw']:02d} (proto_parity={res['proto_parity_diff']:.2e})", flush=True)

    (THIS_DIR / "l1_avail_coeffs.json").write_text(json.dumps(saved_coeffs, indent=2) + "\n", encoding="utf-8")

    perfs = pd.read_parquet(ROOT / f"data/archive/{SEASON}/processed/player_performances.parquet")
    stage1_rows: list[dict[str, Any]] = []
    cohort_rows: list[dict[str, Any]] = []
    for arm in ARMS:
        metrics = gate.evaluate_stage1(SEASON, arm, cache_root=CACHE)
        t05_chg, t0_chg, t0_xp_chg = _changed_counts_local(arm)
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
        c_slice = _evaluate_cohort_local(perfs, arm)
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

    pd.DataFrame(stage1_rows).to_csv(THIS_DIR / "l1_avail_stage1_summary.csv", index=False)
    pd.DataFrame(cohort_rows).to_csv(THIS_DIR / "l1_avail_returning_cohort.csv", index=False)

    # Gate 4 assertion
    base_row = stage1_rows[0]
    for k, v in s1.GATE4_REF.items():
        diff = abs(float(base_row[k]) - v)
        assert diff <= 1e-4, f"Gate 4 parity failed for {k}: {base_row[k]} vs {v}"
    print("GATE4_PARITY_PASS", flush=True)


if __name__ == "__main__":
    main()

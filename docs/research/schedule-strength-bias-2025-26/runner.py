"""Causal 2025-26 (S-1) schedule-strength bias diagnostic on bundle_310_all3.

Runs strictly outside ``models/`` on ``2025-26`` (``S-1`` Development, seeded from
``2024-25``) with zero ``S-2`` (``2024-25``) evaluation looks and zero ``2026-27``
touches, honoring Candidate Ledger Row 51's Dead Lever lock against multiplicative
ratio-deflation of past player attack rates.

Measures:
1. Joint Ridge Poisson GLM Schedule-Adjusted Club Ratings (causal ``< gw`` and
   full-season oracle diagnostic lens).
2. Player quartile signed-bias spread (``Q1_easiest_past`` minus ``Q4_hardest_past``)
   across ``GW6-18`` and ``GW19-38`` on both ``appeared`` and ``all`` pools.
3. Explicit schedule-flip slice (``easy_past -> hard_next`` vs ``hard_past -> easy_next``).
4. Club Rating layer out-of-sample ``xg_for`` comparison: Raw Matchup Share vs
   Causal Schedule-Adjusted Club Rating GLM.
5. Strictly causal, non-locked baseline checks:
   - Check A (``club_rating_matchup_swap``): swap raw Matchup Share opponent deltas
     for causal Schedule-Adjusted Club Rating opponent deltas.
   - Check B (``additive_residual_debias``): subtract causal Matchup-Share-consistent
     additive past opponent deltas from player history before shrinkage.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import json
import math
import os
from pathlib import Path
import sys
from typing import Any

if __name__ == "__main__":
    for _env_var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ.setdefault(_env_var, "1")

import numpy as np
import pandas as pd
from scipy import optimize, stats

ROOT: Path = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtesting.walkforward import load_gameweek_deadlines  # noqa: E402
from features.builder import (  # noqa: E402
    build_features,
    completed_performance_rows,
    history_before_target,
)
from features.matchup_share import (  # noqa: E402
    EPS as _MS_EPS,
    MATCHUP_SHARE_K,
    MATCHUP_SHRINK_ATT,
    MATCHUP_SHRINK_DEF,
    POSITION_DEFAULT_XA_SHARE,
    POSITION_DEFAULT_XG_SHARE,
    POSITION_PRIOR_WEIGHT,
    _blended_rate,
    _club_fixture_xa,
    _club_fixture_xg,
    _ensure_club_id,
    _player_contrib,
    _share_maps,
)
from models import get_model  # noqa: E402

OUT_DIR: Path = Path(__file__).resolve().parent
S1_DATA_DIR: Path = ROOT / "data/archive/2025-26/processed"
S1_SEED_DIR: Path = ROOT / "data/archive/2024-25/processed"

_JOIN_KEYS: list[str] = ["player_id", "fixture_id", "gameweek_id"]
_POS_GOAL_POINTS: dict[int, float] = {1: 10.0, 2: 6.0, 3: 5.0, 4: 4.0}
_POS_CS_POINTS: dict[int, float] = {1: 4.0, 2: 4.0, 3: 1.0, 4: 0.0}
_DEFAULT_LEAGUE_XG: float = 1.35
_RATE_DECAY: float = 0.95
_RATE_PRIOR_K: float = 360.0
_DEF_XG_PRIOR_K: float = 2400.0
_MIN_PRIOR_MINUTES: float = 180.0
_HARD_FDR_THRESHOLD: float = 4.0
_HARD_FDR_RELAX: float = 0.15
_ALPHA_SIG: float = 0.05


def _num_series(df: pd.DataFrame, col: str, default: float = 0.0) -> pd.Series:
    if col not in df.columns:
        return pd.Series(default, index=df.index, dtype=float)
    return pd.to_numeric(df[col], errors="coerce").fillna(default).astype(float)


def _gw_clustered_one_sided_p(
    deltas: np.ndarray,
    gameweeks: np.ndarray,
    *,
    alternative: str,
) -> tuple[float, float, int]:
    """Return ``(gw_mean, p_value, n_gws)`` clustering per-row deltas by gameweek."""
    frame = pd.DataFrame({"delta": deltas, "gw": gameweeks}).dropna()
    if frame.empty:
        return 0.0, 1.0, 0
    gw_means = frame.groupby("gw")["delta"].mean().to_numpy(dtype=float)
    n_gws = len(gw_means)
    if n_gws == 0:
        return 0.0, 1.0, 0
    mean_val = float(np.mean(gw_means))
    if n_gws < 2:
        return mean_val, 1.0, n_gws
    sd = float(np.std(gw_means, ddof=1))
    if sd <= 1e-12:
        if (alternative == "less" and mean_val < 0.0) or (alternative == "greater" and mean_val > 0.0):
            return mean_val, 0.0, n_gws
        return mean_val, 1.0, n_gws
    t_stat = mean_val / (sd / math.sqrt(n_gws))
    p_val = float(stats.t.cdf(t_stat, df=n_gws - 1) if alternative == "less" else stats.t.sf(t_stat, df=n_gws - 1))
    return mean_val, p_val, n_gws


def _paired_gw_diff_test(
    df: pd.DataFrame,
    group_col: str,
    group_hi: str,
    group_lo: str,
    metric_col: str,
) -> dict[str, float]:
    """Compute pooled means, paired GW mean spread ``hi - lo``, and one-sided ``p`` (``H1: hi > lo``)."""
    sub_hi = df[df[group_col] == group_hi]
    sub_lo = df[df[group_col] == group_lo]
    n_hi = int(len(sub_hi))
    n_lo = int(len(sub_lo))
    hi_mean = float(sub_hi[metric_col].mean()) if n_hi > 0 else float("nan")
    lo_mean = float(sub_lo[metric_col].mean()) if n_lo > 0 else float("nan")
    gw_hi = sub_hi.groupby("gameweek_id")[metric_col].mean()
    gw_lo = sub_lo.groupby("gameweek_id")[metric_col].mean()
    common_gws = gw_hi.index.intersection(gw_lo.index)
    if len(common_gws) == 0:
        return {
            "hi_mean": hi_mean,
            "lo_mean": lo_mean,
            "spread": hi_mean - lo_mean if (n_hi > 0 and n_lo > 0) else float("nan"),
            "gw_paired_spread": float("nan"),
            "p_value": 1.0,
            "n_gws": 0,
            "n_hi": n_hi,
            "n_lo": n_lo,
        }
    diffs = (gw_hi.loc[common_gws] - gw_lo.loc[common_gws]).to_numpy(dtype=float)
    gw_spread = float(np.mean(diffs))
    n_gws = len(diffs)
    if n_gws < 2:
        p_val = 1.0
    else:
        sd = float(np.std(diffs, ddof=1))
        if sd <= 1e-12:
            p_val = 0.0 if gw_spread > 0.0 else 1.0
        else:
            t_stat = gw_spread / (sd / math.sqrt(n_gws))
            p_val = float(stats.t.sf(t_stat, df=n_gws - 1))
    return {
        "hi_mean": hi_mean,
        "lo_mean": lo_mean,
        "spread": hi_mean - lo_mean,
        "gw_paired_spread": gw_spread,
        "p_value": p_val,
        "n_gws": n_gws,
        "n_hi": n_hi,
        "n_lo": n_lo,
    }


def _poisson_deviance(y: np.ndarray, mu: np.ndarray) -> np.ndarray:
    """Elementwise Poisson deviance ``2 * (y * log(y / mu) - (y - mu))``."""
    mu_safe = np.clip(mu, 1e-9, None)
    y_safe = np.clip(y, 0.0, None)
    term = np.where(y_safe > 0.0, y_safe * np.log(np.where(y_safe > 0.0, y_safe, 1.0) / mu_safe), 0.0)
    return 2.0 * (term - (y_safe - mu_safe))


def build_club_fixture_table(perf_df: pd.DataFrame, fixtures_df: pd.DataFrame) -> pd.DataFrame:
    """Build completed club-fixture table with symmetric opponent xG links."""
    if perf_df.empty or fixtures_df.empty:
        return pd.DataFrame(
            columns=[
                "fixture_id",
                "gameweek_id",
                "club_id",
                "opponent_id",
                "is_home",
                "xg_for",
                "xg_against",
                "raw_xgc_max60",
            ]
        )
    completed_perf = completed_performance_rows(perf_df, fixtures_df)
    hist_ctx = _ensure_club_id(completed_perf, fixtures_df)
    if hist_ctx.empty or "club_id" not in hist_ctx.columns:
        return pd.DataFrame()
    hist_ctx = hist_ctx.dropna(subset=["club_id"]).copy()
    hist_ctx["club_id"] = hist_ctx["club_id"].astype(int)
    club_xg = _club_fixture_xg(hist_ctx)
    if club_xg.empty:
        return pd.DataFrame()
    club_xg = club_xg.rename(
        columns={
            "was_home": "is_home",
            "expected_goals": "xg_for",
            "expected_goals_conceded": "raw_xgc_max60",
        }
    )
    fix_sub = fixtures_df[["id", "home_club_id", "away_club_id"]].drop_duplicates("id").rename(
        columns={"id": "fixture_id"}
    )
    merged = club_xg.merge(fix_sub, on="fixture_id", how="left")
    merged["is_home"] = merged["is_home"].astype(bool)
    merged["opponent_id"] = np.where(
        merged["is_home"],
        pd.to_numeric(merged["away_club_id"], errors="coerce"),
        pd.to_numeric(merged["home_club_id"], errors="coerce"),
    )
    merged = merged.dropna(subset=["opponent_id"]).copy()
    merged["club_id"] = merged["club_id"].astype(int)
    merged["opponent_id"] = merged["opponent_id"].astype(int)
    merged["gameweek_id"] = pd.to_numeric(merged["gameweek_id"], errors="coerce").astype(int)

    opp_xg = merged[["fixture_id", "club_id", "xg_for"]].rename(
        columns={"club_id": "opponent_id", "xg_for": "opp_xg_for"}
    )
    merged = merged.merge(opp_xg, on=["fixture_id", "opponent_id"], how="left")
    merged["xg_against"] = merged["opp_xg_for"].fillna(merged["raw_xgc_max60"]).astype(float)
    cols = [
        "fixture_id",
        "gameweek_id",
        "club_id",
        "opponent_id",
        "is_home",
        "xg_for",
        "xg_against",
        "raw_xgc_max60",
    ]
    return merged[cols].sort_values(["gameweek_id", "fixture_id", "club_id"], kind="stable").reset_index(drop=True)


def fit_schedule_adjusted_club_ratings(
    club_fx_df: pd.DataFrame,
    *,
    l2_reg: float = 15.0,
) -> dict[str, Any]:
    """Fit Ridge Poisson GLM ``log(mu) = b0 + att[club] + def[opp] + b_home * is_home`` on ``xg_for``."""
    if club_fx_df.empty:
        return {
            "intercept": math.log(_DEFAULT_LEAGUE_XG),
            "home_beta": 0.0,
            "att": {},
            "def_": {},
            "league_mean_xg": _DEFAULT_LEAGUE_XG,
            "n_fixtures": 0,
        }

    y = pd.to_numeric(club_fx_df["xg_for"], errors="coerce").fillna(0.0).clip(lower=0.0).to_numpy(dtype=float)
    mean_xg = float(np.mean(y)) if len(y) > 0 else _DEFAULT_LEAGUE_XG
    mean_xg = mean_xg if (math.isfinite(mean_xg) and mean_xg > 1e-6) else _DEFAULT_LEAGUE_XG
    n_fixtures = int(club_fx_df["fixture_id"].nunique()) if "fixture_id" in club_fx_df.columns else len(club_fx_df) // 2

    if n_fixtures < 2 or len(club_fx_df) < 4 or float(np.sum(y)) <= 0.0:
        return {
            "intercept": math.log(mean_xg),
            "home_beta": 0.0,
            "att": {},
            "def_": {},
            "league_mean_xg": mean_xg,
            "n_fixtures": n_fixtures,
        }

    clubs = sorted(set(club_fx_df["club_id"].astype(int)).union(set(club_fx_df["opponent_id"].astype(int))))
    club_to_idx = {cid: idx for idx, cid in enumerate(clubs)}
    c_idx = club_fx_df["club_id"].astype(int).map(club_to_idx).to_numpy(dtype=int)
    o_idx = club_fx_df["opponent_id"].astype(int).map(club_to_idx).to_numpy(dtype=int)
    is_home = club_fx_df["is_home"].astype(bool).to_numpy(dtype=float)
    n_clubs = len(clubs)

    def _obj_and_grad(theta: np.ndarray) -> tuple[float, np.ndarray]:
        b0 = float(theta[0])
        b_home = float(theta[1])
        att_v = theta[2 : 2 + n_clubs]
        def_v = theta[2 + n_clubs :]
        eta = np.clip(b0 + b_home * is_home + att_v[c_idx] + def_v[o_idx], -10.0, 4.0)
        mu = np.exp(eta)
        diff = mu - y
        loss = float(np.sum(mu - y * eta) + 0.5 * l2_reg * (np.sum(att_v * att_v) + np.sum(def_v * def_v)))
        g_b0 = float(np.sum(diff))
        g_home = float(np.sum(diff * is_home))
        g_att = np.bincount(c_idx, weights=diff, minlength=n_clubs).astype(float) + l2_reg * att_v
        g_def = np.bincount(o_idx, weights=diff, minlength=n_clubs).astype(float) + l2_reg * def_v
        grad = np.concatenate(([g_b0, g_home], g_att, g_def))
        return loss, grad

    theta0 = np.zeros(2 + 2 * n_clubs, dtype=float)
    theta0[0] = math.log(mean_xg)
    res = optimize.minimize(_obj_and_grad, theta0, method="L-BFGS-B", jac=True)
    theta_hat = res.x
    b0_raw = float(theta_hat[0])
    b_home_hat = float(theta_hat[1])
    att_raw = theta_hat[2 : 2 + n_clubs]
    def_raw = theta_hat[2 + n_clubs :]

    att_mean = float(np.mean(att_raw))
    def_mean = float(np.mean(def_raw))
    att_centered = att_raw - att_mean
    def_centered = def_raw - def_mean
    b0_hat = b0_raw + att_mean + def_mean

    return {
        "intercept": float(b0_hat),
        "home_beta": float(b_home_hat),
        "att": {cid: float(att_centered[idx]) for idx, cid in enumerate(clubs)},
        "def_": {cid: float(def_centered[idx]) for idx, cid in enumerate(clubs)},
        "league_mean_xg": mean_xg,
        "n_fixtures": n_fixtures,
    }


def expected_club_rates(
    ratings: dict[str, Any],
    club_id: int,
    opponent_id: int,
    is_home: bool,
) -> tuple[float, float, float, float]:
    """Return ``(pred_own_xg, adj_opp_xgc, adj_opp_xg, league_mean_xg)`` for a fixture."""
    b0 = float(ratings["intercept"])
    b_home = float(ratings["home_beta"])
    att_map: dict[int, float] = ratings["att"]
    def_map: dict[int, float] = ratings["def_"]
    league = float(ratings["league_mean_xg"])
    own_att = att_map.get(int(club_id), 0.0)
    opp_def = def_map.get(int(opponent_id), 0.0)
    opp_att = att_map.get(int(opponent_id), 0.0)
    pred_own_xg = float(math.exp(max(-10.0, min(4.0, b0 + own_att + opp_def + (b_home if is_home else 0.0)))))
    adj_opp_xgc = float(math.exp(max(-10.0, min(4.0, b0 + opp_def + (b_home if is_home else 0.0)))))
    adj_opp_xg = float(math.exp(max(-10.0, min(4.0, b0 + opp_att + (b_home if not is_home else 0.0)))))
    return pred_own_xg, adj_opp_xgc, adj_opp_xg, league


def _compute_raw_matchup_context(
    df_feat: pd.DataFrame,
    hist_before: pd.DataFrame,
    fixtures_df: pd.DataFrame,
    cutoff_gw: int,
) -> pd.DataFrame:
    """Reproduce exact pre-cutoff Matchup Share opponent/own club rates and shares."""
    base_cols = [
        "player_id",
        "fixture_id",
        "gameweek_id",
        "raw_opp_xg",
        "raw_opp_xgc",
        "raw_league_xg",
        "raw_league_xgc",
        "own_raw_xg",
        "own_raw_xgc",
        "share_xg",
        "share_xa",
        "matchup_applied",
    ]
    out_rows: list[dict[str, Any]] = []
    if df_feat.empty:
        return pd.DataFrame(columns=base_cols)

    hist = _ensure_club_id(hist_before, fixtures_df)
    hist = hist[hist["gameweek_id"] < cutoff_gw] if not hist.empty else hist
    has_clubs = (not hist.empty) and ("club_id" in hist.columns) and (not hist["club_id"].isna().all())
    club_xg = pd.DataFrame()
    if has_clubs:
        hist = hist.dropna(subset=["club_id"]).copy()
        hist["club_id"] = hist["club_id"].astype(int)
        club_xg = _club_fixture_xg(hist)

    if club_xg.empty or float(club_xg["expected_goals"].sum()) <= 0.0:
        for row in df_feat.itertuples(index=False):
            out_rows.append(
                {
                    "player_id": int(row.player_id),
                    "fixture_id": int(row.fixture_id),
                    "gameweek_id": int(row.gameweek_id),
                    "raw_opp_xg": float("nan"),
                    "raw_opp_xgc": float("nan"),
                    "raw_league_xg": float("nan"),
                    "raw_league_xgc": float("nan"),
                    "own_raw_xg": float("nan"),
                    "own_raw_xgc": float("nan"),
                    "share_xg": float("nan"),
                    "share_xa": float("nan"),
                    "matchup_applied": False,
                }
            )
        return pd.DataFrame(out_rows)

    club_xa = _club_fixture_xa(hist)
    player_contrib = _player_contrib(hist)
    league_xg = float(club_xg["expected_goals"].mean())
    league_xgc = float(club_xg["expected_goals_conceded"].mean())
    by_club = {int(cid): grp for cid, grp in club_xg.groupby("club_id")}
    club_xg_tot = club_xg.groupby("club_id")["expected_goals"].sum().to_dict()
    club_xa_tot = club_xa.groupby("club_id")["expected_assists"].sum().to_dict()

    player_positions: dict[int, int] = {}
    for pid, pos in zip(df_feat["player_id"], df_feat["position_id"], strict=False):
        if pd.notna(pid) and pd.notna(pos):
            player_positions[int(pid)] = int(pos)
    share_xg_map, share_xa_map = _share_maps(
        player_contrib, club_xg, club_xa, player_positions=player_positions
    )

    cache: dict[tuple[int, bool], tuple[float, float]] = {}

    def _rates(cid: int, home_flag: bool) -> tuple[float, float]:
        ck = (cid, home_flag)
        if ck not in cache:
            sub = by_club.get(int(cid), pd.DataFrame())
            xg_r = _blended_rate(
                sub, value_col="expected_goals", is_home=home_flag, k=MATCHUP_SHARE_K, league_avg=league_xg
            )
            xgc_r = _blended_rate(
                sub,
                value_col="expected_goals_conceded",
                is_home=home_flag,
                k=MATCHUP_SHARE_K,
                league_avg=league_xgc,
            )
            cache[ck] = (max(xg_r, _MS_EPS), max(xgc_r, _MS_EPS))
        return cache[ck]

    for row in df_feat.itertuples(index=False):
        pid = int(row.player_id)
        cid = int(getattr(row, "club_id", 0) or 0)
        opp_id = int(getattr(row, "opponent_id", 0) or 0)
        is_home = bool(getattr(row, "is_home", False))
        pos_id = int(getattr(row, "position_id", 3) or 3)
        if opp_id <= 0 or cid <= 0:
            out_rows.append(
                {
                    "player_id": pid,
                    "fixture_id": int(row.fixture_id),
                    "gameweek_id": int(row.gameweek_id),
                    "raw_opp_xg": float("nan"),
                    "raw_opp_xgc": float("nan"),
                    "raw_league_xg": league_xg,
                    "raw_league_xgc": league_xgc,
                    "own_raw_xg": float("nan"),
                    "own_raw_xgc": float("nan"),
                    "share_xg": float("nan"),
                    "share_xa": float("nan"),
                    "matchup_applied": False,
                }
            )
            continue

        own_xg, own_xgc = _rates(cid, is_home)
        opp_xg, opp_xgc = _rates(opp_id, not is_home)
        cx = float(club_xg_tot.get(cid, 0.0))
        ca = float(club_xa_tot.get(cid, 0.0))
        prior_xg = POSITION_DEFAULT_XG_SHARE.get(pos_id, 0.14)
        prior_xa = POSITION_DEFAULT_XA_SHARE.get(pos_id, 0.14)
        denom_x = cx + POSITION_PRIOR_WEIGHT
        denom_a = ca + POSITION_PRIOR_WEIGHT
        default_xg = (POSITION_PRIOR_WEIGHT * prior_xg) / denom_x if denom_x > _MS_EPS else prior_xg
        default_xa = (POSITION_PRIOR_WEIGHT * prior_xa) / denom_a if denom_a > _MS_EPS else prior_xa
        out_rows.append(
            {
                "player_id": pid,
                "fixture_id": int(row.fixture_id),
                "gameweek_id": int(row.gameweek_id),
                "raw_opp_xg": opp_xg,
                "raw_opp_xgc": opp_xgc,
                "raw_league_xg": league_xg,
                "raw_league_xgc": league_xgc,
                "own_raw_xg": own_xg,
                "own_raw_xgc": own_xgc,
                "share_xg": share_xg_map.get((pid, cid), default_xg),
                "share_xa": share_xa_map.get((pid, cid), default_xa),
                "matchup_applied": True,
            }
        )
    return pd.DataFrame(out_rows)


def join_causal_forecasts_with_actuals(
    pred_df: pd.DataFrame,
    perf_df: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Join pre-deadline ``bundle_310_all3`` forecasts with settled outcomes."""
    if pred_df.duplicated(_JOIN_KEYS).any():
        raise ValueError("Duplicate (player_id, fixture_id, gameweek_id) keys in causal forecasts")
    if perf_df.duplicated(_JOIN_KEYS).any():
        raise ValueError("Duplicate (player_id, fixture_id, gameweek_id) keys in player_performances")

    df = pred_df[pred_df["fixture_id"] >= 0].copy()
    perf_cols = {
        "minutes": "actual_minutes",
        "goals_scored": "actual_goals",
        "assists": "actual_assists",
        "clean_sheets": "actual_clean_sheets",
        "goals_conceded": "actual_goals_conceded",
        "expected_goals": "actual_xg",
        "expected_assists": "actual_xa",
        "expected_goals_conceded": "actual_xgc",
    }
    avail = [c for c in [*_JOIN_KEYS, *perf_cols.keys()] if c in perf_df.columns]
    perf_sub = perf_df[avail].rename(columns=perf_cols)
    joined = df.merge(perf_sub, on=_JOIN_KEYS, how="left", validate="one_to_one")

    for target_col in (
        "actual_minutes",
        "actual_goals",
        "actual_assists",
        "actual_clean_sheets",
        "actual_goals_conceded",
        "actual_xg",
        "actual_xa",
        "actual_xgc",
    ):
        joined[target_col] = _num_series(joined, target_col, 0.0)

    pos_int = _num_series(joined, "position_id", 3.0).astype(int)
    goal_pts = pos_int.map(_POS_GOAL_POINTS).fillna(5.0).to_numpy(dtype=float)
    cs_pts = pos_int.map(_POS_CS_POINTS).fillna(0.0).to_numpy(dtype=float)
    joined["pos_goal_pts"] = goal_pts
    joined["pos_cs_pts"] = cs_pts
    joined["forecast_goals"] = _num_series(joined, "xp_goals").to_numpy(dtype=float) / goal_pts
    joined["forecast_assists"] = _num_series(joined, "xp_assists").to_numpy(dtype=float) / 3.0
    joined["forecast_cs_prob"] = np.where(
        pos_int.isin([1, 2]),
        _num_series(joined, "xp_clean_sheet").to_numpy(dtype=float) / 4.0,
        0.0,
    )
    act_mins = joined["actual_minutes"].to_numpy(dtype=float)
    act_xgc = joined["actual_xgc"].to_numpy(dtype=float)
    act_gc = joined["actual_goals_conceded"].to_numpy(dtype=float)
    joined["actual_cs_twin"] = (act_mins >= 60.0).astype(float) * np.exp(-np.clip(act_xgc, 0.0, None))
    joined["actual_xp_cs_twin"] = cs_pts * joined["actual_cs_twin"].to_numpy(dtype=float)
    joined["actual_xp_conceded"] = np.where(
        pos_int.isin([1, 2]) & (act_mins > 0.0),
        -np.floor(np.clip(act_gc, 0.0, None) / 2.0),
        0.0,
    )

    pred_keys = joined.set_index(_JOIN_KEYS).index
    played_perf = perf_df[_num_series(perf_df, "minutes") > 0.0]
    unmatched = played_perf[~played_perf.set_index(_JOIN_KEYS).index.isin(pred_keys)]
    coverage_stats = {
        "total_pred_fixtures": int(len(joined)),
        "total_played_perf_rows": int(len(played_perf)),
        "matched_played_rows": int(len(played_perf) - len(unmatched)),
        "unmatched_played_rows": int(len(unmatched)),
        "played_coverage_pct": float(
            100.0 * (len(played_perf) - len(unmatched)) / max(1, len(played_perf))
        ),
    }
    return joined, coverage_stats


def build_s1_champion_fixture_panel(
    data_dir: Path = S1_DATA_DIR,
    seed_dir: Path = S1_SEED_DIR,
    *,
    start_gw: int = 1,
    end_gw: int = 38,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Run causal pre-deadline ``bundle_310_all3`` predictions across ``S-1`` fixtures."""
    df_perf = pd.read_parquet(data_dir / "player_performances.parquet")
    df_fixtures = pd.read_parquet(data_dir / "fixtures.parquet")
    df_players = pd.read_parquet(data_dir / "players.parquet")
    deadlines = load_gameweek_deadlines(data_dir)
    name_col = "web_name" if "web_name" in df_players.columns else "id"
    name_map = df_players.set_index("id")[name_col].astype(str).to_dict()

    model = get_model("bundle_310_all3")
    pred_chunks: list[pd.DataFrame] = []
    feat_keep = [
        "player_id",
        "fixture_id",
        "gameweek_id",
        "position_id",
        "club_id",
        "opponent_id",
        "is_home",
        "now_cost",
        "difficulty",
        "per90_xg",
        "per90_xa",
        "per90_goals_conceded",
    ]
    for gw in range(start_gw, end_gw + 1):
        deadline = deadlines.get(gw)
        df_feat = build_features(
            data_dir,
            gw,
            horizon=1,
            seed_processed_dir=seed_dir,
            use_archive_seed=False,
            as_of_gw=gw,
            history_before_gw=gw,
            target_deadline=deadline,
            minutes_prior_source="seed_state",
            apply_matchup_share=True,
        )
        df_feat["native_rules_version"] = "2025-26"
        df_feat.attrs["issue_gameweek"] = gw
        hist_before = history_before_target(df_perf, gw, deadline, require_kickoff_time=False)
        hist_before = completed_performance_rows(hist_before, df_fixtures)
        model.fit(hist_before)
        raw_pred = model.predict(df_feat, 1)

        ms_ctx = _compute_raw_matchup_context(
            df_feat[df_feat["fixture_id"] >= 0],
            hist_before,
            df_fixtures,
            gw,
        )

        merged = raw_pred[raw_pred["fixture_id"] >= 0].merge(
            df_feat[df_feat["fixture_id"] >= 0][feat_keep].drop_duplicates(_JOIN_KEYS),
            on=_JOIN_KEYS,
            how="left",
            validate="one_to_one",
        )
        merged = merged.merge(ms_ctx, on=_JOIN_KEYS, how="left", validate="one_to_one")
        merged["player_name"] = merged["player_id"].map(name_map).fillna(merged["player_id"].astype(str))
        pred_chunks.append(merged)
        if gw == start_gw or gw % 5 == 0 or gw == end_gw:
            print(f"[S-1 bundle_310_all3] GW{gw}/{end_gw} ready", flush=True)

    return pd.concat(pred_chunks, ignore_index=True), df_perf, df_fixtures


def attach_past_and_next_sos(
    joined_df: pd.DataFrame,
    perf_df: pd.DataFrame,
    fixtures_df: pd.DataFrame,
    *,
    l2_reg: float = 15.0,
    decay: float = _RATE_DECAY,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[int, dict[str, Any]]]:
    """Attach Causal and Oracle Schedule-Adjusted SOS covariates and build Club Rating eval panel."""
    out = joined_df.copy()
    club_fx = build_club_fixture_table(perf_df, fixtures_df)
    oracle_ratings = fit_schedule_adjusted_club_ratings(club_fx, l2_reg=l2_reg)

    gws = sorted(out["gameweek_id"].dropna().astype(int).unique().tolist())
    causal_ratings_by_gw: dict[int, dict[str, Any]] = {}
    for gw in gws:
        sub_fx = club_fx[club_fx["gameweek_id"] < gw]
        causal_ratings_by_gw[gw] = fit_schedule_adjusted_club_ratings(sub_fx, l2_reg=l2_reg)

    perf_ctx = _ensure_club_id(completed_performance_rows(perf_df, fixtures_df), fixtures_df)
    perf_ctx = perf_ctx.dropna(subset=["player_id", "gameweek_id", "opponent_club_id"]).copy()
    perf_ctx["player_id"] = perf_ctx["player_id"].astype(int)
    perf_ctx["gameweek_id"] = perf_ctx["gameweek_id"].astype(int)
    perf_ctx["opponent_club_id"] = perf_ctx["opponent_club_id"].astype(int)
    perf_ctx["minutes"] = _num_series(perf_ctx, "minutes")
    perf_ctx["was_home"] = perf_ctx["was_home"].astype(bool)
    played_hist = perf_ctx[perf_ctx["minutes"] > 0.0].copy()
    hist_by_player: dict[int, pd.DataFrame] = {
        int(pid): grp.sort_values("gameweek_id", kind="stable")
        for pid, grp in played_hist.groupby("player_id")
    }

    def _opp_att_def_mult(ratings: dict[str, Any], opp_id: int, attacker_is_home: bool) -> tuple[float, float]:
        b_home = float(ratings["home_beta"])
        def_log = ratings["def_"].get(int(opp_id), 0.0) + (b_home if attacker_is_home else 0.0)
        att_log = ratings["att"].get(int(opp_id), 0.0) + (b_home if not attacker_is_home else 0.0)
        return math.exp(def_log), math.exp(att_log)

    past_att_causal = np.full(len(out), np.nan, dtype=float)
    past_def_causal = np.full(len(out), np.nan, dtype=float)
    past_att_oracle = np.full(len(out), np.nan, dtype=float)
    past_def_oracle = np.full(len(out), np.nan, dtype=float)
    next_att_causal = np.full(len(out), 1.0, dtype=float)
    next_def_causal = np.full(len(out), 1.0, dtype=float)
    next_att_oracle = np.full(len(out), 1.0, dtype=float)
    next_def_oracle = np.full(len(out), 1.0, dtype=float)
    prior_mins_arr = np.zeros(len(out), dtype=float)
    adj_opp_xgc_arr = np.full(len(out), _DEFAULT_LEAGUE_XG, dtype=float)
    adj_opp_xg_arr = np.full(len(out), _DEFAULT_LEAGUE_XG, dtype=float)
    adj_league_arr = np.full(len(out), _DEFAULT_LEAGUE_XG, dtype=float)
    adj_own_xg_arr = np.full(len(out), _DEFAULT_LEAGUE_XG, dtype=float)

    for idx, row in enumerate(out.itertuples(index=False)):
        pid = int(row.player_id)
        gw = int(row.gameweek_id)
        cid = int(getattr(row, "club_id", 0) or 0)
        opp_id = int(getattr(row, "opponent_id", 0) or 0)
        is_home = bool(getattr(row, "is_home", False))
        c_rat = causal_ratings_by_gw[gw]

        if opp_id > 0:
            nxt_att_c, nxt_def_c = _opp_att_def_mult(c_rat, opp_id, is_home)
            nxt_att_o, nxt_def_o = _opp_att_def_mult(oracle_ratings, opp_id, is_home)
            next_att_causal[idx] = nxt_att_c
            next_def_causal[idx] = nxt_def_c
            next_att_oracle[idx] = nxt_att_o
            next_def_oracle[idx] = nxt_def_o
            own_xg_a, opp_xgc_a, opp_xg_a, lg_a = expected_club_rates(c_rat, cid, opp_id, is_home)
            adj_own_xg_arr[idx] = own_xg_a
            adj_opp_xgc_arr[idx] = opp_xgc_a
            adj_opp_xg_arr[idx] = opp_xg_a
            adj_league_arr[idx] = lg_a

        p_hist = hist_by_player.get(pid)
        if p_hist is None or p_hist.empty:
            continue
        prior = p_hist[p_hist["gameweek_id"] < gw]
        if prior.empty:
            continue
        p_mins = prior["minutes"].to_numpy(dtype=float)
        prior_mins_arr[idx] = float(np.sum(p_mins))
        p_gws = prior["gameweek_id"].to_numpy(dtype=float)
        latest_gw = float(np.max(p_gws))
        weights = p_mins * (decay ** (latest_gw - p_gws))
        w_sum = float(np.sum(weights))
        if w_sum <= 0.0:
            continue

        p_opps = prior["opponent_club_id"].to_numpy(dtype=int)
        p_homes = prior["was_home"].to_numpy(dtype=bool)
        att_c_vals = np.empty(len(p_opps), dtype=float)
        def_c_vals = np.empty(len(p_opps), dtype=float)
        att_o_vals = np.empty(len(p_opps), dtype=float)
        def_o_vals = np.empty(len(p_opps), dtype=float)
        for j, (h_opp, h_home) in enumerate(zip(p_opps, p_homes, strict=True)):
            att_c_vals[j], def_c_vals[j] = _opp_att_def_mult(c_rat, int(h_opp), bool(h_home))
            att_o_vals[j], def_o_vals[j] = _opp_att_def_mult(oracle_ratings, int(h_opp), bool(h_home))

        past_att_causal[idx] = float(np.sum(weights * att_c_vals) / w_sum)
        past_def_causal[idx] = float(np.sum(weights * def_c_vals) / w_sum)
        past_att_oracle[idx] = float(np.sum(weights * att_o_vals) / w_sum)
        past_def_oracle[idx] = float(np.sum(weights * def_o_vals) / w_sum)

    out["prior_played_minutes"] = prior_mins_arr
    out["past_sos_att_causal"] = past_att_causal
    out["past_sos_def_causal"] = past_def_causal
    out["past_sos_att_oracle"] = past_att_oracle
    out["past_sos_def_oracle"] = past_def_oracle
    out["next_sos_att_causal"] = next_att_causal
    out["next_sos_def_causal"] = next_def_causal
    out["next_sos_att_oracle"] = next_att_oracle
    out["next_sos_def_oracle"] = next_def_oracle
    out["adj_own_xg"] = adj_own_xg_arr
    out["adj_opp_xgc"] = adj_opp_xgc_arr
    out["adj_opp_xg"] = adj_opp_xg_arr
    out["adj_league_xg"] = adj_league_arr

    # Build Club Rating evaluation table (one row per club-fixture in GW6..38)
    club_ctx_cols = [
        "gameweek_id",
        "fixture_id",
        "club_id",
        "opponent_id",
        "is_home",
        "raw_opp_xgc",
        "raw_league_xgc",
        "own_raw_xg",
        "adj_own_xg",
        "matchup_applied",
    ]
    club_pred = (
        out[club_ctx_cols]
        .dropna(subset=["club_id", "opponent_id"])
        .drop_duplicates(subset=["fixture_id", "club_id"])
        .copy()
    )
    club_pred["club_id"] = club_pred["club_id"].astype(int)
    club_eval_df = club_fx.merge(
        club_pred,
        on=["gameweek_id", "fixture_id", "club_id", "opponent_id", "is_home"],
        how="inner",
    )
    club_eval_df["pred_raw_ms_xg"] = np.clip(
        _num_series(club_eval_df, "own_raw_xg", _DEFAULT_LEAGUE_XG)
        + MATCHUP_SHRINK_ATT
        * (
            _num_series(club_eval_df, "raw_opp_xgc", _DEFAULT_LEAGUE_XG)
            - _num_series(club_eval_df, "raw_league_xgc", _DEFAULT_LEAGUE_XG)
        ),
        0.05,
        None,
    )
    club_eval_df["pred_adj_glm_xg"] = np.clip(_num_series(club_eval_df, "adj_own_xg", _DEFAULT_LEAGUE_XG), 0.05, None)
    return out, club_eval_df, causal_ratings_by_gw


def _assign_within_gw_bins(
    values: pd.Series,
    gameweeks: pd.Series,
    *,
    n_bins: int,
    labels: list[str],
    ascending: bool,
) -> pd.Series:
    """Rank values within each GW into ``n_bins`` quantile bins (label[0] = top)."""
    result = pd.Series(pd.NA, index=values.index, dtype=object)
    for _, idx in gameweeks.groupby(gameweeks).groups.items():
        sub = values.loc[idx].dropna()
        if len(sub) < n_bins:
            continue
        ranks = sub.rank(method="first", ascending=ascending)
        bins = pd.qcut(ranks, q=n_bins, labels=labels)
        result.loc[sub.index] = bins.astype(object)
    return result


def _window_masks(df: pd.DataFrame) -> dict[str, pd.Series]:
    gw = _num_series(df, "gameweek_id").astype(int)
    return {
        "GW6_18": (gw >= 6) & (gw <= 18),
        "GW19_38": (gw >= 19) & (gw <= 38),
    }


def _pool_masks(df: pd.DataFrame) -> dict[str, pd.Series]:
    mins = _num_series(df, "actual_minutes")
    return {
        "appeared": mins > 0.0,
        "all": pd.Series(True, index=df.index),
    }


def compute_quartile_bias_table(
    joined_df: pd.DataFrame,
    *,
    min_prior_minutes: float = _MIN_PRIOR_MINUTES,
) -> pd.DataFrame:
    """Measure Player A (Q1 easiest past) minus Player B (Q4 hardest past) bias spread."""
    domain_specs: list[tuple[str, str, list[int], str, bool, list[tuple[str, Callable[[pd.DataFrame], pd.Series]]]]] = [
        (
            "Attack",
            "MID_FWD",
            [3, 4],
            "past_sos_att",
            False,  # highest opponent def_mult = easiest attacking schedule -> Q1
            [
                ("goals_bias_vs_xg", lambda d: d["forecast_goals"] - d["actual_xg"]),
                ("goals_bias_vs_actual", lambda d: d["forecast_goals"] - d["actual_goals"]),
                ("assists_bias_vs_xa", lambda d: d["forecast_assists"] - d["actual_xa"]),
                ("assists_bias_vs_actual", lambda d: d["forecast_assists"] - d["actual_assists"]),
                (
                    "ga_xp_bias_vs_process",
                    lambda d: (d["xp_goals"] + d["xp_assists"])
                    - (d["pos_goal_pts"] * d["actual_xg"] + 3.0 * d["actual_xa"]),
                ),
                (
                    "ga_xp_bias_vs_actual",
                    lambda d: (d["xp_goals"] + d["xp_assists"])
                    - (d["pos_goal_pts"] * d["actual_goals"] + 3.0 * d["actual_assists"]),
                ),
            ],
        ),
        (
            "Attack",
            "MID",
            [3],
            "past_sos_att",
            False,
            [
                ("goals_bias_vs_xg", lambda d: d["forecast_goals"] - d["actual_xg"]),
                ("assists_bias_vs_xa", lambda d: d["forecast_assists"] - d["actual_xa"]),
                (
                    "ga_xp_bias_vs_process",
                    lambda d: (d["xp_goals"] + d["xp_assists"])
                    - (d["pos_goal_pts"] * d["actual_xg"] + 3.0 * d["actual_xa"]),
                ),
            ],
        ),
        (
            "Attack",
            "FWD",
            [4],
            "past_sos_att",
            False,
            [
                ("goals_bias_vs_xg", lambda d: d["forecast_goals"] - d["actual_xg"]),
                ("assists_bias_vs_xa", lambda d: d["forecast_assists"] - d["actual_xa"]),
                (
                    "ga_xp_bias_vs_process",
                    lambda d: (d["xp_goals"] + d["xp_assists"])
                    - (d["pos_goal_pts"] * d["actual_xg"] + 3.0 * d["actual_xa"]),
                ),
            ],
        ),
        (
            "Defence",
            "GKP_DEF",
            [1, 2],
            "past_sos_def",
            True,  # lowest opponent att_mult = weakest opposing attacks = easiest defensive schedule -> Q1
            [
                ("cs_xp_bias_vs_twin", lambda d: d["xp_clean_sheet"] - d["actual_xp_cs_twin"]),
                ("cs_xp_bias_vs_actual", lambda d: d["xp_clean_sheet"] - d["pos_cs_pts"] * d["actual_clean_sheets"]),
                ("conceded_xp_bias_vs_actual", lambda d: d["xp_conceded"] - d["actual_xp_conceded"]),
            ],
        ),
    ]

    q_labels = ["Q1_easiest_past", "Q2", "Q3", "Q4_hardest_past"]
    rows: list[dict[str, Any]] = []
    win_masks = _window_masks(joined_df)
    pool_masks = _pool_masks(joined_df)
    prior_ok = _num_series(joined_df, "prior_played_minutes") >= min_prior_minutes

    for sos_lens in ("causal", "oracle"):
        for win_name, w_mask in win_masks.items():
            for pool_name, p_mask in pool_masks.items():
                base_mask = prior_ok & w_mask & p_mask
                for domain, pos_label, pos_ids, sos_prefix, asc, metrics in domain_specs:
                    sos_col = f"{sos_prefix}_{sos_lens}"
                    sub = joined_df[base_mask & joined_df["position_id"].isin(pos_ids)].copy()
                    if sub.empty or sos_col not in sub.columns:
                        continue
                    sub["q_bin"] = _assign_within_gw_bins(
                        sub[sos_col], sub["gameweek_id"], n_bins=4, labels=q_labels, ascending=asc
                    )
                    sub = sub[sub["q_bin"].notna()].copy()
                    for metric_name, metric_fn in metrics:
                        sub["_metric"] = metric_fn(sub)
                        res = _paired_gw_diff_test(
                            sub, "q_bin", "Q1_easiest_past", "Q4_hardest_past", "_metric"
                        )
                        rows.append(
                            {
                                "sos_lens": sos_lens,
                                "window": win_name,
                                "pool": pool_name,
                                "domain": domain,
                                "position_group": pos_label,
                                "metric": metric_name,
                                "n_q1": res["n_hi"],
                                "n_q4": res["n_lo"],
                                "n_gws": res["n_gws"],
                                "q1_easiest_past_mean": res["hi_mean"],
                                "q4_hardest_past_mean": res["lo_mean"],
                                "spread_q1_minus_q4": res["spread"],
                                "gw_paired_spread": res["gw_paired_spread"],
                                "gw_clustered_p_gt0": res["p_value"],
                            }
                        )
    return pd.DataFrame(rows)


def compute_schedule_flip_table(
    joined_df: pd.DataFrame,
    *,
    min_prior_minutes: float = _MIN_PRIOR_MINUTES,
) -> pd.DataFrame:
    """Measure ``Player_A_flip`` (easy past -> hard next) vs ``Player_B_flip`` (hard past -> easy next)."""
    domain_specs: list[tuple[str, str, list[int], str, str, bool, list[tuple[str, Callable[[pd.DataFrame], pd.Series]]]]] = [
        (
            "Attack",
            "MID_FWD",
            [3, 4],
            "past_sos_att",
            "next_sos_att",
            False,
            [
                ("goals_bias_vs_xg", lambda d: d["forecast_goals"] - d["actual_xg"]),
                ("assists_bias_vs_xa", lambda d: d["forecast_assists"] - d["actual_xa"]),
                (
                    "ga_xp_bias_vs_process",
                    lambda d: (d["xp_goals"] + d["xp_assists"])
                    - (d["pos_goal_pts"] * d["actual_xg"] + 3.0 * d["actual_xa"]),
                ),
                (
                    "ga_xp_bias_vs_actual",
                    lambda d: (d["xp_goals"] + d["xp_assists"])
                    - (d["pos_goal_pts"] * d["actual_goals"] + 3.0 * d["actual_assists"]),
                ),
            ],
        ),
        (
            "Defence",
            "GKP_DEF",
            [1, 2],
            "past_sos_def",
            "next_sos_def",
            True,
            [
                ("cs_xp_bias_vs_twin", lambda d: d["xp_clean_sheet"] - d["actual_xp_cs_twin"]),
                ("cs_xp_bias_vs_actual", lambda d: d["xp_clean_sheet"] - d["pos_cs_pts"] * d["actual_clean_sheets"]),
            ],
        ),
    ]

    t_past_labels = ["easy_past", "mid_past", "hard_past"]
    t_next_labels = ["easy_next", "mid_next", "hard_next"]
    rows: list[dict[str, Any]] = []
    win_masks = _window_masks(joined_df)
    pool_masks = _pool_masks(joined_df)
    prior_ok = _num_series(joined_df, "prior_played_minutes") >= min_prior_minutes

    for sos_lens in ("causal", "oracle"):
        for win_name, w_mask in win_masks.items():
            for pool_name, p_mask in pool_masks.items():
                base_mask = prior_ok & w_mask & p_mask
                for domain, pos_label, pos_ids, past_p, next_p, asc, metrics in domain_specs:
                    past_col = f"{past_p}_{sos_lens}"
                    next_col = f"{next_p}_{sos_lens}"
                    sub = joined_df[base_mask & joined_df["position_id"].isin(pos_ids)].copy()
                    if sub.empty or past_col not in sub.columns or next_col not in sub.columns:
                        continue
                    sub["past_tertile"] = _assign_within_gw_bins(
                        sub[past_col], sub["gameweek_id"], n_bins=3, labels=t_past_labels, ascending=asc
                    )
                    sub["next_tertile"] = _assign_within_gw_bins(
                        sub[next_col], sub["gameweek_id"], n_bins=3, labels=t_next_labels, ascending=asc
                    )
                    sub["flip_group"] = np.where(
                        (sub["past_tertile"] == "easy_past") & (sub["next_tertile"] == "hard_next"),
                        "Player_A_flip",
                        np.where(
                            (sub["past_tertile"] == "hard_past") & (sub["next_tertile"] == "easy_next"),
                            "Player_B_flip",
                            "other",
                        ),
                    )
                    for metric_name, metric_fn in metrics:
                        sub["_metric"] = metric_fn(sub)
                        res = _paired_gw_diff_test(
                            sub, "flip_group", "Player_A_flip", "Player_B_flip", "_metric"
                        )
                        rows.append(
                            {
                                "sos_lens": sos_lens,
                                "window": win_name,
                                "pool": pool_name,
                                "domain": domain,
                                "position_group": pos_label,
                                "metric": metric_name,
                                "n_player_a_flip": res["n_hi"],
                                "n_player_b_flip": res["n_lo"],
                                "n_gws": res["n_gws"],
                                "player_a_flip_mean": res["hi_mean"],
                                "player_b_flip_mean": res["lo_mean"],
                                "flip_spread_a_minus_b": res["spread"],
                                "gw_paired_spread": res["gw_paired_spread"],
                                "gw_clustered_p_gt0": res["p_value"],
                            }
                        )
    return pd.DataFrame(rows)


def evaluate_club_rating_layer(club_eval_df: pd.DataFrame) -> pd.DataFrame:
    """Compare out-of-sample club ``xg_for`` accuracy: Raw Matchup Share vs Causal GLM."""
    rows: list[dict[str, Any]] = []
    if club_eval_df.empty:
        return pd.DataFrame(rows)

    gw = _num_series(club_eval_df, "gameweek_id").astype(int)
    windows = {
        "GW6_18": (gw >= 6) & (gw <= 18),
        "GW19_38": (gw >= 19) & (gw <= 38),
        "GW6_38": (gw >= 6) & (gw <= 38),
    }
    for win_name, mask in windows.items():
        sub = club_eval_df[mask].copy()
        if sub.empty:
            continue
        y = _num_series(sub, "xg_for").to_numpy(dtype=float)
        mu_raw = _num_series(sub, "pred_raw_ms_xg", _DEFAULT_LEAGUE_XG).to_numpy(dtype=float)
        mu_adj = _num_series(sub, "pred_adj_glm_xg", _DEFAULT_LEAGUE_XG).to_numpy(dtype=float)
        gws = _num_series(sub, "gameweek_id").to_numpy(dtype=int)

        se_raw = (mu_raw - y) ** 2
        se_adj = (mu_adj - y) ** 2
        ae_raw = np.abs(mu_raw - y)
        ae_adj = np.abs(mu_adj - y)
        dev_raw = _poisson_deviance(y, mu_raw)
        dev_adj = _poisson_deviance(y, mu_adj)

        d_se = se_adj - se_raw
        d_dev = dev_adj - dev_raw
        _, p_mse, n_gws = _gw_clustered_one_sided_p(d_se, gws, alternative="less")
        _, p_dev, _ = _gw_clustered_one_sided_p(d_dev, gws, alternative="less")

        gw_df = pd.DataFrame({"gw": gws, "d_se": d_se, "d_dev": d_dev}).groupby("gw").mean()
        pct_mse_imp = float(100.0 * (gw_df["d_se"] < 0.0).mean())
        pct_dev_imp = float(100.0 * (gw_df["d_dev"] < 0.0).mean())

        rows.append(
            {
                "window": win_name,
                "n_club_fixtures": int(len(sub)),
                "n_gws": n_gws,
                "raw_ms_mse": float(np.mean(se_raw)),
                "adj_glm_mse": float(np.mean(se_adj)),
                "delta_mse": float(np.mean(d_se)),
                "raw_ms_mae": float(np.mean(ae_raw)),
                "adj_glm_mae": float(np.mean(ae_adj)),
                "delta_mae": float(np.mean(ae_adj - ae_raw)),
                "raw_ms_deviance": float(np.mean(dev_raw)),
                "adj_glm_deviance": float(np.mean(dev_adj)),
                "delta_deviance": float(np.mean(d_dev)),
                "pct_gws_mse_improved": pct_mse_imp,
                "pct_gws_deviance_improved": pct_dev_imp,
                "gw_clustered_p_mse_improved": p_mse,
                "gw_clustered_p_deviance_improved": p_dev,
            }
        )
    return pd.DataFrame(rows)


def _compute_additive_debias_deltas(
    joined_df: pd.DataFrame,
    perf_df: pd.DataFrame,
    fixtures_df: pd.DataFrame,
    causal_ratings_by_gw: dict[int, dict[str, Any]],
    *,
    shrink_att: float,
    shrink_def: float = MATCHUP_SHRINK_DEF,
) -> pd.DataFrame:
    """Compute causal additive schedule-debiased per-90 rate deltas vs unadjusted ``_shrink_rates``."""
    perf_ctx = _ensure_club_id(completed_performance_rows(perf_df, fixtures_df), fixtures_df)
    perf_ctx = perf_ctx.dropna(subset=["player_id", "gameweek_id", "opponent_club_id", "club_id"]).copy()
    perf_ctx["player_id"] = perf_ctx["player_id"].astype(int)
    perf_ctx["gameweek_id"] = perf_ctx["gameweek_id"].astype(int)
    perf_ctx["club_id"] = perf_ctx["club_id"].astype(int)
    perf_ctx["opponent_club_id"] = perf_ctx["opponent_club_id"].astype(int)
    perf_ctx["was_home"] = perf_ctx["was_home"].astype(bool)
    for c in ("minutes", "expected_goals", "expected_assists", "goals_conceded", "expected_goals_conceded"):
        perf_ctx[c] = _num_series(perf_ctx, c)
    perf_ctx = perf_ctx[perf_ctx["minutes"] > 0.0].copy()

    pos_lookup = joined_df.drop_duplicates("player_id").set_index("player_id")["position_id"].to_dict()
    perf_ctx["position_id"] = perf_ctx["player_id"].map(pos_lookup).fillna(3).astype(int)

    # Pre-compute causal Matchup Share club/share maps per GW
    n_rows = len(joined_df)
    delta_xg_90 = np.zeros(n_rows, dtype=float)
    delta_xa_90 = np.zeros(n_rows, dtype=float)
    delta_gc_90 = np.zeros(n_rows, dtype=float)
    delta_xgc_90 = np.zeros(n_rows, dtype=float)

    gws = sorted(joined_df["gameweek_id"].dropna().astype(int).unique().tolist())
    row_indices_by_gw = joined_df.groupby("gameweek_id").groups

    for gw in gws:
        idxs = row_indices_by_gw[gw]
        if gw < 2:
            continue
        hist_gw = perf_ctx[perf_ctx["gameweek_id"] < gw].copy()
        if hist_gw.empty:
            continue

        # Causal shares from < gw
        club_xg = _club_fixture_xg(hist_gw)
        club_xa = _club_fixture_xa(hist_gw)
        player_contrib = _player_contrib(hist_gw)
        share_xg_map, share_xa_map = _share_maps(
            player_contrib, club_xg, club_xa, player_positions=pos_lookup
        )
        ratings = causal_ratings_by_gw[gw]
        league_xg = float(ratings["league_mean_xg"])
        b0 = float(ratings["intercept"])
        b_home = float(ratings["home_beta"])
        att_map: dict[int, float] = ratings["att"]
        def_map: dict[int, float] = ratings["def_"]

        opp_xgc_hist = np.exp(
            np.clip(
                b0
                + hist_gw["opponent_club_id"].map(def_map).fillna(0.0).to_numpy(dtype=float)
                + np.where(hist_gw["was_home"].to_numpy(dtype=bool), b_home, 0.0),
                -10.0,
                4.0,
            )
        )
        opp_xg_hist = np.exp(
            np.clip(
                b0
                + hist_gw["opponent_club_id"].map(att_map).fillna(0.0).to_numpy(dtype=float)
                + np.where(~hist_gw["was_home"].to_numpy(dtype=bool), b_home, 0.0),
                -10.0,
                4.0,
            )
        )

        keys = list(zip(hist_gw["player_id"].tolist(), hist_gw["club_id"].tolist(), strict=True))
        pos_arr = hist_gw["position_id"].to_numpy(dtype=int)
        sh_xg = np.array(
            [
                share_xg_map.get(k, POSITION_DEFAULT_XG_SHARE.get(int(p), 0.14))
                for k, p in zip(keys, pos_arr, strict=True)
            ],
            dtype=float,
        )
        sh_xa = np.array(
            [
                share_xa_map.get(k, POSITION_DEFAULT_XA_SHARE.get(int(p), 0.14))
                for k, p in zip(keys, pos_arr, strict=True)
            ],
            dtype=float,
        )
        exp_frac = hist_gw["minutes"].to_numpy(dtype=float) / 90.0
        addon_xg = shrink_att * sh_xg * (opp_xgc_hist - league_xg) * exp_frac
        addon_xa = shrink_att * sh_xa * (opp_xgc_hist - league_xg) * exp_frac
        addon_gc = shrink_def * (opp_xg_hist - league_xg) * exp_frac

        hist_gw["expected_goals_deb"] = np.clip(hist_gw["expected_goals"].to_numpy(dtype=float) - addon_xg, 0.0, None)
        hist_gw["expected_assists_deb"] = np.clip(hist_gw["expected_assists"].to_numpy(dtype=float) - addon_xa, 0.0, None)
        hist_gw["goals_conceded_deb"] = np.clip(hist_gw["goals_conceded"].to_numpy(dtype=float) - addon_gc, 0.0, None)
        hist_gw["xgc_deb"] = np.clip(hist_gw["expected_goals_conceded"].to_numpy(dtype=float) - addon_gc, 0.0, None)

        # Position means (for shrink target consistency)
        latest = hist_gw.groupby("player_id")["gameweek_id"].transform("max")
        w = _RATE_DECAY ** (latest - hist_gw["gameweek_id"])
        hist_gw["_w"] = w
        hist_gw["_w_min"] = w * hist_gw["minutes"]

        def _player_shrunk_series(col_raw: str, col_deb: str, k_by_pos: dict[int, float]) -> dict[int, float]:
            tot_m = hist_gw.groupby("position_id")["minutes"].sum().clip(lower=1.0)
            prior_raw = (hist_gw.groupby("position_id")[col_raw].sum() / tot_m * 90.0).to_dict()
            prior_deb = (hist_gw.groupby("position_id")[col_deb].sum() / tot_m * 90.0).to_dict()
            p_grp = pd.DataFrame(
                {
                    "player_id": hist_gw["player_id"],
                    "pos": hist_gw["position_id"],
                    "w_min": hist_gw["_w_min"],
                    "w_raw": w * hist_gw[col_raw],
                    "w_deb": w * hist_gw[col_deb],
                }
            ).groupby("player_id").agg(pos=("pos", "first"), w_min=("w_min", "sum"), w_raw=("w_raw", "sum"), w_deb=("w_deb", "sum"))
            k_vec = p_grp["pos"].map(k_by_pos).fillna(_RATE_PRIOR_K)
            p_raw = p_grp["pos"].map(prior_raw).fillna(0.0)
            p_deb = p_grp["pos"].map(prior_deb).fillna(0.0)
            r_raw = (p_grp["w_raw"] + k_vec * p_raw / 90.0) / (p_grp["w_min"] + k_vec) * 90.0
            r_deb = (p_grp["w_deb"] + k_vec * p_deb / 90.0) / (p_grp["w_min"] + k_vec) * 90.0
            return (r_deb - r_raw).to_dict()

        d_xg_map = _player_shrunk_series("expected_goals", "expected_goals_deb", {2: _DEF_XG_PRIOR_K})
        d_xa_map = _player_shrunk_series("expected_assists", "expected_assists_deb", {})
        d_gc_map = _player_shrunk_series("goals_conceded", "goals_conceded_deb", {})
        d_xgc_map = _player_shrunk_series("goals_conceded", "xgc_deb", {})

        sub_pids = joined_df.loc[idxs, "player_id"].astype(int).tolist()
        delta_xg_90[idxs] = [d_xg_map.get(pid, 0.0) for pid in sub_pids]
        delta_xa_90[idxs] = [d_xa_map.get(pid, 0.0) for pid in sub_pids]
        delta_gc_90[idxs] = [d_gc_map.get(pid, 0.0) for pid in sub_pids]
        delta_xgc_90[idxs] = [d_xgc_map.get(pid, 0.0) for pid in sub_pids]

    return pd.DataFrame(
        {
            "delta_xg_90": delta_xg_90,
            "delta_xa_90": delta_xa_90,
            "delta_gc_90": delta_gc_90,
            "delta_xgc_90": delta_xgc_90,
        },
        index=joined_df.index,
    )


def _recompute_cs_xp(
    df: pd.DataFrame,
    delta_gc_90: np.ndarray,
) -> np.ndarray:
    """Recompute ``xp_clean_sheet`` under shifted ``per90_goals_conceded`` preserving state probabilities."""
    pos_int = _num_series(df, "position_id", 3.0).astype(int).to_numpy()
    cs_pts = np.where(np.isin(pos_int, [1, 2]), 4.0, np.where(pos_int == 3, 1.0, 0.0))
    diff = _num_series(df, "difficulty", 3.0).to_numpy(dtype=float)
    hard_mult = np.where(diff >= _HARD_FDR_THRESHOLD, 1.0 + _HARD_FDR_RELAX * (diff - 3.0) / 2.0, 1.0)

    gc_champ_base = _num_series(df, "per90_goals_conceded", 1.2).to_numpy(dtype=float)
    lam_champ = np.clip(gc_champ_base * hard_mult, 0.05, None)
    lam_cand = np.clip((gc_champ_base + delta_gc_90) * hard_mult, 0.05, None)

    p_start = _num_series(df, "p_start", 0.0).to_numpy(dtype=float)
    p_sub = _num_series(df, "p_sub_in", 0.0).to_numpy(dtype=float)
    m_start = _num_series(df, "xmins_if_start", 78.0).to_numpy(dtype=float)
    m_sub = _num_series(df, "xmins_if_sub_in", 18.0).to_numpy(dtype=float)
    p60_s = np.clip(_num_series(df, "p_60_if_start", 1.0).to_numpy(dtype=float), 0.0, 1.0)
    p60_sub = np.clip(_num_series(df, "p_60_if_sub_in", 0.0).to_numpy(dtype=float), 0.0, 1.0)

    cs_champ_calc = cs_pts * (
        p_start * np.exp(-lam_champ * m_start / 90.0) * p60_s
        + p_sub * np.exp(-lam_champ * m_sub / 90.0) * p60_sub
    )
    cs_cand_calc = cs_pts * (
        p_start * np.exp(-lam_cand * m_start / 90.0) * p60_s
        + p_sub * np.exp(-lam_cand * m_sub / 90.0) * p60_sub
    )
    return np.clip(_num_series(df, "xp_clean_sheet", 0.0).to_numpy(dtype=float) + (cs_cand_calc - cs_champ_calc), 0.0, cs_pts)


def evaluate_causal_nonlocked_baselines(
    joined_df: pd.DataFrame,
    perf_df: pd.DataFrame,
    fixtures_df: pd.DataFrame,
    causal_ratings_by_gw: dict[int, dict[str, Any]],
) -> pd.DataFrame:
    """Evaluate strictly causal, non-locked Check A & Check B vs ``bundle_310_all3``."""
    df = joined_df.copy().reset_index(drop=True)
    proj_exp = _num_series(df, "projected_minutes").to_numpy(dtype=float) / 90.0
    ms_on = df.get("matchup_applied", pd.Series(False, index=df.index)).fillna(False).to_numpy(dtype=bool)

    share_xg = _num_series(df, "share_xg", 0.0).to_numpy(dtype=float)
    share_xa = _num_series(df, "share_xa", 0.0).to_numpy(dtype=float)
    raw_opp_xgc = _num_series(df, "raw_opp_xgc", _DEFAULT_LEAGUE_XG).to_numpy(dtype=float)
    raw_opp_xg = _num_series(df, "raw_opp_xg", _DEFAULT_LEAGUE_XG).to_numpy(dtype=float)
    raw_lg_xgc = _num_series(df, "raw_league_xgc", _DEFAULT_LEAGUE_XG).to_numpy(dtype=float)
    raw_lg_xg = _num_series(df, "raw_league_xg", _DEFAULT_LEAGUE_XG).to_numpy(dtype=float)

    adj_opp_xgc = _num_series(df, "adj_opp_xgc", _DEFAULT_LEAGUE_XG).to_numpy(dtype=float)
    adj_opp_xg = _num_series(df, "adj_opp_xg", _DEFAULT_LEAGUE_XG).to_numpy(dtype=float)
    adj_lg = _num_series(df, "adj_league_xg", _DEFAULT_LEAGUE_XG).to_numpy(dtype=float)

    # Check A: swap raw Matchup Share opponent deltas for causal Schedule-Adjusted Club Rating deltas
    d_xg_a = np.where(
        ms_on,
        MATCHUP_SHRINK_ATT * share_xg * ((adj_opp_xgc - adj_lg) - (raw_opp_xgc - raw_lg_xgc)),
        0.0,
    )
    d_xa_a = np.where(
        ms_on,
        MATCHUP_SHRINK_ATT * share_xa * ((adj_opp_xgc - adj_lg) - (raw_opp_xgc - raw_lg_xgc)),
        0.0,
    )
    d_gc_a = np.where(
        ms_on,
        MATCHUP_SHRINK_DEF * ((adj_opp_xg - adj_lg) - (raw_opp_xg - raw_lg_xg)),
        0.0,
    )

    deb_40 = _compute_additive_debias_deltas(df, perf_df, fixtures_df, causal_ratings_by_gw, shrink_att=0.40)
    deb_20 = _compute_additive_debias_deltas(df, perf_df, fixtures_df, causal_ratings_by_gw, shrink_att=0.20)

    fg_champ = _num_series(df, "forecast_goals").to_numpy(dtype=float)
    fa_champ = _num_series(df, "forecast_assists").to_numpy(dtype=float)
    cs_champ = _num_series(df, "xp_clean_sheet").to_numpy(dtype=float)

    variants: list[tuple[str, str, np.ndarray, np.ndarray, np.ndarray]] = [
        (
            "check_a_club_rating_swap",
            "Swap raw Matchup Share opponent deltas for causal Ridge Poisson Club Rating deltas",
            np.clip(fg_champ + d_xg_a * proj_exp, 0.0, None),
            np.clip(fa_champ + d_xa_a * proj_exp, 0.0, None),
            _recompute_cs_xp(df, d_gc_a),
        ),
        (
            "check_b_additive_debias_s40",
            "Subtract causal Matchup-Share-consistent additive opponent deltas (s=0.40) from history",
            np.clip(fg_champ + deb_40["delta_xg_90"].to_numpy(dtype=float) * proj_exp, 0.0, None),
            np.clip(fa_champ + deb_40["delta_xa_90"].to_numpy(dtype=float) * proj_exp, 0.0, None),
            _recompute_cs_xp(df, deb_40["delta_gc_90"].to_numpy(dtype=float)),
        ),
        (
            "check_b_additive_debias_s20",
            "Subtract causal Matchup-Share-consistent additive opponent deltas (s=0.20) from history",
            np.clip(fg_champ + deb_20["delta_xg_90"].to_numpy(dtype=float) * proj_exp, 0.0, None),
            np.clip(fa_champ + deb_20["delta_xa_90"].to_numpy(dtype=float) * proj_exp, 0.0, None),
            _recompute_cs_xp(df, deb_20["delta_gc_90"].to_numpy(dtype=float)),
        ),
        (
            "check_b_def_xgc_debias_s40",
            "Subtract causal opponent xG delta from past player xGC (instead of raw GC) before shrinkage",
            fg_champ,
            fa_champ,
            _recompute_cs_xp(df, deb_40["delta_xgc_90"].to_numpy(dtype=float)),
        ),
    ]

    gw = _num_series(df, "gameweek_id").astype(int)
    windows = {
        "GW6_18": (gw >= 6) & (gw <= 18),
        "GW19_38": (gw >= 19) & (gw <= 38),
        "GW6_38": (gw >= 6) & (gw <= 38),
    }
    pool_masks = _pool_masks(df)
    pos_int = _num_series(df, "position_id", 3.0).astype(int)
    y_xg = _num_series(df, "actual_xg").to_numpy(dtype=float)
    y_goals = _num_series(df, "actual_goals").to_numpy(dtype=float)
    y_xa = _num_series(df, "actual_xa").to_numpy(dtype=float)
    y_assists = _num_series(df, "actual_assists").to_numpy(dtype=float)
    y_cs_twin = _num_series(df, "actual_xp_cs_twin").to_numpy(dtype=float)
    y_cs_act = _num_series(df, "pos_cs_pts").to_numpy(dtype=float) * _num_series(df, "actual_clean_sheets").to_numpy(dtype=float)

    rows: list[dict[str, Any]] = []
    for method_name, desc, fg_cand, fa_cand, cs_cand in variants:
        metric_specs = [
            ("Attack", "goals_vs_xg", pos_int.isin([3, 4]), fg_champ, fg_cand, y_xg),
            ("Attack", "goals_vs_actual", pos_int.isin([3, 4]), fg_champ, fg_cand, y_goals),
            ("Attack", "assists_vs_xa", pos_int.isin([3, 4]), fa_champ, fa_cand, y_xa),
            ("Attack", "assists_vs_actual", pos_int.isin([3, 4]), fa_champ, fa_cand, y_assists),
            ("Defence", "cs_xp_vs_twin", pos_int.isin([1, 2]), cs_champ, cs_cand, y_cs_twin),
            ("Defence", "cs_xp_vs_actual", pos_int.isin([1, 2]), cs_champ, cs_cand, y_cs_act),
        ]
        for win_name, w_mask in windows.items():
            for pool_name, p_mask in pool_masks.items():
                for domain, metric_name, pos_mask, p_champ, p_cand, target in metric_specs:
                    mask = (w_mask & p_mask & pos_mask).to_numpy(dtype=bool)
                    if int(mask.sum()) == 0:
                        continue
                    se_champ = (p_champ[mask] - target[mask]) ** 2
                    se_cand = (p_cand[mask] - target[mask]) ** 2
                    ae_champ = np.abs(p_champ[mask] - target[mask])
                    ae_cand = np.abs(p_cand[mask] - target[mask])
                    d_se = se_cand - se_champ
                    d_ae = ae_cand - ae_champ
                    gws_m = gw.to_numpy(dtype=int)[mask]
                    _, p_mse, n_gws = _gw_clustered_one_sided_p(d_se, gws_m, alternative="less")
                    gw_means = pd.DataFrame({"gw": gws_m, "d_se": d_se}).groupby("gw")["d_se"].mean()
                    pct_imp = float(100.0 * (gw_means < 0.0).mean())
                    rows.append(
                        {
                            "method": method_name,
                            "description": desc,
                            "window": win_name,
                            "pool": pool_name,
                            "domain": domain,
                            "metric": metric_name,
                            "n_rows": int(mask.sum()),
                            "n_gws": n_gws,
                            "champ_mse": float(np.mean(se_champ)),
                            "cand_mse": float(np.mean(se_cand)),
                            "delta_mse": float(np.mean(d_se)),
                            "delta_mae": float(np.mean(d_ae)),
                            "pct_gws_mse_improved": pct_imp,
                            "gw_clustered_p_mse_improved": p_mse,
                        }
                    )
    return pd.DataFrame(rows)


def evaluate_advance_decision(
    quartile_df: pd.DataFrame,
    flip_df: pd.DataFrame,
    club_eval_df: pd.DataFrame,
    baseline_checks_df: pd.DataFrame,
) -> dict[str, Any]:
    """Evaluate Q7's two-part advancement bar on causal S-1 evidence."""
    # Part 1: GW-clustered p < 0.05 positive Q1-vs-Q4 or Flip spread on GW6_18 (causal lens)
    q_causal_early = quartile_df[
        (quartile_df["sos_lens"] == "causal") & (quartile_df["window"] == "GW6_18")
    ]
    q_hits = q_causal_early[
        (q_causal_early["spread_q1_minus_q4"] > 0.0)
        & (q_causal_early["gw_clustered_p_gt0"] < _ALPHA_SIG)
    ]

    f_causal_early = flip_df[
        (flip_df["sos_lens"] == "causal") & (flip_df["window"] == "GW6_18")
    ]
    f_hits = f_causal_early[
        (f_causal_early["flip_spread_a_minus_b"] > 0.0)
        & (f_causal_early["gw_clustered_p_gt0"] < _ALPHA_SIG)
    ]

    q_oracle_early = quartile_df[
        (quartile_df["sos_lens"] == "oracle") & (quartile_df["window"] == "GW6_18")
    ]
    q_oracle_hits = q_oracle_early[
        (q_oracle_early["spread_q1_minus_q4"] > 0.0)
        & (q_oracle_early["gw_clustered_p_gt0"] < _ALPHA_SIG)
    ]
    part1_passed = bool((not q_hits.empty) or (not f_hits.empty))

    # Part 2: Non-locked causal check improves GW6_18 (or GW6_38) MSE/deviance at p < 0.05
    # AND does not regress GW19_38 MSE (delta_mse <= 0.0)
    club_wins: list[dict[str, Any]] = []
    if not club_eval_df.empty:
        c_early = club_eval_df[club_eval_df["window"].isin(["GW6_18", "GW6_38"])]
        c_late = club_eval_df[club_eval_df["window"] == "GW19_38"]
        late_ok = True if c_late.empty else bool(float(c_late["delta_mse"].iloc[0]) <= 0.0)
        for row in c_early.itertuples(index=False):
            if (
                (row.delta_mse < 0.0 and row.gw_clustered_p_mse_improved < _ALPHA_SIG)
                or (row.delta_deviance < 0.0 and row.gw_clustered_p_deviance_improved < _ALPHA_SIG)
            ) and late_ok:
                club_wins.append(
                    {
                        "layer": "club_rating",
                        "window": str(row.window),
                        "delta_mse": float(row.delta_mse),
                        "p_mse": float(row.gw_clustered_p_mse_improved),
                        "delta_deviance": float(row.delta_deviance),
                        "p_deviance": float(row.gw_clustered_p_deviance_improved),
                        "late_gw19_38_ok": late_ok,
                    }
                )

    player_wins: list[dict[str, Any]] = []
    if not baseline_checks_df.empty:
        late_lookup = baseline_checks_df[baseline_checks_df["window"] == "GW19_38"].set_index(
            ["method", "pool", "metric"]
        )["delta_mse"].to_dict()
        early_sub = baseline_checks_df[baseline_checks_df["window"].isin(["GW6_18", "GW6_38"])]
        for row in early_sub.itertuples(index=False):
            if row.delta_mse < 0.0 and row.gw_clustered_p_mse_improved < _ALPHA_SIG:
                late_delta = float(late_lookup.get((row.method, row.pool, row.metric), 0.0))
                if late_delta <= 0.0:
                    player_wins.append(
                        {
                            "layer": "player_baseline",
                            "method": str(row.method),
                            "window": str(row.window),
                            "pool": str(row.pool),
                            "metric": str(row.metric),
                            "delta_mse": float(row.delta_mse),
                            "p_mse": float(row.gw_clustered_p_mse_improved),
                            "gw19_38_delta_mse": late_delta,
                        }
                    )

    part2_passed = bool(club_wins or player_wins)
    advance = part1_passed and part2_passed
    return {
        "part1_causal_bias_spread_confirmed": part1_passed,
        "part1_quartile_causal_hits": q_hits[
            ["pool", "domain", "position_group", "metric", "spread_q1_minus_q4", "gw_clustered_p_gt0"]
        ].to_dict(orient="records"),
        "part1_flip_causal_hits": f_hits[
            ["pool", "domain", "position_group", "metric", "flip_spread_a_minus_b", "gw_clustered_p_gt0"]
        ].to_dict(orient="records"),
        "part1_oracle_diagnostic_hits": q_oracle_hits[
            ["pool", "domain", "position_group", "metric", "spread_q1_minus_q4", "gw_clustered_p_gt0"]
        ].to_dict(orient="records"),
        "part2_causal_nonlocked_win": part2_passed,
        "part2_club_rating_wins": club_wins,
        "part2_player_baseline_wins": player_wins,
        "advance_to_candidate_design": advance,
        "verdict": "Advance" if advance else "Do Not Advance",
    }


def run_diagnostic(
    *,
    data_dir: Path = S1_DATA_DIR,
    seed_dir: Path = S1_SEED_DIR,
    out_dir: Path = OUT_DIR,
    start_gw: int = 1,
    end_gw: int = 38,
) -> dict[str, Any]:
    """Execute full causal S-1 schedule-strength bias diagnostic and write artifacts."""
    out_dir.mkdir(parents=True, exist_ok=True)
    pred_df, perf_df, fixtures_df = build_s1_champion_fixture_panel(
        data_dir, seed_dir, start_gw=start_gw, end_gw=end_gw
    )
    joined_df, coverage_stats = join_causal_forecasts_with_actuals(pred_df, perf_df)
    joined_df, club_eval_df, causal_ratings_by_gw = attach_past_and_next_sos(
        joined_df, perf_df, fixtures_df
    )

    quartile_df = compute_quartile_bias_table(joined_df)
    flip_df = compute_schedule_flip_table(joined_df)
    club_rating_eval = evaluate_club_rating_layer(club_eval_df)
    baseline_checks = evaluate_causal_nonlocked_baselines(
        joined_df, perf_df, fixtures_df, causal_ratings_by_gw
    )
    decision = evaluate_advance_decision(quartile_df, flip_df, club_rating_eval, baseline_checks)

    quartile_df.to_csv(out_dir / "sos_player_quartile_bias.csv", index=False)
    flip_df.to_csv(out_dir / "sos_schedule_flip_bias.csv", index=False)
    club_rating_eval.to_csv(out_dir / "sos_club_rating_eval.csv", index=False)
    baseline_checks.to_csv(out_dir / "sos_causal_baseline_checks.csv", index=False)

    summary = {
        "season": "2025-26",
        "role": "S-1 Development",
        "seed_season": "2024-25",
        "model": "bundle_310_all3",
        "gw_range": f"{start_gw}-{end_gw}",
        "row_51_dead_lever_honored": True,
        "s2_looks_spent": 0,
        "coverage": coverage_stats,
        "decision": decision,
    }
    (out_dir / "sos_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Causal S-1 schedule-strength bias diagnostic.")
    parser.add_argument("--start-gw", type=int, default=1)
    parser.add_argument("--end-gw", type=int, default=38)
    args = parser.parse_args()
    summary = run_diagnostic(start_gw=args.start_gw, end_gw=args.end_gw)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

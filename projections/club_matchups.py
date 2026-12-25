"""Club & Fixture Matchup Rating builder reusing Matchup Share club rates."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from features.fdr import modified_fdr, official_fdr
from features.matchup_share import (
    MATCHUP_SHARE_K,
    _club_fixture_xg,
    _club_rates,
    _ensure_club_id,
)


def _round2(val: float | None) -> float | None:
    return round(float(val), 2) if val is not None and np.isfinite(val) else None


def summarize_club_horizon(
    weeks: dict[str, dict[str, Any]],
    gws: list[int],
    has_xg_history: bool,
) -> dict[str, Any]:
    """Aggregate club Matchup Rating metrics across a list of Gameweeks."""
    bgw_gws: list[int] = []
    dgw_gws: list[int] = []
    matches_in_horizon = 0
    net_xgd_vals: list[float] = []
    exp_xg_vals: list[float] = []
    match_xga_vals: list[float] = []
    match_fdr_vals: list[float] = []

    for gw in gws:
        gw_int = int(gw)
        cell = weeks.get(str(gw_int)) or {}
        count = int(cell.get("count", 0) or 0)
        matches_in_horizon += count
        if count == 0:
            bgw_gws.append(gw_int)
            continue
        if count >= 2:
            dgw_gws.append(gw_int)
        if has_xg_history:
            if cell.get("net_xgd") is not None:
                net_xgd_vals.append(float(cell["net_xgd"]))
            if cell.get("exp_xg") is not None:
                exp_xg_vals.append(float(cell["exp_xg"]))
        for m in cell.get("matches") or ():
            if has_xg_history and m.get("exp_xga") is not None:
                match_xga_vals.append(float(m["exp_xga"]))
            if m.get("fdr") is not None:
                match_fdr_vals.append(float(m["fdr"]))

    return {
        "matches_in_horizon": matches_in_horizon,
        "bgw_gws": bgw_gws,
        "dgw_gws": dgw_gws,
        "total_net_xgd": _round2(sum(net_xgd_vals)) if (has_xg_history and net_xgd_vals) else None,
        "total_exp_xg": _round2(sum(exp_xg_vals)) if (has_xg_history and exp_xg_vals) else None,
        "avg_exp_xga": (
            _round2(sum(match_xga_vals) / len(match_xga_vals))
            if (has_xg_history and match_xga_vals)
            else None
        ),
        "avg_fdr": _round2(sum(match_fdr_vals) / len(match_fdr_vals)) if match_fdr_vals else None,
    }


def build_club_matchup_ratings(
    df_clubs: pd.DataFrame,
    df_fixtures: pd.DataFrame,
    df_perf: pd.DataFrame,
    unfinished_gws: list[int],
) -> dict[str, Any]:
    """Build per-club venue-blended xG/xGA baselines and head-to-head fixture Matchup Ratings."""
    gw_list = [int(gw) for gw in unfinished_gws]
    gw_set = set(gw_list)
    if df_clubs.empty:
        return {"has_xg_history": False, "league_xg": None, "league_xgc": None, "clubs": []}

    club_short = {int(r.id): str(r.short_name) for r in df_clubs.itertuples(index=False)}
    club_full = {int(r.id): str(r.name) for r in df_clubs.itertuples(index=False)}

    has_xg_history = False
    league_xg = 0.0
    league_xgc = 0.0
    by_club: dict[int, pd.DataFrame] = {}

    required_perf = {"expected_goals", "expected_goals_conceded", "gameweek_id", "fixture_id"}
    if not df_fixtures.empty and not df_perf.empty and required_perf.issubset(df_perf.columns):
        fin_mask = (
            df_fixtures["finished"].fillna(False).astype(bool)
            if "finished" in df_fixtures.columns
            else pd.Series(False, index=df_fixtures.index)
        )
        if "finished_provisional" in df_fixtures.columns:
            fin_mask = fin_mask | df_fixtures["finished_provisional"].fillna(False).astype(bool)
        fin_ids = set(df_fixtures.loc[fin_mask, "id"].dropna().astype(int).tolist())
        if fin_ids:
            perf_fin = df_perf[pd.to_numeric(df_perf["fixture_id"], errors="coerce").isin(fin_ids)]
            hist = _ensure_club_id(perf_fin, df_fixtures)
            if "club_id" in hist.columns and hist["club_id"].notna().any():
                hist = hist.dropna(subset=["club_id"]).copy()
                hist["club_id"] = hist["club_id"].astype(int)
                club_xg = _club_fixture_xg(hist)
                if not club_xg.empty:
                    l_xg = float(club_xg["expected_goals"].mean())
                    l_xgc = float(club_xg["expected_goals_conceded"].mean())
                    if l_xg > 0 and l_xgc > 0:
                        has_xg_history = True
                        league_xg = l_xg
                        league_xgc = l_xgc
                        by_club = {int(cid): g for cid, g in club_xg.groupby("club_id")}

    rates: dict[int, dict[str, float | None]] = {}
    for cid in club_short:
        if has_xg_history:
            h_xg, h_xga = _club_rates(
                by_club, cid, True, league_xg=league_xg, league_xgc=league_xgc
            )
            a_xg, a_xga = _club_rates(
                by_club, cid, False, league_xg=league_xg, league_xgc=league_xgc
            )
            hist_c = by_club.get(cid, pd.DataFrame())
            if not hist_c.empty:
                tail = hist_c.sort_values("gameweek_id").tail(MATCHUP_SHARE_K)
                w = min(1.0, len(tail) / float(MATCHUP_SHARE_K))
                base_xg = w * float(tail["expected_goals"].mean()) + (1.0 - w) * league_xg
                base_xga = w * float(tail["expected_goals_conceded"].mean()) + (1.0 - w) * league_xgc
            else:
                base_xg = league_xg
                base_xga = league_xgc
            rates[cid] = {
                "baseline_xg": _round2(base_xg),
                "baseline_xga": _round2(base_xga),
                "home_xg": h_xg,
                "home_xga": h_xga,
                "away_xg": a_xg,
                "away_xga": a_xga,
            }
        else:
            rates[cid] = {
                "baseline_xg": None,
                "baseline_xga": None,
                "home_xg": None,
                "home_xga": None,
                "away_xg": None,
                "away_xga": None,
            }

    matches_by_club_gw: dict[tuple[int, int], list[dict[str, object]]] = {}
    if not df_fixtures.empty and gw_set and "gameweek_id" in df_fixtures.columns:
        fix = df_fixtures.copy()
        fix["gameweek_id"] = pd.to_numeric(fix["gameweek_id"], errors="coerce")
        fix = fix[fix["gameweek_id"].isin(gw_set)].copy()
        sort_cols = [c for c in ("gameweek_id", "kickoff_time", "id") if c in fix.columns]
        if sort_cols:
            fix = fix.sort_values(sort_cols, kind="mergesort")
        for _, row in fix.iterrows():
            gw = int(row["gameweek_id"])
            h_id = int(row["home_club_id"])
            a_id = int(row["away_club_id"])
            h_fdr = modified_fdr(official_fdr(row.get("team_h_difficulty")), True)
            a_fdr = modified_fdr(official_fdr(row.get("team_a_difficulty")), False)

            if has_xg_history and h_id in rates and a_id in rates:
                h_r, a_r = rates[h_id], rates[a_id]
                h_exp_xg = float(h_r["home_xg"]) * float(a_r["away_xga"]) / league_xgc
                h_exp_xga = float(a_r["away_xg"]) * float(h_r["home_xga"]) / league_xg
                h_net_xgd = h_exp_xg - h_exp_xga
                a_exp_xg = float(a_r["away_xg"]) * float(h_r["home_xga"]) / league_xgc
                a_exp_xga = float(h_r["home_xg"]) * float(a_r["away_xga"]) / league_xg
                a_net_xgd = a_exp_xg - a_exp_xga
            else:
                h_exp_xg = h_exp_xga = h_net_xgd = None
                a_exp_xg = a_exp_xga = a_net_xgd = None

            matches_by_club_gw.setdefault((h_id, gw), []).append(
                {
                    "opponent": club_short.get(a_id, "UNK"),
                    "opponent_id": a_id,
                    "is_home": True,
                    "label": f"{club_short.get(a_id, 'UNK')} (H)",
                    "fdr": _round2(h_fdr),
                    "exp_xg": _round2(h_exp_xg),
                    "exp_xga": _round2(h_exp_xga),
                    "net_xgd": _round2(h_net_xgd),
                }
            )
            matches_by_club_gw.setdefault((a_id, gw), []).append(
                {
                    "opponent": club_short.get(h_id, "UNK"),
                    "opponent_id": h_id,
                    "is_home": False,
                    "label": f"{club_short.get(h_id, 'UNK')} (A)",
                    "fdr": _round2(a_fdr),
                    "exp_xg": _round2(a_exp_xg),
                    "exp_xga": _round2(a_exp_xga),
                    "net_xgd": _round2(a_net_xgd),
                }
            )

    clubs_out: list[dict[str, object]] = []
    for cid in sorted(club_short, key=lambda c: club_full[c]):
        r = rates[cid]
        weeks_out: dict[str, dict[str, object]] = {}
        for gw in gw_list:
            ms = matches_by_club_gw.get((cid, gw), [])
            count = len(ms)
            if count == 0:
                weeks_out[str(gw)] = {
                    "count": 0,
                    "matches": [],
                    "fdr": None,
                    "exp_xg": None,
                    "exp_xga": None,
                    "net_xgd": None,
                    "avg_exp_xg": None,
                    "avg_net_xgd": None,
                }
                continue
            fdrs = [float(m["fdr"]) for m in ms if m["fdr"] is not None]
            if has_xg_history:
                xgs = [float(m["exp_xg"]) for m in ms if m["exp_xg"] is not None]
                xgas = [float(m["exp_xga"]) for m in ms if m["exp_xga"] is not None]
                xgds = [float(m["net_xgd"]) for m in ms if m["net_xgd"] is not None]
                sum_xg = sum(xgs) if xgs else None
                avg_xg = (sum_xg / len(xgs)) if (sum_xg is not None and xgs) else None
                avg_xga = (sum(xgas) / len(xgas)) if xgas else None
                sum_xgd = sum(xgds) if xgds else None
                avg_xgd = (sum_xgd / len(xgds)) if (sum_xgd is not None and xgds) else None
            else:
                sum_xg = avg_xg = avg_xga = sum_xgd = avg_xgd = None
            weeks_out[str(gw)] = {
                "count": count,
                "matches": ms,
                "fdr": _round2(sum(fdrs) / len(fdrs)) if fdrs else None,
                "exp_xg": _round2(sum_xg),
                "exp_xga": _round2(avg_xga),
                "net_xgd": _round2(sum_xgd),
                "avg_exp_xg": _round2(avg_xg),
                "avg_net_xgd": _round2(avg_xgd),
            }
        clubs_out.append(
            {
                "club_id": cid,
                "club": club_short[cid],
                "club_full": club_full[cid],
                "baseline_xg": r["baseline_xg"],
                "baseline_xga": r["baseline_xga"],
                "home_xg": _round2(r["home_xg"]),
                "home_xga": _round2(r["home_xga"]),
                "away_xg": _round2(r["away_xg"]),
                "away_xga": _round2(r["away_xga"]),
                "weeks": weeks_out,
                "summary": summarize_club_horizon(weeks_out, gw_list, has_xg_history),
            }
        )

    return {
        "has_xg_history": has_xg_history,
        "league_xg": _round2(league_xg) if has_xg_history else None,
        "league_xgc": _round2(league_xgc) if has_xg_history else None,
        "clubs": clubs_out,
    }

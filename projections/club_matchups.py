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


def _empty_attacking_share() -> dict[str, Any]:
    return {"club_xg": 0.0, "club_xa": 0.0, "club_xgi": 0.0, "fixtures_count": 0, "players": []}


def _int_or_none(val: Any) -> int | None:
    if val is None or pd.isna(val):
        return None
    return int(round(float(val)))


def _match_result(gf: int | None, ga: int | None) -> str | None:
    if gf is None or ga is None:
        return None
    if gf > ga:
        return "W"
    if gf < ga:
        return "L"
    return "D"


def _build_club_attacking_share(
    perf_club_fix: pd.DataFrame,
    current_club_player_ids: set[int] | None,
    fixtures_count: int,
) -> dict[str, Any]:
    """Compute observed attacking shares against the true club total (including departed players)."""
    if perf_club_fix.empty:
        return _empty_attacking_share()
    work = perf_club_fix.copy()
    for col in ("expected_goals", "expected_assists", "goals_scored", "assists", "minutes"):
        if col in work.columns:
            work[col] = pd.to_numeric(work[col], errors="coerce").fillna(0.0)
        else:
            work[col] = 0.0
    club_xg = float(work["expected_goals"].sum())
    club_xa = float(work["expected_assists"].sum())
    club_xgi = club_xg + club_xa

    grouped = (
        work.groupby("player_id", as_index=False)[
            ["expected_goals", "expected_assists", "goals_scored", "assists", "minutes"]
        ]
        .sum()
    )
    players_out: list[dict[str, Any]] = []
    for row in grouped.itertuples(index=False):
        pid = int(row.player_id)
        if current_club_player_ids is not None and pid not in current_club_player_ids:
            continue
        xg = float(row.expected_goals)
        xa = float(row.expected_assists)
        xgi = xg + xa
        goals = int(round(float(row.goals_scored)))
        assists = int(round(float(row.assists)))
        mins = int(round(float(row.minutes)))
        if xgi <= 0 and goals == 0 and assists == 0 and mins == 0:
            continue
        players_out.append({
            "player_id": pid,
            "xg": round(xg, 2),
            "xa": round(xa, 2),
            "xgi": round(xgi, 2),
            "goals": goals,
            "assists": assists,
            "minutes": mins,
            "xg_share": round(100.0 * xg / club_xg, 1) if club_xg > 0 else 0.0,
            "xa_share": round(100.0 * xa / club_xa, 1) if club_xa > 0 else 0.0,
            "xgi_share": round(100.0 * xgi / club_xgi, 1) if club_xgi > 0 else 0.0,
        })
    players_out.sort(key=lambda r: (r["xgi"], r["xg"], r["minutes"]), reverse=True)
    return {
        "club_xg": round(club_xg, 2),
        "club_xa": round(club_xa, 2),
        "club_xgi": round(club_xgi, 2),
        "fixtures_count": fixtures_count,
        "players": players_out,
    }


def _finished_fixture_mask(df_fixtures: pd.DataFrame) -> pd.Series:
    fin_mask = (
        df_fixtures["finished"].fillna(False).astype(bool)
        if "finished" in df_fixtures.columns
        else pd.Series(False, index=df_fixtures.index)
    )
    if "finished_provisional" in df_fixtures.columns:
        fin_mask = fin_mask | df_fixtures["finished_provisional"].fillna(False).astype(bool)
    return fin_mask


def _build_past_fixtures_and_shares(
    club_short: dict[int, str],
    df_fixtures: pd.DataFrame,
    hist: pd.DataFrame,
    club_xg: pd.DataFrame,
    df_players: pd.DataFrame | None,
) -> tuple[dict[int, list[dict[str, Any]]], dict[int, dict[str, dict[str, Any]]]]:
    club_ids = list(club_short)
    past_by_club: dict[int, list[dict[str, Any]]] = {cid: [] for cid in club_ids}
    shares_by_club: dict[int, dict[str, dict[str, Any]]] = {
        cid: {"season": _empty_attacking_share(), "last_6": _empty_attacking_share()}
        for cid in club_ids
    }
    if df_fixtures.empty or hist.empty:
        return past_by_club, shares_by_club

    fin_fix = df_fixtures.loc[_finished_fixture_mask(df_fixtures)].copy()
    if fin_fix.empty:
        return past_by_club, shares_by_club
    sort_cols = [c for c in ("gameweek_id", "kickoff_time", "id") if c in fin_fix.columns]
    if sort_cols:
        fin_fix = fin_fix.sort_values(sort_cols, kind="mergesort")

    xg_lookup: dict[tuple[int, int], tuple[float, float]] = {}
    if not club_xg.empty:
        for r in club_xg.itertuples(index=False):
            xg_lookup[(int(r.fixture_id), int(r.club_id))] = (
                float(r.expected_goals),
                float(r.expected_goals_conceded),
            )

    current_club_players: dict[int, set[int]] | None = None
    if df_players is not None and not df_players.empty and {"id", "club_id"}.issubset(df_players.columns):
        current_club_players = {cid: set() for cid in club_ids}
        for r in df_players[["id", "club_id"]].dropna().itertuples(index=False):
            cid = int(r.club_id)
            if cid in current_club_players:
                current_club_players[cid].add(int(r.id))

    for _, row in fin_fix.iterrows():
        fid = int(row["id"])
        gw = int(row["gameweek_id"]) if pd.notna(row.get("gameweek_id")) else 0
        h_id = int(row["home_club_id"])
        a_id = int(row["away_club_id"])
        h_score = _int_or_none(row.get("team_h_score"))
        a_score = _int_or_none(row.get("team_a_score"))
        if h_id in past_by_club:
            hx = xg_lookup.get((fid, h_id))
            xg, xga = (hx[0], hx[1]) if hx else (None, None)
            past_by_club[h_id].append({
                "gw": gw,
                "fixture_id": fid,
                "opponent": club_short.get(a_id, "UNK"),
                "opponent_id": a_id,
                "is_home": True,
                "label": f"{club_short.get(a_id, 'UNK')} (H)",
                "goals_for": h_score,
                "goals_against": a_score,
                "result": _match_result(h_score, a_score),
                "xg": _round2(xg),
                "xga": _round2(xga),
                "net_xgd": _round2(xg - xga) if (xg is not None and xga is not None) else None,
            })
        if a_id in past_by_club:
            ax = xg_lookup.get((fid, a_id))
            xg, xga = (ax[0], ax[1]) if ax else (None, None)
            past_by_club[a_id].append({
                "gw": gw,
                "fixture_id": fid,
                "opponent": club_short.get(h_id, "UNK"),
                "opponent_id": h_id,
                "is_home": False,
                "label": f"{club_short.get(h_id, 'UNK')} (A)",
                "goals_for": a_score,
                "goals_against": h_score,
                "result": _match_result(a_score, h_score),
                "xg": _round2(xg),
                "xga": _round2(xga),
                "net_xgd": _round2(xg - xga) if (xg is not None and xga is not None) else None,
            })

    hist_by_club = {int(cid): g for cid, g in hist.groupby("club_id")}
    for cid in club_ids:
        club_hist = hist_by_club.get(cid, pd.DataFrame())
        if club_hist.empty:
            continue
        present_fids = set(pd.to_numeric(club_hist["fixture_id"], errors="coerce").dropna().astype(int).tolist())
        all_fids = [int(f["fixture_id"]) for f in past_by_club[cid] if int(f["fixture_id"]) in present_fids]
        last6_fids = set(all_fids[-6:])
        roster = current_club_players.get(cid) if current_club_players is not None else None
        shares_by_club[cid]["season"] = _build_club_attacking_share(
            club_hist[club_hist["fixture_id"].isin(set(all_fids))],
            roster,
            len(all_fids),
        )
        shares_by_club[cid]["last_6"] = _build_club_attacking_share(
            club_hist[club_hist["fixture_id"].isin(last6_fids)],
            roster,
            len(last6_fids),
        )
    return past_by_club, shares_by_club


def build_club_matchup_ratings(
    df_clubs: pd.DataFrame,
    df_fixtures: pd.DataFrame,
    df_perf: pd.DataFrame,
    unfinished_gws: list[int],
    df_players: pd.DataFrame | None = None,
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
    hist_fin = pd.DataFrame()
    club_xg_df = pd.DataFrame()

    required_perf = {"expected_goals", "expected_goals_conceded", "gameweek_id", "fixture_id"}
    if not df_fixtures.empty and not df_perf.empty and required_perf.issubset(df_perf.columns):
        fin_mask = _finished_fixture_mask(df_fixtures)
        fin_ids = set(df_fixtures.loc[fin_mask, "id"].dropna().astype(int).tolist())
        if fin_ids:
            perf_fin = df_perf[pd.to_numeric(df_perf["fixture_id"], errors="coerce").isin(fin_ids)]
            hist = _ensure_club_id(perf_fin, df_fixtures)
            if "club_id" in hist.columns and hist["club_id"].notna().any():
                hist = hist.dropna(subset=["club_id"]).copy()
                hist["club_id"] = hist["club_id"].astype(int)
                hist_fin = hist
                club_xg = _club_fixture_xg(hist)
                club_xg_df = club_xg
                if not club_xg.empty:
                    l_xg = float(club_xg["expected_goals"].mean())
                    l_xgc = float(club_xg["expected_goals_conceded"].mean())
                    if l_xg > 0 and l_xgc > 0:
                        has_xg_history = True
                        league_xg = l_xg
                        league_xgc = l_xgc
                        by_club = {int(cid): g for cid, g in club_xg.groupby("club_id")}

    past_by_club, shares_by_club = _build_past_fixtures_and_shares(
        club_short,
        df_fixtures,
        hist_fin,
        club_xg_df,
        df_players,
    )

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
                "past_fixtures": past_by_club.get(cid, []),
                "attacking_share": shares_by_club.get(
                    cid, {"season": _empty_attacking_share(), "last_6": _empty_attacking_share()}
                ),
            }
        )

    return {
        "has_xg_history": has_xg_history,
        "league_xg": _round2(league_xg) if has_xg_history else None,
        "league_xgc": _round2(league_xgc) if has_xg_history else None,
        "clubs": clubs_out,
    }

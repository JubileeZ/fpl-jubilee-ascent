"""Phase 4: Zero-Lookahead Rolling Backtest, Episode Attribution & Decision Rule (#333)."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import UTC, datetime
import json
import math
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence, cast

import highspy
import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]
for _p in (str(REPO_ROOT), str(SCRIPT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backtesting.replay_state import (  # noqa: E402
    Decision,
    Lineup,
    OutcomeBatch,
    Player,
    ReplayState,
    resolve_lineup_scoring_slots,
    state_hash,
    transition,
    validate_squad,
)
from backtesting.rolling_replay import (  # noqa: E402
    refresh_replay_market,
    solve_lineup_milp,
    validate_decision_legality,
)
from backtesting.season_rules import Chip, get_rules, selling_price  # noqa: E402
from common import (  # type: ignore[import-not-found]  # noqa: E402
    ADMISSIBLE_SEASONS,
    ARTIFACTS_DIR,
    DEFAULT_DECAY_BASE,
    DEFAULT_H10_CACHE_ROOT,
    DEFAULT_SOLVE_SECS,
    POLICY_BY_ID,
    FTPolicySpec,
    default_calendar_for_season,
    deserialize_replay_state,
    extract_decision_from_solution,
    load_h10_season_bundle,
    prepare_h10_season_cache,
    safe_worker_count,
    serialize_replay_state,
    solve_deadline_h10,
    validate_admissible_season,
)
from models.scoring_matrix import Position, event_points  # noqa: E402
from solver.scenarios import ARM_NO_HIT, ARM_STRATEGIC, ARM_UNCONSTRAINED  # noqa: E402

OUT_WEEKLY_CSV = SCRIPT_DIR / "phase4_weekly_log.csv"
OUT_TRAJ_CSV = SCRIPT_DIR / "phase4_trajectory_summary.csv"
OUT_EPISODES_CSV = SCRIPT_DIR / "phase4_episodes.csv"
OUT_VERDICT_CSV = SCRIPT_DIR / "phase4_verdict_summary.csv"
OUT_NOTE = SCRIPT_DIR / "phase4-rolling-backtest.md"

PHASE4_SEED_DIR = REPO_ROOT / ".tmp/agent/ft-policy-validation/phase4_seeds"
PHASE4_CKPT_DIR = REPO_ROOT / ".tmp/agent/ft-policy-validation/phase4_ckpt"
PHASE4_EP_CKPT_DIR = REPO_ROOT / ".tmp/agent/ft-policy-validation/phase4_episodes_ckpt"

_ID_TO_POS: dict[int, Position] = {1: "GK", 2: "D", 3: "M", 4: "F"}

EPISODE_COLUMNS: tuple[str, ...] = (
    "season",
    "seed",
    "arm",
    "alt_policy",
    "t0",
    "tau",
    "length_gws",
    "b_t0",
    "u_t0_alt",
    "C_wait",
    "C_wait_lineup",
    "C_wait_hits_avoided",
    "G_burst",
    "G_burst_lineup",
    "G_burst_hits_avoided",
    "C_wait_plus_G_burst",
    "total_diff",
    "reconciliation_abs_err",
    "is_primary",
)

# K=3 predeclared calendars distributed 4 early, 3 mid, 3 late across seeds 0..9.
PHASE4_SEED_CALENDAR_NAMES: tuple[str, ...] = (
    "early_wildcard",  # seed 0
    "mid_wildcard",    # seed 1
    "late_wildcard",   # seed 2
    "early_wildcard",  # seed 3
    "mid_wildcard",    # seed 4
    "late_wildcard",   # seed 5
    "early_wildcard",  # seed 6
    "mid_wildcard",    # seed 7
    "late_wildcard",   # seed 8
    "early_wildcard",  # seed 9
)


def _num_col(df: pd.DataFrame, name: str) -> np.ndarray:
    if name not in df.columns:
        return np.zeros(len(df), dtype=float)
    series = cast(pd.Series, pd.to_numeric(df[name], errors="coerce"))
    return series.fillna(0.0).to_numpy(dtype=float)


def compute_post_match_xpts_from_frames(
    perf_df: pd.DataFrame,
    players_df: pd.DataFrame,
    *,
    season: str,
) -> dict[int, dict[int, float]]:
    """Compute fixture-level post-match xPts summed to ``gameweek_id -> {player_id: xpts}``."""
    validate_admissible_season(season)
    if perf_df.empty:
        return {}
    pos_sub = cast(pd.DataFrame, players_df[["id", "position_id"]])
    pos_map_raw: dict[int, Position] = {
        int(r["id"]): _ID_TO_POS[int(r["position_id"])]
        for r in pos_sub.to_dict(orient="records")
        if int(r["position_id"]) in _ID_TO_POS
    }
    pids = perf_df["player_id"].astype(int).to_numpy()
    gws = perf_df["gameweek_id"].astype(int).to_numpy()
    mins = _num_col(perf_df, "minutes")
    tot = _num_col(perf_df, "total_points")
    goals = _num_col(perf_df, "goals_scored")
    assists = _num_col(perf_df, "assists")
    cs = _num_col(perf_df, "clean_sheets")
    gc = _num_col(perf_df, "goals_conceded")
    xg = _num_col(perf_df, "expected_goals")
    xa = _num_col(perf_df, "expected_assists")
    xgc = _num_col(perf_df, "expected_goals_conceded")

    out: dict[int, dict[int, float]] = {}
    for idx in range(len(perf_df)):
        pid = int(pids[idx])
        gw = int(gws[idx])
        pos = pos_map_raw.get(pid, cast(Position, "M"))
        m = float(mins[idx])
        g = float(goals[idx])
        a = float(assists[idx])
        c = float(cs[idx])
        conc = float(gc[idx])
        exp_g = float(xg[idx])
        exp_a = float(xa[idx])
        exp_c_val = float(xgc[idx])

        realized_events = (
            event_points("goals", pos, g, rules_version=season)
            + event_points("assists", pos, a, rules_version=season)
            + event_points("clean_sheets", pos, c, rules_version=season)
            + event_points("goals_conceded", pos, conc, rules_version=season)
        )
        cs_prob = math.exp(-max(0.0, exp_c_val)) if m >= 60.0 else 0.0
        exp_cs_pts = event_points("clean_sheets", pos, cs_prob, rules_version=season)
        if pos in ("GK", "D"):
            lam = max(0.0, exp_c_val)
            exp_gc_pts = -(0.5 * lam - 0.25 * (1.0 - math.exp(-2.0 * lam)))
        else:
            exp_gc_pts = 0.0
        xpts = (
            float(tot[idx])
            - realized_events
            + event_points("goals", pos, exp_g, rules_version=season)
            + event_points("assists", pos, exp_a, rules_version=season)
            + exp_cs_pts
            + exp_gc_pts
        )
        gw_dict = out.setdefault(gw, {})
        gw_dict[pid] = gw_dict.get(pid, 0.0) + xpts
    return out


def compute_post_match_xpts_by_gw(season: str) -> dict[int, dict[int, float]]:
    """Load processed archive performances + players for an admissible season and score post-match xPts."""
    validate_admissible_season(season)
    proc_dir = REPO_ROOT / "data/archive" / season / "processed"
    perf_df = pd.read_parquet(proc_dir / "player_performances.parquet")
    players_df = pd.read_parquet(proc_dir / "players.parquet")
    return compute_post_match_xpts_from_frames(perf_df, players_df, season=season)


def score_lineup_post_match_xpts(
    squad: tuple[Player, ...],
    lineup: Lineup,
    outcomes: Mapping[int, Any],
    pm_xpts_map: Mapping[int, float],
    chip: Chip | None,
    *,
    allow_club_overage: bool = False,
) -> tuple[float, float]:
    """Score a lineup on post-match xPts using exact FPL autosubs and captain failover."""
    scoring, cap_pid, cap_mult = resolve_lineup_scoring_slots(
        squad,
        lineup,
        dict(outcomes),
        chip,
        allow_club_overage=allow_club_overage,
    )
    gross = sum(float(pm_xpts_map.get(pid, 0.0)) for pid in scoring)
    cap_inc = float(pm_xpts_map.get(cap_pid, 0.0)) * cap_mult if cap_pid is not None else 0.0
    return gross, cap_inc


def _solve_preseason_gw1_squad(
    wide_df: pd.DataFrame,
    scores: Mapping[int, float],
    *,
    forbidden_squads: Sequence[frozenset[int]] = (),
) -> tuple[tuple[Player, ...], int]:
    """Fast MILP choosing an optimal £100m legal 15-player GW1 squad under objective `scores`."""
    pool = [r for r in wide_df.to_dict(orient="records") if bool(r["purchase_eligible"])]
    pids = [int(r["player_id"]) for r in pool]
    pos_by_id: dict[int, Position] = {int(r["player_id"]): _ID_TO_POS[int(r["position_id"])] for r in pool}
    club_by_id = {int(r["player_id"]): int(r["club_id"]) for r in pool}
    cost_by_id = {int(r["player_id"]): int(r["now_cost"]) for r in pool}

    m = highspy.Highs()
    m.setOptionValue("output_flag", False)
    m.setOptionValue("threads", 1)
    x = {pid: m.addBinary(name=f"x_{pid}") for pid in pids}
    m.addConstr(m.qsum(x[pid] for pid in pids) == 15)
    m.addConstr(m.qsum(cost_by_id[pid] * x[pid] for pid in pids) <= 1000)

    quotas: dict[Position, int] = {"GK": 2, "D": 5, "M": 5, "F": 3}
    for pos, q in quotas.items():
        m.addConstr(m.qsum(x[pid] for pid in pids if pos_by_id[pid] == pos) == q)

    clubs = sorted({club_by_id[pid] for pid in pids})
    for cid in clubs:
        m.addConstr(m.qsum(x[pid] for pid in pids if club_by_id[pid] == cid) <= 3)

    for prev_set in forbidden_squads:
        m.addConstr(m.qsum(x[pid] for pid in prev_set if pid in x) <= 13)

    m.maximize(m.qsum(float(scores[pid]) * x[pid] for pid in pids))
    m.run()
    sol = m.getSolution()
    chosen_ids = sorted(pid for pid in pids if float(sol.col_value[x[pid].index]) > 0.5)
    squad = tuple(
        Player(
            player_id=pid,
            position=pos_by_id[pid],
            club=club_by_id[pid],
            purchase=cost_by_id[pid],
            market=cost_by_id[pid],
            purchase_eligible=True,
        )
        for pid in chosen_ids
    )
    validate_squad(squad)
    bank = 1000 - sum(p.purchase for p in squad)
    return squad, bank


def generate_causal_gw1_seeds(
    season: str,
    gw1_wide: pd.DataFrame,
    *,
    n_seeds: int = 10,
    cache_dir: Path = PHASE4_SEED_DIR,
) -> list[tuple[ReplayState, tuple[tuple[int, Chip], ...]]]:
    """Generate `n_seeds` distinct legal £100m GW1 ReplayStates + predeclared K=3 chip calendars."""
    validate_admissible_season(season)
    rules = get_rules(season)
    cache_dir.mkdir(parents=True, exist_ok=True)
    seed_cache_path = cache_dir / f"{season}_gw1_seeds_{n_seeds}.json"

    if seed_cache_path.is_file():
        payload = json.loads(seed_cache_path.read_text(encoding="utf-8"))
        restored: list[tuple[ReplayState, tuple[tuple[int, Chip], ...]]] = []
        for item in payload:
            st = deserialize_replay_state(item["state"])
            cal = cast(tuple[tuple[int, Chip], ...], tuple((int(g), cast(Chip, str(c))) for g, c in item["calendar"]))
            restored.append((st, cal))
        if len(restored) == n_seeds:
            return restored

    pts_cols = [f"{w}_Pts" for w in range(1, 11) if f"{w}_Pts" in gw1_wide.columns]
    base_scores: dict[int, float] = {}
    for rec in gw1_wide.to_dict(orient="records"):
        pid = int(rec["player_id"])
        val = sum((DEFAULT_DECAY_BASE ** idx) * float(rec[col]) for idx, col in enumerate(pts_cols))
        base_scores[pid] = val

    out: list[tuple[ReplayState, tuple[tuple[int, Chip], ...]]] = []
    seen_squads: list[frozenset[int]] = []
    for seed in range(n_seeds):
        if seed == 0:
            scores = base_scores
            squad, bank = _solve_preseason_gw1_squad(gw1_wide, scores)
        else:
            rng = np.random.default_rng(10000 + seed)
            mult = {
                pid: float(np.clip(rng.normal(1.0, 0.14), 0.45, 1.85))
                for pid in base_scores
            }
            scores = {pid: val * mult[pid] for pid, val in base_scores.items()}
            squad, bank = _solve_preseason_gw1_squad(gw1_wide, scores, forbidden_squads=seen_squads)
        seen_squads.append(frozenset(p.player_id for p in squad))
        cal_name = PHASE4_SEED_CALENDAR_NAMES[seed % len(PHASE4_SEED_CALENDAR_NAMES)]
        cal = default_calendar_for_season(season, cal_name)
        st = ReplayState(
            rules_version=season,
            squad=squad,
            bank=bank,
            rules_id=rules.rules_id,
            deadline=1,
            free_transfers=0,
        )
        out.append((st, cal))

    serial = [
        {
            "seed": idx,
            "state": serialize_replay_state(st),
            "calendar": [[int(g), str(c)] for g, c in cal],
        }
        for idx, (st, cal) in enumerate(out)
    ]
    seed_cache_path.write_text(json.dumps(serial, indent=2), encoding="utf-8")
    return out


def _solve_and_step_deadline(
    state: ReplayState,
    gw: int,
    wide_df: pd.DataFrame,
    outcome_batch: OutcomeBatch,
    pm_map: Mapping[int, float],
    *,
    policy: FTPolicySpec,
    arm: str,
    chip_calendar: Sequence[tuple[int, Chip]],
    secs: int = DEFAULT_SOLVE_SECS,
) -> tuple[ReplayState, dict[str, Any]]:
    """Solve one causal deadline `gw`, score realized + post-match xPts + ex-ante GW1, and transition."""
    refreshed = refresh_replay_market(state, wide_df)
    rules = get_rules(refreshed.rules_version)
    outcomes_dict = dict(outcome_batch.outcomes)
    cal_map = dict(chip_calendar)

    if gw == 1:
        if cal_map.get(1) in ("wildcard", "free_hit"):
            raise ValueError("GW1 cannot use wildcard or free_hit in causal K=3 calendar")
        gw_xp = {p.player_id: float(wide_df.loc[wide_df["player_id"] == p.player_id, "1_Pts"].iloc[0]) for p in refreshed.squad}
        lineup = solve_lineup_milp(refreshed.squad, gw_xp, allow_club_overage=False)
        decision = Decision(
            transfers=(),
            lineup=lineup,
            expected_state_hash=state_hash(refreshed),
            issued_deadline=1,
            chip=cal_map.get(1),
        )
        validate_decision_legality(refreshed, decision)
        cert_flag = True
        cert_label = "certified"
        abs_gap = 0.0
        rel_gap = 0.0
    else:
        res = solve_deadline_h10(
            refreshed,
            wide_df,
            policy=policy,
            arm=arm,
            chip_calendar=chip_calendar,
            secs=secs,
        )
        if not res["feasible"]:
            raise RuntimeError(
                f"Phase 4 infeasible solve at {refreshed.rules_version} GW{gw} arm={arm} pol={policy.config_id}: {res.get('error')}"
            )
        sol = res["sol"]
        decision = extract_decision_from_solution(refreshed, sol, wide_df)
        cert_flag = bool(sol["solver_certified"])
        cert_label = str(sol["solver_certification_label"])
        abs_gap = float(sol["solver_actual_abs_gap"])
        rel_gap = float(sol["solver_rel_gap"])

    t_res = transition(refreshed, decision, outcome_batch)
    hit_pts = float(t_res.hit)

    # Effective squad for scoring (after transfers or FH temporary squad)
    if decision.transfers:
        from backtesting.replay_state import transfer_squad

        eff_squad, _ = transfer_squad(
            refreshed.squad,
            refreshed.bank,
            decision.transfers,
            allow_pre_transfer_club_overage=gw > 1,
        )
    else:
        eff_squad = refreshed.squad

    pm_gross, pm_cap_inc = score_lineup_post_match_xpts(
        eff_squad,
        decision.lineup,
        outcomes_dict,
        pm_map,
        decision.chip,
        allow_club_overage=(gw > 1 and not decision.transfers and decision.chip != "free_hit"),
    )
    pm_lineup_xpts = float(pm_gross + pm_cap_inc)
    pm_net = float(pm_lineup_xpts - hit_pts)

    wide_sub = cast(pd.DataFrame, wide_df[["player_id", f"{gw}_Pts"]])
    wide_rows = {int(r["player_id"]): float(r[f"{gw}_Pts"]) for r in wide_sub.to_dict(orient="records")}
    if decision.chip == "bench_boost":
        exante_gross = sum(wide_rows.get(pid, 0.0) for pid in decision.lineup.starters + decision.lineup.bench)
    else:
        exante_gross = sum(wide_rows.get(pid, 0.0) for pid in decision.lineup.starters)
    cap_mult = 2.0 if decision.chip == "triple_captain" else 1.0
    exante_gw1_net = float(exante_gross + cap_mult * wide_rows.get(decision.lineup.captain, 0.0) - hit_pts)

    u_t = len(decision.transfers) if decision.chip not in ("wildcard", "free_hit") else 0
    h_t = int(round(hit_pts / 4.0))
    b_t = int(refreshed.free_transfers)
    is_non_chip_ft = gw >= 2 and decision.chip not in ("wildcard", "free_hit")
    ft_wasted = (
        max(0, max(b_t - u_t, 0) + 1 - rules.free_transfer_cap)
        if (is_non_chip_ft and gw < 38 and not (rules.afcon_gw15_topup and gw == 15))
        else 0
    )

    team_value = int(refreshed.bank + sum(p.market for p in refreshed.squad))
    sell_value = int(refreshed.bank + sum(selling_price(p.purchase, p.market) for p in refreshed.squad))

    step = {
        "gw": int(gw),
        "b_t": b_t,
        "u_t": int(u_t),
        "h_t": h_t,
        "chip": decision.chip or "",
        "hit_pts": hit_pts,
        "realized_gross": float(t_res.gross + t_res.captain_increment),
        "realized_net": float(t_res.net),
        "pm_lineup_xpts": pm_lineup_xpts,
        "pm_net": pm_net,
        "exante_gw1_net": exante_gw1_net,
        "ft_wasted_cap": int(ft_wasted),
        "b_after": int(t_res.state.free_transfers),
        "team_value": team_value,
        "sell_value": sell_value,
        "certified": cert_flag,
        "status": cert_label,
        "abs_gap": abs_gap,
        "rel_gap": rel_gap,
        "pre_state_hash": state_hash(refreshed),
    }
    return t_res.state, step


def run_single_trajectory(
    *,
    season: str,
    seed: int,
    arm: str,
    policy: FTPolicySpec,
    init_state: ReplayState,
    chip_calendar: Sequence[tuple[int, Chip]],
    wide_by_gw: Mapping[int, pd.DataFrame],
    outcomes_by_gw: Mapping[int, OutcomeBatch],
    pm_by_gw: Mapping[int, Mapping[int, float]],
    ckpt_dir: Path = PHASE4_CKPT_DIR,
) -> dict[str, Any]:
    """Run (or resume from JSON checkpoint) one full GW1..38 causal trajectory."""
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    ckpt_path = ckpt_dir / f"{season}_s{seed:02d}_{arm}_{policy.config_id}.json"
    if ckpt_path.is_file():
        return cast(dict[str, Any], json.loads(ckpt_path.read_text(encoding="utf-8")))

    state = init_state
    steps: list[dict[str, Any]] = []
    pre_states: dict[str, Any] = {}
    for gw in range(1, 39):
        refreshed = refresh_replay_market(state, wide_by_gw[gw])
        pre_states[str(gw)] = serialize_replay_state(refreshed)
        state, step = _solve_and_step_deadline(
            refreshed,
            gw,
            wide_by_gw[gw],
            outcomes_by_gw[gw],
            pm_by_gw.get(gw, {}),
            policy=policy,
            arm=arm,
            chip_calendar=chip_calendar,
        )
        steps.append(step)

    payload = {
        "season": season,
        "seed": int(seed),
        "arm": arm,
        "policy_id": policy.config_id,
        "calendar": [[int(g), str(c)] for g, c in chip_calendar],
        "steps": steps,
        "pre_states": pre_states,
    }
    ckpt_path.write_text(json.dumps(payload), encoding="utf-8")
    return payload


def summarize_trajectory_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Compute required trajectory-level metrics from GW1..38 weekly steps."""
    steps = list(payload["steps"])
    by_gw = {int(s["gw"]): s for s in steps}
    non_chip_gws = [s for s in steps if int(s["gw"]) >= 2 and not s["chip"]]
    enter_ge4 = [s for s in non_chip_gws if int(s["b_t"]) >= 4]
    eligible_burst = [s for s in non_chip_gws if int(s["b_t"]) >= 3]
    conv_burst = [s for s in eligible_burst if int(s["u_t"]) >= 3]

    gw38 = by_gw[38]
    rem_ft_38 = max(0, int(gw38["b_t"]) - int(gw38["u_t"])) if gw38["chip"] not in ("wildcard", "free_hit") else 0
    unspent_gt1_38 = max(0, rem_ft_38 - 1)

    return {
        "season": str(payload["season"]),
        "seed": int(payload["seed"]),
        "arm": str(payload["arm"]),
        "policy_id": str(payload["policy_id"]),
        "realized_net_total": float(sum(float(s["realized_net"]) for s in steps)),
        "pm_net_total": float(sum(float(s["pm_net"]) for s in steps)),
        "pm_lineup_total": float(sum(float(s["pm_lineup_xpts"]) for s in steps)),
        "exante_gw1_net_total": float(sum(float(s["exante_gw1_net"]) for s in steps)),
        "hit_pts_total": float(sum(float(s["hit_pts"]) for s in steps)),
        "transfers_total": int(sum(int(s["u_t"]) for s in steps)),
        "ft_wasted_cap": int(sum(int(s["ft_wasted_cap"]) for s in steps)),
        "remaining_ft_gw38": int(rem_ft_38),
        "unspent_ft_gt1_gw38": int(unspent_gt1_38),
        "share_gws_enter_ge4_ft": float(len(enter_ge4) / max(1, len(non_chip_gws))),
        "n_eligible_ge3_ft": int(len(eligible_burst)),
        "n_conv_ge3_transfers": int(len(conv_burst)),
        "conv_ge3_transfers": float(len(conv_burst) / max(1, len(eligible_burst))) if eligible_burst else 0.0,
        "gw19_team_value": int(by_gw[19]["team_value"]),
        "gw19_sell_value": int(by_gw[19]["sell_value"]),
        "gw30_team_value": int(by_gw[30]["team_value"]),
        "gw30_sell_value": int(by_gw[30]["sell_value"]),
        "n_certified_solves": int(sum(1 for s in steps if bool(s["certified"]))),
        "n_time_capped_solves": int(sum(1 for s in steps if str(s["status"]) == "time_capped_uncertified")),
    }


def _episode_horizon_end(leg_steps: Mapping[int, Mapping[str, Any]], t0: int) -> int:
    """Return stopping horizon `tau = min(first t > t0 with legacy b_t <= 2, t0 + 6, 38)`."""
    upper = min(t0 + 6, 38)
    for t in range(t0 + 1, upper + 1):
        if int(leg_steps[t]["b_t"]) <= 2:
            return t
    return upper


def compute_episode_attribution(
    *,
    t0: int,
    leg_steps: Mapping[int, Mapping[str, Any]],
    alt_steps: Mapping[int, Mapping[str, Any]],
) -> dict[str, Any]:
    """Compute exact C_wait and G_burst over `t0..tau` from legacy's perspective without double-counting."""
    tau = _episode_horizon_end(leg_steps, t0)

    c_wait = 0.0
    c_wait_lineup = 0.0
    c_wait_hits_avoided = 0.0
    g_burst = 0.0
    g_burst_lineup = 0.0
    g_burst_hits_avoided = 0.0
    total_diff = 0.0

    for t in range(t0, tau + 1):
        ls = leg_steps[t]
        alts = alt_steps[t]
        lineup_diff = float(ls["pm_lineup_xpts"]) - float(alts["pm_lineup_xpts"])
        hits_diff = float(alts["hit_pts"]) - float(ls["hit_pts"])  # hits avoided by leg vs alt
        net_diff = float(ls["pm_net"]) - float(alts["pm_net"])
        total_diff += net_diff
        if int(ls["u_t"]) <= 1:
            c_wait += net_diff
            c_wait_lineup += lineup_diff
            c_wait_hits_avoided += hits_diff
        else:
            g_burst += net_diff
            g_burst_lineup += lineup_diff
            g_burst_hits_avoided += hits_diff

    rec_err = abs((c_wait + g_burst) - total_diff)
    if rec_err > 1e-9:
        raise AssertionError(f"Episode hit double-counting error at t0={t0}: {rec_err}")

    return {
        "t0": int(t0),
        "tau": int(tau),
        "length_gws": int(tau - t0 + 1),
        "b_t0": int(leg_steps[t0]["b_t"]),
        "u_t0_alt": int(alt_steps[t0]["u_t"]),
        "C_wait": float(c_wait),
        "C_wait_lineup": float(c_wait_lineup),
        "C_wait_hits_avoided": float(c_wait_hits_avoided),
        "G_burst": float(g_burst),
        "G_burst_lineup": float(g_burst_lineup),
        "G_burst_hits_avoided": float(g_burst_hits_avoided),
        "C_wait_plus_G_burst": float(c_wait + g_burst),
        "total_diff": float(total_diff),
        "reconciliation_abs_err": float(rec_err),
    }


def extract_episodes_for_pair(
    *,
    leg_payload: Mapping[str, Any],
    alt_payload: Mapping[str, Any],
    wide_by_gw: Mapping[int, pd.DataFrame],
    outcomes_by_gw: Mapping[int, OutcomeBatch],
    pm_by_gw: Mapping[int, Mapping[int, float]],
    ep_ckpt_dir: Path = PHASE4_EP_CKPT_DIR,
) -> list[dict[str, Any]]:
    """Run common-state counterfactual episode branches wherever LEGACY_S0 rolls and alt spends."""
    ep_ckpt_dir.mkdir(parents=True, exist_ok=True)
    season = str(leg_payload["season"])
    seed = int(leg_payload["seed"])
    arm = str(leg_payload["arm"])
    alt_id = str(alt_payload["policy_id"])
    alt_policy = POLICY_BY_ID[alt_id]
    cal = cast(tuple[tuple[int, Chip], ...], tuple((int(g), cast(Chip, str(c))) for g, c in leg_payload["calendar"]))

    ep_cache_path = ep_ckpt_dir / f"{season}_s{seed:02d}_{arm}_{alt_id}_episodes.json"
    if ep_cache_path.is_file():
        return cast(list[dict[str, Any]], json.loads(ep_cache_path.read_text(encoding="utf-8")))

    leg_steps = {int(s["gw"]): s for s in leg_payload["steps"]}
    alt_full_steps = {int(s["gw"]): s for s in alt_payload["steps"]}

    raw_episodes: list[dict[str, Any]] = []
    for t0 in range(2, 39):
        ls0 = leg_steps[t0]
        if int(ls0["u_t"]) != 0 or ls0["chip"] in ("wildcard", "free_hit"):
            continue

        tau = _episode_horizon_end(leg_steps, t0)

        # Reuse main alt trajectory if pre-state at t0 matches identically
        branch_steps: dict[int, dict[str, Any]] = {}
        state_t0 = deserialize_replay_state(leg_payload["pre_states"][str(t0)])
        if alt_full_steps[t0]["pre_state_hash"] == ls0["pre_state_hash"]:
            first_alt_step = alt_full_steps[t0]
            if int(first_alt_step["u_t"]) < 1:
                continue
            for t in range(t0, tau + 1):
                branch_steps[t] = alt_full_steps[t]
        else:
            st_cur, step0 = _solve_and_step_deadline(
                state_t0,
                t0,
                wide_by_gw[t0],
                outcomes_by_gw[t0],
                pm_by_gw.get(t0, {}),
                policy=alt_policy,
                arm=arm,
                chip_calendar=cal,
            )
            if int(step0["u_t"]) < 1:
                continue
            branch_steps[t0] = step0
            for t in range(t0 + 1, tau + 1):
                st_cur, step_t = _solve_and_step_deadline(
                    st_cur,
                    t,
                    wide_by_gw[t],
                    outcomes_by_gw[t],
                    pm_by_gw.get(t, {}),
                    policy=alt_policy,
                    arm=arm,
                    chip_calendar=cal,
                )
                branch_steps[t] = step_t

        attr = compute_episode_attribution(t0=t0, leg_steps=leg_steps, alt_steps=branch_steps)
        raw_episodes.append(
            {
                "season": season,
                "seed": seed,
                "arm": arm,
                "alt_policy": alt_id,
                **attr,
            }
        )

    prev_tau = 0
    for ep in raw_episodes:
        is_prim = int(ep["t0"]) > prev_tau
        ep["is_primary"] = is_prim
        if is_prim:
            prev_tau = int(ep["tau"])

    ep_cache_path.write_text(json.dumps(raw_episodes), encoding="utf-8")
    return raw_episodes


def evaluate_decision_criteria(
    weekly_df: pd.DataFrame,
    ep_df: pd.DataFrame,
    *,
    arm: str,
    alt_policy: str,
    legacy_policy: str = "LEGACY_S0",
    block_len: int = 5,
    bootstrap_reps: int = 10_000,
    seed_rng: int = 20261214,
) -> dict[str, Any]:
    """Evaluate all 3 joint win criteria + 2-level paired block+cluster bootstrap CIs."""
    sub_arm = cast(pd.DataFrame, weekly_df[weekly_df["arm"] == arm])
    seasons = sorted(sub_arm["season"].unique().tolist())
    seeds = sorted(int(s) for s in sub_arm["seed"].unique().tolist())
    n_seasons = len(seasons)
    n_seeds = len(seeds)
    if n_seasons == 0 or n_seeds == 0:
        raise ValueError(f"No weekly rows found for arm={arm!r}, alt_policy={alt_policy!r}")

    pm_diff_mat = np.zeros((n_seasons, n_seeds, 38), dtype=float)
    real_totals: list[float] = []
    hits_totals: list[float] = []
    lineup_totals: list[float] = []

    leg_indexed = cast(pd.DataFrame, sub_arm[sub_arm["policy_id"] == legacy_policy]).set_index(["season", "seed", "gw"])
    alt_indexed = cast(pd.DataFrame, sub_arm[sub_arm["policy_id"] == alt_policy]).set_index(["season", "seed", "gw"])

    for si, season in enumerate(seasons):
        for ki, sd in enumerate(seeds):
            d_real = 0.0
            d_hits = 0.0
            d_lineup = 0.0
            for gw in range(1, 39):
                la = alt_indexed.loc[(season, sd, gw)]
                ll = leg_indexed.loc[(season, sd, gw)]
                pm_diff_mat[si, ki, gw - 1] = float(la["pm_net"]) - float(ll["pm_net"])
                d_real += float(la["realized_net"]) - float(ll["realized_net"])
                d_hits += float(la["hit_pts"]) - float(ll["hit_pts"])
                d_lineup += float(la["pm_lineup_xpts"]) - float(ll["pm_lineup_xpts"])
            real_totals.append(d_real)
            hits_totals.append(d_hits)
            lineup_totals.append(d_lineup)

    mean_pm_net = float(pm_diff_mat.sum(axis=2).mean())
    mean_real_net = float(np.mean(real_totals))
    mean_hits = float(np.mean(hits_totals))
    mean_lineup = float(np.mean(lineup_totals))

    # Primary: two-level paired block+cluster bootstrap (shared L=5 GW moving blocks within each season + paired seed draws)
    rng = np.random.default_rng(seed_rng)
    n_blocks = (38 + block_len - 1) // block_len
    boot_primary = np.zeros(bootstrap_reps, dtype=float)
    offsets = np.arange(block_len)[None, :]
    for b in range(bootstrap_reps):
        seed_draw = rng.integers(0, n_seeds, size=n_seeds)
        season_sum = 0.0
        for si in range(n_seasons):
            starts = rng.integers(0, 38, size=n_blocks)
            gw_idx = ((starts[:, None] + offsets) % 38).ravel()[:38]
            season_sum += float(pm_diff_mat[si][:, gw_idx][seed_draw, :].sum(axis=1).mean())
        boot_primary[b] = season_sum / float(n_seasons)
    ci_low_p, ci_high_p = (float(x) for x in np.percentile(boot_primary, [5.0, 95.0]))

    # Secondary: 20-trajectory paired seed bootstrap
    traj_pm = pm_diff_mat.sum(axis=2).ravel()
    traj_idx = rng.integers(0, len(traj_pm), size=(bootstrap_reps, len(traj_pm)))
    boot_traj = traj_pm[traj_idx].mean(axis=1)
    ci_low_t, ci_high_t = (float(x) for x in np.percentile(boot_traj, [5.0, 95.0]))

    crit1_pass = (mean_pm_net >= 3.0) and (ci_low_p > 0.0)
    crit2_real_pass = mean_real_net >= -2.0
    if mean_lineup <= 0.0:
        crit2_hit_eff_pass = mean_hits <= 0.0
    else:
        crit2_hit_eff_pass = mean_hits < 0.5 * mean_lineup
    crit2_pass = crit2_real_pass and crit2_hit_eff_pass

    if not ep_df.empty:
        ep_sub = cast(
            pd.DataFrame,
            ep_df[
                (ep_df["arm"] == arm)
                & (ep_df["alt_policy"] == alt_policy)
                & (ep_df["is_primary"].astype(bool))
                & (ep_df["b_t0"] >= 2)
            ],
        )
    else:
        ep_sub = pd.DataFrame()
    n_prim_b2 = int(len(ep_sub))
    mean_ep_b2 = float(np.mean(ep_sub["C_wait_plus_G_burst"].to_numpy(dtype=float))) if n_prim_b2 else float("nan")
    crit3_pass = (n_prim_b2 > 0) and (mean_ep_b2 < 0.0)

    if crit1_pass and crit2_pass and crit3_pass:
        verdict = "PASS"
    elif (not crit2_pass) or (ci_high_p < 0.0) or ((mean_pm_net <= 0.0) and (n_prim_b2 > 0) and (mean_ep_b2 >= 0.0)):
        verdict = "FAIL"
    else:
        verdict = "INCONCLUSIVE"

    n_alt_solves = int(len(sub_arm[sub_arm["policy_id"] == alt_policy]))
    n_leg_solves = int(len(sub_arm[sub_arm["policy_id"] == legacy_policy]))
    n_alt_cert = int(np.sum(cast(pd.DataFrame, sub_arm[sub_arm["policy_id"] == alt_policy])["certified"].to_numpy(dtype=bool)))
    n_leg_cert = int(np.sum(cast(pd.DataFrame, sub_arm[sub_arm["policy_id"] == legacy_policy])["certified"].to_numpy(dtype=bool)))

    return {
        "arm": arm,
        "alt_policy": alt_policy,
        "legacy_policy": legacy_policy,
        "n_trajectories": int(n_seasons * n_seeds),
        "mean_delta_pm_net": round(mean_pm_net, 4),
        "ci90_low_primary": round(ci_low_p, 4),
        "ci90_high_primary": round(ci_high_p, 4),
        "ci90_low_traj20": round(ci_low_t, 4),
        "ci90_high_traj20": round(ci_high_t, 4),
        "mean_delta_realized_net": round(mean_real_net, 4),
        "mean_delta_lineup_xpts": round(mean_lineup, 4),
        "mean_delta_hits": round(mean_hits, 4),
        "n_primary_episodes_b2": n_prim_b2,
        "mean_episode_diff_b2": round(mean_ep_b2, 4) if math.isfinite(mean_ep_b2) else float("nan"),
        "crit1_pass": bool(crit1_pass),
        "crit2_real_pass": bool(crit2_real_pass),
        "crit2_hit_eff_pass": bool(crit2_hit_eff_pass),
        "crit2_pass": bool(crit2_pass),
        "crit3_pass": bool(crit3_pass),
        "verdict": verdict,
        "alt_cert_rate": round(float(n_alt_cert / max(1, n_alt_solves)), 4),
        "leg_cert_rate": round(float(n_leg_cert / max(1, n_leg_solves)), 4),
    }


def _trajectory_worker(task: tuple[str, int, str, str, dict[str, Any], list[list[Any]], str]) -> dict[str, Any]:
    season, seed, arm, policy_id, init_dict, cal_list, cache_root_str = task
    cache_root = Path(cache_root_str)
    _, wide_by_gw, outcomes_by_gw, _ = load_h10_season_bundle(season, cache_root=cache_root)
    pm_by_gw = compute_post_match_xpts_by_gw(season)
    init_state = deserialize_replay_state(init_dict)
    cal = cast(tuple[tuple[int, Chip], ...], tuple((int(g), cast(Chip, str(c))) for g, c in cal_list))
    return run_single_trajectory(
        season=season,
        seed=seed,
        arm=arm,
        policy=POLICY_BY_ID[policy_id],
        init_state=init_state,
        chip_calendar=cal,
        wide_by_gw=wide_by_gw,
        outcomes_by_gw=outcomes_by_gw,
        pm_by_gw=pm_by_gw,
    )


def _episode_worker(task: tuple[str, int, str, str, str]) -> list[dict[str, Any]]:
    season, seed, arm, alt_id, cache_root_str = task
    cache_root = Path(cache_root_str)
    _, wide_by_gw, outcomes_by_gw, _ = load_h10_season_bundle(season, cache_root=cache_root)
    pm_by_gw = compute_post_match_xpts_by_gw(season)
    leg_path = PHASE4_CKPT_DIR / f"{season}_s{seed:02d}_{arm}_LEGACY_S0.json"
    alt_path = PHASE4_CKPT_DIR / f"{season}_s{seed:02d}_{arm}_{alt_id}.json"
    leg_payload = json.loads(leg_path.read_text(encoding="utf-8"))
    alt_payload = json.loads(alt_path.read_text(encoding="utf-8"))
    return extract_episodes_for_pair(
        leg_payload=leg_payload,
        alt_payload=alt_payload,
        wide_by_gw=wide_by_gw,
        outcomes_by_gw=outcomes_by_gw,
        pm_by_gw=pm_by_gw,
    )


def _resolve_leaner_policy_id(cli_leaner: str | None) -> str:
    if cli_leaner:
        return cli_leaner
    sum_path = ARTIFACTS_DIR / "phase3_sensitivity_summary.csv"
    if sum_path.is_file():
        df = pd.read_csv(sum_path)
        sel = cast(pd.DataFrame, df[df["selected_for_phase4_leaner"].astype(bool)])
        if not sel.empty:
            return str(sel["policy_id"].iloc[0])
    return "S1_cap_at_3_u15"


def format_phase4_summary_tables(traj_df: pd.DataFrame, ep_df: pd.DataFrame) -> dict[str, str]:
    """Render shared trajectory, primary episode, b_t0>=2 episode, and per-season markdown tables."""
    traj_agg = (
        traj_df.groupby(["arm", "policy_id"], as_index=False)
        .agg(
            n_traj=("seed", "count"),
            mean_realized=("realized_net_total", "mean"),
            mean_pm_net=("pm_net_total", "mean"),
            mean_exante=("exante_gw1_net_total", "mean"),
            mean_hits=("hit_pts_total", "mean"),
            mean_wasted=("ft_wasted_cap", "mean"),
            mean_gw38_gt1=("unspent_ft_gt1_gw38", "mean"),
            mean_ge4_share=("share_gws_enter_ge4_ft", "mean"),
            mean_conv_ge3=("conv_ge3_transfers", "mean"),
            mean_gw19_val=("gw19_team_value", "mean"),
            mean_gw19_sell=("gw19_sell_value", "mean"),
            mean_gw30_val=("gw30_team_value", "mean"),
            mean_gw30_sell=("gw30_sell_value", "mean"),
            cert_solves=("n_certified_solves", "sum"),
            time_capped=("n_time_capped_solves", "sum"),
        )
        .round(3)
    )
    traj_md = traj_agg.to_markdown(index=False)

    ep_prim = cast(pd.DataFrame, ep_df[ep_df["is_primary"].astype(bool)]) if not ep_df.empty else pd.DataFrame()
    ep_md = (
        ep_prim.groupby(["arm", "alt_policy"], as_index=False)
        .agg(
            n_primary=("t0", "count"),
            mean_C_wait=("C_wait", "mean"),
            mean_G_burst=("G_burst", "mean"),
            mean_total=("C_wait_plus_G_burst", "mean"),
        )
        .round(3)
        .to_markdown(index=False)
        if not ep_prim.empty
        else "_no primary episodes triggered_"
    )
    ep_b2 = cast(pd.DataFrame, ep_prim[ep_prim["b_t0"] >= 2]) if not ep_prim.empty else pd.DataFrame()
    ep_b2_md = (
        ep_b2.groupby(["arm", "alt_policy"], as_index=False)
        .agg(
            n_primary_b2=("t0", "count"),
            mean_C_wait=("C_wait", "mean"),
            mean_G_burst=("G_burst", "mean"),
            mean_total=("C_wait_plus_G_burst", "mean"),
        )
        .round(3)
        .to_markdown(index=False)
        if not ep_b2.empty
        else "_no primary b_t0>=2 episodes triggered_"
    )
    leg_traj = cast(pd.DataFrame, traj_df[traj_df["policy_id"] == "LEGACY_S0"])
    alt_traj = cast(pd.DataFrame, traj_df[traj_df["policy_id"] != "LEGACY_S0"])
    if not leg_traj.empty and not alt_traj.empty:
        merged_seasons = alt_traj.merge(
            leg_traj[["arm", "season", "seed", "pm_net_total", "realized_net_total", "hit_pts_total"]],
            on=["arm", "season", "seed"],
            suffixes=("_alt", "_leg"),
        ).rename(columns={"policy_id": "alt_policy"})
        merged_seasons["delta_pm_net"] = merged_seasons["pm_net_total_alt"] - merged_seasons["pm_net_total_leg"]
        merged_seasons["delta_realized_net"] = (
            merged_seasons["realized_net_total_alt"] - merged_seasons["realized_net_total_leg"]
        )
        merged_seasons["delta_hits"] = merged_seasons["hit_pts_total_alt"] - merged_seasons["hit_pts_total_leg"]
        season_md = (
            merged_seasons.groupby(["arm", "alt_policy", "season"], as_index=False)
            .agg(
                mean_delta_pm_net=("delta_pm_net", "mean"),
                mean_delta_realized_net=("delta_realized_net", "mean"),
                mean_delta_hits=("delta_hits", "mean"),
            )
            .round(3)
            .to_markdown(index=False)
        )
    else:
        season_md = "_none_"
    return {"traj_md": traj_md, "ep_md": ep_md, "ep_b2_md": ep_b2_md, "season_md": season_md}


def run_trajectory_batch(
    seeds_by_season: Mapping[str, Sequence[tuple[ReplayState, tuple[tuple[int, Chip], ...]]]],
    *,
    arm: str,
    policy_ids: Sequence[str],
    cache_root: Path,
    eff_workers: int,
    log_prefix: str = "phase4",
) -> list[dict[str, Any]]:
    """Run paired GW1..38 trajectories in parallel for one arm across `policy_ids`."""
    tasks = [
        (
            season,
            seed_idx,
            arm,
            pol_id,
            serialize_replay_state(init_st),
            [[int(g), str(c)] for g, c in cal],
            str(cache_root),
        )
        for season in sorted(ADMISSIBLE_SEASONS)
        for seed_idx, (init_st, cal) in enumerate(seeds_by_season[season])
        for pol_id in policy_ids
    ]
    results: list[dict[str, Any]] = []
    if eff_workers > 1 and len(tasks) > 1:
        with ProcessPoolExecutor(max_workers=eff_workers) as pool:
            futs = [pool.submit(_trajectory_worker, t) for t in tasks]
            for idx, fut in enumerate(as_completed(futs), start=1):
                results.append(fut.result())
                if idx % 10 == 0 or idx == len(tasks):
                    print(f"[{log_prefix}:{arm}] trajectories {idx}/{len(tasks)} done", flush=True)
    else:
        for t in tasks:
            results.append(_trajectory_worker(t))
    return results


def flatten_trajectory_payloads(payloads: Sequence[Mapping[str, Any]]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Flatten trajectory payloads into sorted `(weekly_df, traj_df)` frames."""
    weekly_rows: list[dict[str, Any]] = []
    traj_rows: list[dict[str, Any]] = []
    for pl in payloads:
        traj_rows.append(summarize_trajectory_payload(pl))
        for st in pl["steps"]:
            weekly_rows.append(
                {
                    "season": pl["season"],
                    "seed": pl["seed"],
                    "arm": pl["arm"],
                    "policy_id": pl["policy_id"],
                    **st,
                }
            )
    weekly_df = pd.DataFrame(weekly_rows).sort_values(["arm", "policy_id", "season", "seed", "gw"]).reset_index(drop=True)
    traj_df = pd.DataFrame(traj_rows).sort_values(["arm", "policy_id", "season", "seed"]).reset_index(drop=True)
    return weekly_df, traj_df


def run_episode_batch(
    ep_tasks: Sequence[tuple[str, int, str, str, str]],
    *,
    eff_workers: int,
    log_prefix: str = "phase4",
) -> pd.DataFrame:
    """Compute common-state divergence episodes across `(season, seed, arm, alt_id, cache_root)` pairs."""
    ep_rows: list[dict[str, Any]] = []
    if eff_workers > 1 and len(ep_tasks) > 1:
        with ProcessPoolExecutor(max_workers=eff_workers) as pool:
            futs = [pool.submit(_episode_worker, t) for t in ep_tasks]
            for idx, fut in enumerate(as_completed(futs), start=1):
                ep_rows.extend(fut.result())
                if idx % 10 == 0 or idx == len(ep_tasks):
                    print(f"[{log_prefix}:episodes] {idx}/{len(ep_tasks)} pairs processed", flush=True)
    else:
        for t in ep_tasks:
            ep_rows.extend(_episode_worker(t))
    return (
        pd.DataFrame(ep_rows).sort_values(["arm", "alt_policy", "season", "seed", "t0"]).reset_index(drop=True)
        if ep_rows
        else pd.DataFrame(columns=list(EPISODE_COLUMNS))
    )


def write_phase4_note(
    *,
    traj_df: pd.DataFrame,
    ep_df: pd.DataFrame,
    verdict_df: pd.DataFrame,
    stage4a_leader: str,
    note_path: Path = OUT_NOTE,
) -> None:
    """Write telegraphic Phase 4 research note with pass/fail/inconclusive report and HITL stop."""
    tables = format_phase4_summary_tables(traj_df, ep_df)
    verdict_md = verdict_df.to_markdown(index=False) if not verdict_df.empty else "_none_"

    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    text = f"""# Phase 4: Zero-Lookahead Rolling Backtest, Episode Attribution & Decision Rule

**Updated**: {now_iso}  
**Data stamp**: `2024-25` & `2025-26` causal H=10 Champion (`glm_def_l10_sup_k8`) snapshots + native `player_performances.parquet` (`2026-27` sealed, untouched)  
**Season**: `2024-25` (`historical_filter`), `2025-26` (`S-1` development)  
**Status**: Active (Phase 4 complete; **MANDATORY HITL STOP** — `solver/live_ft_policy.py`, `ADR 0065`, and Glossary untouched)  
**Purpose**: Evaluate provisional defaults and Phase 3 leaner winner against exact `LEGACY_S0` on 20 zero-lookahead GW1–38 paired trajectories (`10 seeds × 2 seasons`) with common-state episode attribution and two-level paired block+cluster bootstrap CIs.  
**Related**: [[Phase 4] Zero-Lookahead Rolling Backtest, Episode Attribution & Decision Rule](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/333) · [Validate the shared Free Transfer policy](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/329) · [Phase 3 Note](phase3-sensitivity-grid.md)  
**Artifact**: [phase4_verdict_summary.csv](phase4_verdict_summary.csv) · [phase4_trajectory_summary.csv](phase4_trajectory_summary.csv) · [phase4_episodes.csv](phase4_episodes.csv) · [phase4_weekly_log.csv](phase4_weekly_log.csv)

## Sources

- **Code**: [common.py](common.py), [phase4_backtest.py](phase4_backtest.py), [backtesting/replay_state.py](../../../backtesting/replay_state.py), [models/scoring_matrix.py](../../../models/scoring_matrix.py)
- **Archives**: `2024-25` & `2025-26` empirical mirror manifests + processed archives (`2026-27` sealed, untouched).

## Agent Prompt

```text
Full redo docs/research/ft-policy-validation/phase4-rolling-backtest.md

1. Run `uv run python docs/research/ft-policy-validation/phase4_backtest.py --workers 11`.
2. Inspect `phase4_verdict_summary.csv` (`verdict`, `mean_delta_pm_net`), `phase4_trajectory_summary.csv` (`pm_net_total`, `realized_net_total`), and `phase4_episodes.csv` (`C_wait_plus_G_burst`).
3. Run `uv run pytest tests/test_ft_policy_validation_phase4.py`.
```

## Method

- **Two-stage replay**: Stage 4A runs `strategic` across 20 paired trajectories (`10` distinct £100m causal GW1 squads × `2` seasons, paired `4 early / 3 mid / 3 late` K=3 calendars) for `LEGACY_S0`, `S_new_default_u15`, and Phase 3 leaner winner. Stage 4B advances `LEGACY_S0` vs. Stage 4A leader (`{stage4a_leader}`) across `unconstrained` and `no_hit`.
- **Post-match xPts**: Replaces realized goals/assists/CS/GC at fixture grain using native season rules and Poisson `xGC` expectations while preserving realized minutes, bonus, saves, defcon, cards, pens, and OG; scored via exact autosub/captain failover.
- **Common-state divergence episodes**: Branches from exact legacy pre-state `S_t0^leg` when legacy rolls (`u_t0=0`, non-WC/FH) and alt spends `>= 1` FT through `tau = min(first t > t0 with legacy b_t <= 2, t0 + 6, 38)`, decomposing net deltas `leg - alt` into `C_wait` (`u_leg <= 1`) and `G_burst` (`u_leg >= 2`).
- **Bootstrap**: Two-level paired moving-block (`L=5` GWs shared across seeds per season) + paired seed cluster bootstrap (`B=10,000`, 90% CI `[p05, p95]`), plus secondary 20-trajectory paired seed bootstrap.

### Metric Definitions & Direction

| Metric | Symbol | Definition / Formula | Direction | Ideal / Benchmark | Description |
|---|---|---|---|---|---|
| **Post-Match xPts Net** | `pm_net_total`, `mean_delta_pm_net` | `sum(pm_gross + pm_cap - hit_pts)` GW1–38 & delta `alt - leg` | Higher $\\uparrow$ | `>= +3.0` delta & `CI90_low > 0` | Low-variance realized-minutes xG/xA/xGC trajectory score |
| **Bootstrap 90% CIs** | `ci90_low_primary`, `ci90_high_primary`, `ci90_low_traj20`, `ci90_high_traj20` | `[p05, p95]` from L=5 block+cluster (`B=10k`) & 20-traj seed bootstrap | Higher `low` $\\uparrow$ | `ci90_low_primary > 0` | Paired uncertainty intervals on season post-match xPts gain |
| **Realized Net & Hits** | `realized_net_total`, `mean_hits`, `mean_delta_realized_net`, `mean_delta_hits` | Actual FPL points net & transfer hit points GW1–38 | Higher net $\\uparrow$ / Lower hits $\\downarrow$ | `>= -2.0` net delta & hits `< 50%` lineup gain | Actual FPL points & hit cost incurred |
| **Ex-Ante GW1 Net** | `exante_gw1_net_total` | `sum(P_1_raw - hit_pts)` at decision time | Context | `phase4_trajectory_summary.csv` | Issue-time expected GW1 points net |
| **Episode Net Attribution** | `n_primary`, `C_wait`, `G_burst`, `C_wait_plus_G_burst` | `sum(pm_net_leg - pm_net_alt)` over `t0..tau` (wait `u<=1`, burst `u>=2`) | Lower $\\downarrow$ (`< 0`) | `< 0` on primary `b_t0>=2` | Legacy wait cost vs. burst gain; negative = legacy lost EV |
| **Bank & Burst Diagnostics** | `ft_wasted_cap`, `unspent_ft_gt1_gw38`, `share_gws_enter_ge4_ft`, `conv_ge3_transfers` | Overflow at 5-FT cap, GW38 FT>1, high-bank share, `u>=3` rate | Context | `phase4_trajectory_summary.csv` | FT accumulation & conversion behavior |
| **Team & Sell Value** | `mean_gw19_val`, `mean_gw19_sell`, `mean_gw30_val`, `mean_gw30_sell` | Pre-deadline `bank + sum(market or sell)` at GW19 & GW30 (tenths £0.1m) | Higher $\\uparrow$ | `phase4_trajectory_summary.csv` | Squad valuation checkpoints |
| **Solver Certification Coverage** | `cert_solves`, `time_capped`, `alt_cert_rate`, `leg_cert_rate` | Count/rate of `gap=0.0, actual_abs_gap<=0.01` vs. 60s time caps | Higher cert $\\uparrow$ | `phase4_verdict_summary.csv` | Proof coverage per arm & policy |

## Findings

### Joint Verdict & Evidence Coverage by Arm (`phase4_verdict_summary.csv`)

{verdict_md}

### Trajectory Averages by Arm & Policy (`phase4_trajectory_summary.csv`)

{tables["traj_md"]}

### Primary Non-Overlapping Divergence Episodes (`phase4_episodes.csv`, `is_primary == True`)

{tables["ep_md"]}

### Primary Divergence Episodes at `b_t0 >= 2` (Criterion 3 Subset, `phase4_episodes.csv`)

{tables["ep_b2_md"]}

### Per-Season Paired Deltas vs. `LEGACY_S0` (`2024-25` vs. `2025-26`, `phase4_trajectory_summary.csv`)

{tables["season_md"]}

## Decision

- Phase 4 backtest, bootstrap uncertainty intervals, and episode attribution complete (mandatory HITL stop). Per [Validate the shared Free Transfer policy](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/329) HITL gate, **no edits were made to `solver/live_ft_policy.py`, `ADR 0065`, or Glossary**. Human operator selects final all-arm parameters from [phase4_verdict_summary.csv](phase4_verdict_summary.csv) and [phase3_contrasts.csv](phase3_contrasts.csv).

## Risks and unknowns

- Chip-adjacent `H=10` horizons with `gap=0.0` at `60s` log uncertified solves transparently via `n_time_capped_solves` and `alt_cert_rate`/`leg_cert_rate`.
- `2026-27` remains strictly sealed (`ADMISSIBLE_SEASONS = {{"2024-25", "2025-26"}}`).
"""
    note_path.write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--cache-root", type=Path, default=DEFAULT_H10_CACHE_ROOT)
    parser.add_argument("--leaner-policy", type=str, default=None)
    parser.add_argument("--note-only", action="store_true")
    args = parser.parse_args()

    leaner_id = _resolve_leaner_policy_id(args.leaner_policy)
    eff_workers = safe_worker_count(args.workers, min_ram_per_worker_gb=1.5)

    if args.note_only:
        traj_df = pd.read_csv(OUT_TRAJ_CSV)
        ep_df = pd.read_csv(OUT_EPISODES_CSV)
        verdict_df = pd.read_csv(OUT_VERDICT_CSV)
        strat_df = cast(pd.DataFrame, traj_df[(traj_df["arm"] == ARM_STRATEGIC) & (traj_df["policy_id"] != "LEGACY_S0")])
        grouped = cast(pd.DataFrame, strat_df.groupby("policy_id", as_index=False)["pm_net_total"].mean())
        leader = str(grouped.sort_values("pm_net_total", ascending=False)["policy_id"].iloc[0])
        write_phase4_note(traj_df=traj_df, ep_df=ep_df, verdict_df=verdict_df, stage4a_leader=leader)
        return 0

    seeds_by_season: dict[str, list[tuple[ReplayState, tuple[tuple[int, Chip], ...]]]] = {}
    for season in sorted(ADMISSIBLE_SEASONS):
        prepare_h10_season_cache(season, cache_root=args.cache_root, workers=4)
        _, wide_by_gw, _, _ = load_h10_season_bundle(season, cache_root=args.cache_root)
        seeds_by_season[season] = generate_causal_gw1_seeds(season, wide_by_gw[1], n_seeds=10)

    # Stage 4A: Strategic x 3 policies
    stage4a_policies = ("LEGACY_S0", "S_new_default_u15", leaner_id) if leaner_id != "S_new_default_u15" else ("LEGACY_S0", "S_new_default_u15")
    print(f"Phase 4 Stage 4A (strategic): policies={stage4a_policies}", flush=True)
    payloads_4a = run_trajectory_batch(
        seeds_by_season,
        arm=ARM_STRATEGIC,
        policy_ids=stage4a_policies,
        cache_root=args.cache_root,
        eff_workers=eff_workers,
    )

    alt_candidates = [p for p in stage4a_policies if p != "LEGACY_S0"]
    alt_means = {
        pid: float(np.mean([summarize_trajectory_payload(pl)["pm_net_total"] for pl in payloads_4a if pl["policy_id"] == pid]))
        for pid in alt_candidates
    }
    stage4a_leader = sorted(alt_candidates, key=lambda pid: (-alt_means[pid], 0 if pid == "S_new_default_u15" else 1))[0]
    print(f"Phase 4 Stage 4A leader={stage4a_leader} means={alt_means}", flush=True)

    # Stage 4B: Unconstrained & No Hit x top 2 (LEGACY_S0 vs Stage 4A leader)
    stage4b_policies = ("LEGACY_S0", stage4a_leader)
    payloads_unc = run_trajectory_batch(
        seeds_by_season,
        arm=ARM_UNCONSTRAINED,
        policy_ids=stage4b_policies,
        cache_root=args.cache_root,
        eff_workers=eff_workers,
    )
    payloads_noh = run_trajectory_batch(
        seeds_by_season,
        arm=ARM_NO_HIT,
        policy_ids=stage4b_policies,
        cache_root=args.cache_root,
        eff_workers=eff_workers,
    )
    all_payloads = payloads_4a + payloads_unc + payloads_noh

    # Flatten weekly & trajectory logs
    weekly_df, traj_df = flatten_trajectory_payloads(all_payloads)
    weekly_df.to_csv(OUT_WEEKLY_CSV, index=False)
    traj_df.to_csv(OUT_TRAJ_CSV, index=False)

    # Common-state divergence episodes across arms & pairs
    ep_tasks: list[tuple[str, int, str, str, str]] = []
    for alt_id in alt_candidates:
        for season in sorted(ADMISSIBLE_SEASONS):
            for seed_idx in range(10):
                ep_tasks.append((season, seed_idx, ARM_STRATEGIC, alt_id, str(args.cache_root)))
    for arm in (ARM_UNCONSTRAINED, ARM_NO_HIT):
        for season in sorted(ADMISSIBLE_SEASONS):
            for seed_idx in range(10):
                ep_tasks.append((season, seed_idx, arm, stage4a_leader, str(args.cache_root)))

    ep_df = run_episode_batch(ep_tasks, eff_workers=eff_workers)
    ep_df.to_csv(OUT_EPISODES_CSV, index=False)

    verdict_pairs = [(ARM_STRATEGIC, aid) for aid in alt_candidates] + [
        (ARM_UNCONSTRAINED, stage4a_leader),
        (ARM_NO_HIT, stage4a_leader),
    ]
    verdict_rows = [
        evaluate_decision_criteria(weekly_df, ep_df, arm=arm, alt_policy=aid)
        for arm, aid in verdict_pairs
    ]
    verdict_df = pd.DataFrame(verdict_rows)
    verdict_df.to_csv(OUT_VERDICT_CSV, index=False)
    write_phase4_note(traj_df=traj_df, ep_df=ep_df, verdict_df=verdict_df, stage4a_leader=stage4a_leader)
    print(f"Phase 4 complete: {len(traj_df)} trajectories, {len(ep_df)} episodes, verdicts:\n{verdict_df[['arm','alt_policy','verdict','mean_delta_pm_net','ci90_low_primary','mean_delta_realized_net','mean_episode_diff_b2']].to_string(index=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

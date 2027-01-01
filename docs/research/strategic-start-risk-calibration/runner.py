"""Certified 76-GW rolling benchmark of additive starter_dnp_penalty on live F3 (Track 2.2, #483).

Sweeps predeclared grid [0.0, 1.0, 2.0, 3.0, 4.0, 6.0] on S-1 (2025-26) and S-2 (2024-25)
using exact live ADR 0081 F3 + ADR 0065 Policy G neutral defaults (`gk_transfer_friction=0.0`,
`itb_value=0.0`, `ft_use_penalty=0.0`, `ft_overflow_penalty=0.0`, `spare_ft_hold_weight=0.0`),
`target_gap=0.0`, `threads=1`, `time_limit=600s`, `require_optimal=True`.

Zero edits to `backtesting/native_transfer_solver.py`, `models/`, `features/`, or
`projections/exporter.py`. Strictly bars sealed `2026-27`.
"""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys
import time
from typing import Any

import highspy
import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[3]
IDEATION_DIR = REPO / "docs/research/candidate-ideation"
STRAT_CAL_DIR = REPO / "docs/research/strategic-constraints-calibration"
for _p in (REPO, IDEATION_DIR, STRAT_CAL_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import runner as strat_cal  # noqa: E402
from backtesting.native_transfer_solver import native_ft_objective  # noqa: E402
from backtesting.ownership_anchor import UniverseSchema, solve_ownership_anchor  # noqa: E402
from backtesting.replay_state import (  # noqa: E402
    Decision,
    Outcome,
    OutcomeBatch,
    Player,
    ReplayState,
    resolve_lineup_scoring_slots,
    transition,
    validate_squad,
)
from backtesting.rolling_replay import (  # noqa: E402
    DEFAULT_CERTIFIED_TIME_LIMIT_SECONDS,
    DEFAULT_HORIZON,
    SolverCertificate,
    UncertifiedSolveError,
    clipped_replay_horizon,
    refresh_replay_market,
    replay_solver_binary_sha256,
    validate_decision_legality,
)
from backtesting.season_rules import (  # noqa: E402
    Chip,
    get_rules,
    next_free_transfers,
    selling_price,
    validate_chip_calendar,
)
from commands.run_stage_a_and_b import _outcomes_for_gw  # noqa: E402
from historical_replay_inputs import stage_s1_inputs  # noqa: E402
from models.scoring_matrix import Position  # noqa: E402
from run_s1_replay import champion_factory, forecast  # noqa: E402
from s2_historical_replay_inputs import stage_s2_inputs  # noqa: E402
from solver.live_ft_policy import DEFAULT_LIVE_FT_OPTIONS  # noqa: E402
from solver.scenarios import effective_horizon_scale  # noqa: E402
from solver.xmins_risk import (  # noqa: E402
    bench_cover_contribution,
    outfield_starter_risk_penalty,
    starter_dnp_risk_penalty,
)

ALLOWED_SEASONS: tuple[str, ...] = ("2025-26", "2024-25")
WEIGHT_GRID: tuple[float, ...] = (0.0, 1.0, 2.0, 3.0, 4.0, 6.0)
CACHE_ROOT: Path = REPO / ".tmp/agent/strategic-start-risk-calibration"
OUTPUT_DIR: Path = Path(__file__).resolve().parent
CALENDAR_NAME = "early_wildcard"
DECAY_BASE = 0.85

_SEED_MIN_CANDIDATES = 85
_SEED_MIN_BUDGET_SECONDS = 15.0
_LP_TIME_FRACTION = 0.15
_LP_TIME_CAP = 6.0
_SEED_AFTER_LP_FRACTION = 0.22
_SEED_AFTER_LP_MIN = 1.5
_SEED_AFTER_LP_CAP = 13.0
_SEED_TIME_FRACTION = 0.2
_SEED_TIME_CAP = 9.5
_SEED_TOP_NAILED = 25
_SEED_TOP_EV = 45
_LP_KERNEL_TOP_EV = 10
_LP_KERNEL_TOP_RC_PER_POS = 5


@dataclass(frozen=True)
class StartRiskConfig:
    """Exact live ADR 0081 F3 + ADR 0065 neutral defaults with swept starter_dnp_penalty."""

    config_id: str
    starter_dnp_penalty: float = 0.0
    starter_xmins_floor: float = 65.0
    starter_xmins_penalty: float = 4.0
    xmins_ramp_width: float = 30.0
    include_gk_starter_risk: bool = True
    bench_cover_mode: str = "outfield_unified"
    bench_cover_min: int = 11
    bench_cover_xmins: float = 65.0
    bench_cover_penalty: float = 1.5
    def_stack_cap: int = 2
    def_stack_penalty: float = 1.2
    hit_friction: float = 1.8
    weekly_hit_limit: int = 2
    gk_transfer_friction: float = 0.0
    gk_waive_if_injured: bool = True
    bb_waive_bench_cover: bool = True
    fh_bench_cover_mode: str = "light_outfield"
    fh_bench_cover_penalty: float = 0.5
    fh_waive_def_stack: bool = True
    bench_weights: tuple[float, float, float, float] = (0.03, 0.21, 0.06, 0.002)
    itb_value: float = 0.0


def cfg_for_weight(weight: float) -> StartRiskConfig:
    tag = f"{weight:.1f}".replace(".", "p")
    return StartRiskConfig(config_id=f"f3_dnp_{tag}", starter_dnp_penalty=float(weight))


def _attach_p_dnp_to_wide(wide: pd.DataFrame, long_proj: pd.DataFrame, targets: range) -> pd.DataFrame:
    """Attach `{gw}_p_dnp` via the exact projections/exporter.py product rule."""
    out = wide.copy()
    if "p_dnp" not in long_proj.columns:
        raise ValueError("Long projection parquet missing 'p_dnp' column")
    dnp_prod = long_proj.groupby(["player_id", "gameweek_id"])["p_dnp"].prod(min_count=1)
    for gw in targets:
        gw_series = dnp_prod.xs(gw, level="gameweek_id")
        col = out["player_id"].map(gw_series).astype(float)
        if not (col.notna().all() and np.isfinite(col.to_numpy()).all()):
            raise ValueError(f"Non-finite or missing {gw}_p_dnp values")
        if not col.between(0.0, 1.0).all():
            raise ValueError(f"Out-of-range [0, 1] values in {gw}_p_dnp")
        out[f"{gw}_p_dnp"] = col
    return out


def _generate_one_gw_forecast_with_dnp(args: tuple[str, Path, Path, Path, int, str]) -> int:
    season, season_dir, proj_out, seed, gw, deadline = args
    wide_path = season_dir / "wide_forecasts" / f"gw{gw:02d}.parquet"
    if wide_path.is_file():
        return gw
    _, factory, _ = champion_factory()
    wide = forecast(
        season_dir,
        proj_out,
        factory,
        seed,
        gw,
        deadline,
        season=season,
        prior_forecasts=[],
    )
    long_path = proj_out / "projections" / f"gw{gw:02d}.parquet"
    long_proj = pd.read_parquet(long_path)
    horizon = min(DEFAULT_HORIZON, 39 - gw)
    wide = _attach_p_dnp_to_wide(wide, long_proj, range(gw, gw + horizon))
    wide.to_parquet(wide_path, index=False)
    return gw


def prepare_season_cache_with_dnp(
    season: str,
    *,
    cache_root: Path = CACHE_ROOT,
    workers: int = 4,
) -> None:
    """Stage historical inputs and generate GW1-38 Champion wide forecasts including `{w}_p_dnp`."""
    strat_cal.validate_season(season)
    strat_cal.hydrate_mirrors(season)
    champ_name, _, _ = champion_factory()
    season_dir = cache_root / season
    wide_dir = season_dir / "wide_forecasts"
    meta_path = season_dir / "meta.json"
    if meta_path.is_file() and all((wide_dir / f"gw{gw:02d}.parquet").is_file() for gw in range(1, 39)):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("champion") == champ_name and meta.get("has_p_dnp") is True:
            return

    season_dir.mkdir(parents=True, exist_ok=True)
    wide_dir.mkdir(parents=True, exist_ok=True)
    prior_seed = "2024-25" if season == "2025-26" else "2023-24"
    seed_dir = season_dir / "seed" / f"seed_{prior_seed}"
    if (
        (season_dir / "verified_inputs/gw38/market.parquet").is_file()
        and (season_dir / "verified_inputs/gw38/snapshots").is_dir()
        and (seed_dir / "players.parquet").is_file()
    ):
        manifest = json.loads(
            (REPO / "config" / f"dev_mirror_{season.replace('-', '_')}_manifest.json").read_text(encoding="utf-8")
        )
        seed = seed_dir
    else:
        manifest, seed = stage_s1_inputs(season_dir) if season == "2025-26" else stage_s2_inputs(season_dir)

    deadlines = {int(o["gw"]): str(o["deadline_utc"]) for o in manifest["origins"]}
    proj_out = season_dir / "champ_projections"
    pending = [gw for gw in range(1, 39) if not (wide_dir / f"gw{gw:02d}.parquet").is_file()]
    if pending:
        tasks = [(season, season_dir, proj_out, seed, gw, deadlines[gw]) for gw in pending]
        with ProcessPoolExecutor(max_workers=max(1, min(workers, len(tasks)))) as pool:
            futs = [pool.submit(_generate_one_gw_forecast_with_dnp, t) for t in tasks]
            for fut in as_completed(futs):
                fut.result()

    anchor = solve_ownership_anchor(
        pd.read_parquet(season_dir / "verified_inputs/gw01/market.parquet"),
        season,
        gameweek=1,
        anchor_type="opening",
        schema=UniverseSchema(eligibility_col="purchase_eligible"),
    )
    meta = {
        "season": season,
        "champion": champ_name,
        "has_p_dnp": True,
        "anchor": anchor.to_dict(),
    }
    meta_path.write_text(json.dumps(meta, indent=2, sort_keys=True), encoding="utf-8")
    print(f"[cache] {season}: GW1-38 forecasts + p_dnp ready ({champ_name})", flush=True)


def load_cached_season_bundle(
    season: str,
    *,
    cache_root: Path = CACHE_ROOT,
) -> tuple[Any, dict[int, pd.DataFrame], dict[int, OutcomeBatch]]:
    strat_cal.validate_season(season)
    season_dir = cache_root / season
    meta = json.loads((season_dir / "meta.json").read_text(encoding="utf-8"))
    anchor = strat_cal.solve_ownership_anchor_from_meta(meta["anchor"])
    wide_by_gw = {}
    for gw in range(1, 39):
        df = pd.read_parquet(season_dir / "wide_forecasts" / f"gw{gw:02d}.parquet")
        for col in ("player_id", "position_id", "club_id", "now_cost"):
            df[col] = df[col].astype(int)
        df["purchase_eligible"] = df["purchase_eligible"].astype(bool)
        wide_by_gw[gw] = df
    outcomes_by_gw = {gw: _outcomes_for_gw(season, gw) for gw in range(1, 39)}
    return anchor, wide_by_gw, outcomes_by_gw


def _forecast_universe_with_dnp(
    state: ReplayState,
    horizon: int,
    forecasts: pd.DataFrame,
) -> tuple[dict[int, Player], dict[tuple[int, int], float], dict[tuple[int, int], float], dict[tuple[int, int], float]]:
    weeks = range(state.deadline, state.deadline + horizon)
    required = {"player_id", "position_id", "club_id", "now_cost", "purchase_eligible"}
    required.update(f"{gw}_{suffix}" for gw in weeks for suffix in ("Pts", "xMins", "p_dnp"))
    if not required <= set(forecasts.columns) or forecasts.empty:
        raise ValueError("Incomplete forecast columns (need Pts, xMins, p_dnp)")
    players: dict[int, Player] = {}
    points: dict[tuple[int, int], float] = {}
    minutes: dict[tuple[int, int], float] = {}
    p_dnp: dict[tuple[int, int], float] = {}
    positions: dict[int, Position] = {1: "GK", 2: "D", 3: "M", 4: "F"}
    for row in forecasts.to_dict(orient="records"):
        pid = int(row["player_id"])
        players[pid] = Player(
            pid,
            positions[int(row["position_id"])],
            int(row["club_id"]),
            int(row["now_cost"]),
            int(row["now_cost"]),
            bool(row["purchase_eligible"]),
        )
        for gw in weeks:
            points[pid, gw] = float(row[f"{gw}_Pts"])
            minutes[pid, gw] = float(row[f"{gw}_xMins"])
            p_dnp[pid, gw] = float(row[f"{gw}_p_dnp"])
    return players, points, minutes, p_dnp


def _week_starter_risk_coeff(
    cfg: StartRiskConfig,
    pos: Position,
    xmins_val: float,
    dnp_val: float,
) -> float:
    is_risk_pos = (pos != "GK") or cfg.include_gk_starter_risk
    xm_pen = (
        outfield_starter_risk_penalty(
            xmins_val,
            floor=cfg.starter_xmins_floor,
            penalty=cfg.starter_xmins_penalty,
            ramp_width=cfg.xmins_ramp_width,
            is_outfield=is_risk_pos,
        )
        if cfg.starter_xmins_penalty > 0.0
        else 0.0
    )
    dnp_pen = (
        starter_dnp_risk_penalty(
            dnp_val,
            penalty=cfg.starter_dnp_penalty,
            is_risk_position=is_risk_pos,
        )
        if cfg.starter_dnp_penalty > 0.0
        else 0.0
    )
    return xm_pen + dnp_pen


def _week_bcover_active_for_pos(cfg: StartRiskConfig, chip: Chip | None, pos: Position) -> bool:
    if chip == "bench_boost" and cfg.bb_waive_bench_cover:
        return False
    if chip == "free_hit":
        if cfg.fh_bench_cover_mode == "off":
            return False
        if cfg.fh_bench_cover_mode == "light_outfield":
            return pos != "GK" and cfg.fh_bench_cover_penalty > 0.0
    if cfg.bench_cover_mode == "off" or cfg.bench_cover_penalty <= 0.0 or cfg.bench_cover_min <= 0:
        return False
    return True if cfg.bench_cover_mode == "legacy_15" else (pos != "GK")


def _dominates_unowned(
    a: int,
    b: int,
    players: dict[int, Player],
    xp: dict[tuple[int, int], float],
    starter_penalty: dict[tuple[int, int], float],
    bcover_contrib: dict[tuple[int, int], float],
    weeks: list[int],
) -> bool:
    if players[a].market > players[b].market:
        return False
    if any(xp[a, gw] < xp[b, gw] for gw in weeks):
        return False
    if any(starter_penalty[a, gw] > starter_penalty[b, gw] for gw in weeks):
        return False
    if any(bcover_contrib[a, gw] < bcover_contrib[b, gw] for gw in weeks):
        return False
    identical = (
        players[a].market == players[b].market
        and all(xp[a, gw] == xp[b, gw] for gw in weeks)
        and all(starter_penalty[a, gw] == starter_penalty[b, gw] for gw in weeks)
        and all(bcover_contrib[a, gw] == bcover_contrib[b, gw] for gw in weeks)
    )
    return (not identical) or (a < b)


def _exact_undominated_ids(
    state: ReplayState,
    players: dict[int, Player],
    xp: dict[tuple[int, int], float],
    xmins: dict[tuple[int, int], float],
    p_dnp: dict[tuple[int, int], float],
    weeks: list[int],
    cfg: StartRiskConfig,
    chip_by_gw: dict[int, Chip],
    *,
    disable_pruning: bool = False,
) -> list[int]:
    owned_set = {p.player_id for p in state.squad}
    if disable_pruning:
        return sorted(p for p, pl in players.items() if p in owned_set or pl.purchase_eligible)
    k_by_pos: dict[Position, int] = {"GK": 2, "D": 3, "M": 3, "F": 3}
    starter_penalty = {
        (p, gw): _week_starter_risk_coeff(cfg, pl.position, xmins[p, gw], p_dnp[p, gw])
        for p, pl in players.items()
        for gw in weeks
    }
    bcover_contrib = {
        (p, gw): (
            bench_cover_contribution(
                xmins[p, gw],
                bench_cover_xmins=cfg.bench_cover_xmins,
                ramp_width=cfg.xmins_ramp_width,
            )
            if _week_bcover_active_for_pos(cfg, chip_by_gw.get(gw), pl.position)
            else 0.0
        )
        for p, pl in players.items()
        for gw in weeks
    }
    by_pc: dict[tuple[Position, int], list[int]] = {}
    for p, pl in players.items():
        by_pc.setdefault((pl.position, pl.club), []).append(p)
    kept: list[int] = []
    for (pos, _), group in by_pc.items():
        k = k_by_pos[pos]
        elig = sorted(p for p in group if p not in owned_set and players[p].purchase_eligible)
        for p in group:
            if p in owned_set:
                kept.append(p)
                continue
            if not players[p].purchase_eligible:
                continue
            if (
                sum(
                    1
                    for a in elig
                    if a != p
                    and _dominates_unowned(a, p, players, xp, starter_penalty, bcover_contrib, weeks)
                )
                < k
            ):
                kept.append(p)
    return sorted(kept)


def _seed_candidate_ids(
    state: ReplayState,
    ids: list[int],
    players: dict[int, Player],
    xp: dict[tuple[int, int], float],
    xmins: dict[tuple[int, int], float],
    weeks: list[int],
    cfg: StartRiskConfig,
) -> list[int]:
    owned_set = {p.player_id for p in state.squad}
    tot_ev = {p: sum(xp[p, gw] for gw in weeks) for p in ids}
    nailed_cnt = {
        p: sum(
            1
            for gw in weeks
            if bench_cover_contribution(
                xmins[p, gw],
                bench_cover_xmins=cfg.bench_cover_xmins,
                ramp_width=cfg.xmins_ramp_width,
            )
            >= 1.0 - 1e-9
        )
        for p in ids
    }
    all_nailed = sorted(
        (p for p in ids if nailed_cnt[p] == len(weeks)),
        key=lambda p: (players[p].market, -tot_ev[p], p),
    )[:_SEED_TOP_NAILED]
    top_ev = sorted(ids, key=lambda p: (-tot_ev[p], p))[:_SEED_TOP_EV]
    return sorted(owned_set | set(all_nailed) | set(top_ev))


def _build_start_risk_milp(
    state: ReplayState,
    weeks: list[int],
    players: dict[int, Player],
    xp: dict[tuple[int, int], float],
    xmins: dict[tuple[int, int], float],
    p_dnp: dict[tuple[int, int], float],
    ids: list[int],
    cfg: StartRiskConfig,
    chip_by_gw: dict[int, Chip],
    *,
    target_gap: float,
    time_limit: float,
    disable_submip: bool,
) -> tuple[highspy.Highs, dict[str, Any], float]:
    rules = get_rules(state.rules_version)
    asm_t0 = time.perf_counter()
    gks = [p for p in ids if players[p].position == "GK"]
    defs = [p for p in ids if players[p].position == "D"]
    mids = [p for p in ids if players[p].position == "M"]
    fwds = [p for p in ids if players[p].position == "F"]
    outfield = [*defs, *mids, *fwds]
    owned = {p.player_id: p for p in state.squad}
    owned_ids = [p for p in ids if p in owned]

    model = highspy.Highs()
    model.setOptionValue("output_flag", False)
    model.setOptionValue("threads", 1)
    model.setOptionValue("random_seed", 42)
    model.setOptionValue("mip_rel_gap", target_gap)
    model.setOptionValue("mip_abs_gap", 1e-7)
    model.setOptionValue("time_limit", max(1e-3, time_limit))
    if disable_submip:
        strat_cal._set_highs_heuristics(model, enabled=False)
    total = model.qsum

    def binary(name: str, *sets: Any) -> Any:
        return model.addVariables(*sets, lb=0, ub=1, type=highspy.HighsVarType.kInteger, name_prefix=name)

    nonfirst_bb_weeks = {gw for gw in weeks[1:] if chip_by_gw.get(gw) == "bench_boost"}
    non_bb_bench_weeks = [gw for gw in weeks if gw not in nonfirst_bb_weeks]
    start, captain, vice = binary("start_", ids, weeks), binary("captain_", ids, weeks), binary("vice_", ids, weeks)
    bench0 = binary("bench0_", gks, non_bb_bench_weeks) if non_bb_bench_weeks else {}
    bench_out = binary("bencho_", outfield, non_bb_bench_weeks, (1, 2, 3)) if non_bb_bench_weeks else {}
    old, sell_old = binary("old_", owned_ids, weeks), binary("sold_", owned_ids, weeks)
    new, buy, sell_new = binary("new_", ids, weeks), binary("buy_", ids, weeks), binary("snew_", ids, weeks)
    fh_weeks = [gw for gw in weeks if chip_by_gw.get(gw) == "free_hit"]
    active_old_fh = binary("aold_", owned_ids, fh_weeks) if fh_weeks else {}
    active_new_fh = binary("anew_", ids, fh_weeks) if fh_weeks else {}

    bank = model.addVariables(weeks, lb=0)
    ft_states = list(range(rules.free_transfer_cap + 1))
    ft = model.addVariables([*weeks, weeks[-1] + 1], ft_states, lb=0, ub=1, type=highspy.HighsVarType.kInteger)
    joints: dict[int, dict[tuple[int, int], Any]] = {}
    extra_vars: dict[tuple[Any, ...], Any] = {}
    week_objectives: list[Any] = []

    horizon = len(weeks)
    scale = effective_horizon_scale(horizon, decay_base=DECAY_BASE)
    eff_hit_friction = float(cfg.hit_friction) * scale
    hit_hurdle = 4.0 + eff_hit_friction
    raw_gk_friction = float(cfg.gk_transfer_friction)
    owned_gks = [p.player_id for p in state.squad if p.position == "GK"]
    injured_gk_now = max((xmins[p, state.deadline] for p in owned_gks), default=0.0) < cfg.starter_xmins_floor

    clubs = sorted({p.club for p in players.values()})
    held_club_counts: Counter[int] = Counter(p.club for p in state.squad)
    club_excess: dict[int, int] = (
        {club: max(0, held_club_counts.get(club, 0) - 3) for club in clubs}
        if state.deadline > 1
        else {}
    )
    has_club_overage = any(v > 0 for v in club_excess.values())
    no_transfer: dict[int, Any] = (
        binary("notr_", [gw for gw in weeks if chip_by_gw.get(gw) != "free_hit"])
        if has_club_overage
        else {}
    )
    hit_lim = int(cfg.weekly_hit_limit)
    cum_nonfree_buys: list[Any] = []
    max_ft = state.free_transfers
    block_cap = state.free_transfers
    has_free_so_far = False
    weights = cfg.bench_weights

    for gw in weeks:
        chip = chip_by_gw.get(gw)
        free = chip in ("wildcard", "free_hit")
        if free:
            has_free_so_far = True
        prior_bank = state.bank if gw == state.deadline else bank[gw - 1]
        active: dict[int, Any] = {}
        for p in ids:
            prev_n = 0 if gw == state.deadline else new[p, gw - 1]
            prev_o = (1 if gw == state.deadline else old[p, gw - 1]) if p in owned else 0
            if gw == 1 or not players[p].purchase_eligible:
                model.addConstr(buy[p, gw] == 0)
            if gw == state.deadline:
                model.addConstr(sell_new[p, gw] == 0)
                if p in owned:
                    model.addConstr(buy[p, gw] == 0)
            if gw == 1 and p in owned:
                model.addConstr(sell_old[p, gw] == 0)
            model.addConstr(sell_new[p, gw] <= prev_n)
            a_new_expr = prev_n - sell_new[p, gw] + buy[p, gw]
            if chip == "free_hit":
                model.addConstr(active_new_fh[p, gw] == a_new_expr)
                model.addConstr(new[p, gw] == prev_n)
                a_new = active_new_fh[p, gw]
            else:
                model.addConstr(new[p, gw] == a_new_expr)
                a_new = new[p, gw]
            if p in owned:
                model.addConstr(sell_old[p, gw] <= prev_o)
                a_old_expr = prev_o - sell_old[p, gw]
                if chip == "free_hit":
                    model.addConstr(active_old_fh[p, gw] == a_old_expr)
                    model.addConstr(old[p, gw] == prev_o)
                    a_old = active_old_fh[p, gw]
                else:
                    model.addConstr(old[p, gw] == a_old_expr)
                    a_old = old[p, gw]
                model.addConstr(buy[p, gw] + prev_o + prev_n <= 1)
                active[p] = a_old + a_new
                model.addConstr(active[p] <= 1)
            else:
                model.addConstr(buy[p, gw] + prev_n <= 1)
                active[p] = a_new
            if gw in nonfirst_bb_weeks:
                model.addConstr(start[p, gw] <= active[p])
            elif players[p].position == "GK":
                model.addConstr(start[p, gw] + bench0[p, gw] == active[p])
            else:
                model.addConstr(start[p, gw] + bench_out[p, gw, 1] + bench_out[p, gw, 2] + bench_out[p, gw, 3] == active[p])
            model.addConstr(captain[p, gw] + vice[p, gw] <= start[p, gw])

        cash = prior_bank + total(selling_price(owned[p].purchase, owned[p].market) * sell_old[p, gw] for p in owned_ids)
        cash += total(players[p].market * (sell_new[p, gw] - buy[p, gw]) for p in ids)
        model.addConstr(cash >= 0)
        model.addConstr(bank[gw] == (prior_bank if chip == "free_hit" else cash))
        for position, count in (("GK", 2), ("D", 5), ("M", 5), ("F", 3)):
            model.addConstr(total(active[p] for p in ids if players[p].position == position) == count)
        for position, low, high in (("GK", 1, 1), ("D", 3, 5), ("M", 2, 5), ("F", 1, 3)):
            count = total(start[p, gw] for p in ids if players[p].position == position)
            model.addConstr(count >= low)
            model.addConstr(count <= high)
        model.addConstr(total(start[p, gw] for p in ids) == 11)
        model.addConstr(total(captain[p, gw] for p in ids) == 1)
        model.addConstr(total(vice[p, gw] for p in ids) == 1)
        if gw not in nonfirst_bb_weeks:
            model.addConstr(total(bench0[p, gw] for p in gks) == 1)
            for slot in (1, 2, 3):
                model.addConstr(total(bench_out[p, gw, slot] for p in outfield) == 1)

        model.addConstr(total(ft[gw, f] for f in ft_states) == 1)
        if gw == state.deadline:
            model.addConstr(ft[gw, state.free_transfers] == 1)
        valid_ft = [0] if gw == 1 else list(range(1, rules.free_transfer_cap + 1))
        choices = [(f, n) for f in valid_ft for n in range(1 if gw == 1 else 16) if free or max(n - f, 0) <= hit_lim]
        jvars = {(f, n): model.addVariable(lb=0, ub=1, type=highspy.HighsVarType.kInteger) for f, n in choices}
        joints[gw] = jvars
        model.addConstr(total(jvars.values()) == 1)
        gw_buys = total(buy[p, gw] for p in ids)
        model.addConstr(total(n * v for (_, n), v in jvars.items()) == gw_buys)
        allow_hold_overage = has_club_overage and chip != "free_hit"
        if allow_hold_overage:
            model.addConstr(gw_buys <= 15 * (1 - no_transfer[gw]))
            model.addConstr(gw_buys >= 1 - 15 * no_transfer[gw])
        for club in clubs:
            excess = club_excess.get(club, 0)
            club_limit: Any = 3 + excess * no_transfer[gw] if allow_hold_overage and excess > 0 else 3
            model.addConstr(total(active[p] for p in ids if players[p].club == club) <= club_limit)
        if not free and not has_free_so_far:
            if gw > 1:
                model.addConstr(gw_buys <= min(15, rules.free_transfer_cap + hit_lim, max_ft + hit_lim))
                cum_nonfree_buys.append(gw_buys)
                if hit_lim == 0:
                    model.addConstr(total(cum_nonfree_buys) <= block_cap)
            if gw == 1:
                max_ft = 1
                block_cap = 1
                cum_nonfree_buys.clear()
            elif rules.afcon_gw15_topup and gw == 15:
                max_ft = 5
                block_cap = 5
                cum_nonfree_buys.clear()
            else:
                max_ft = min(rules.free_transfer_cap, max_ft + 1)
                block_cap += 1
        for f in ft_states:
            model.addConstr(total(v for (previous, _), v in jvars.items() if previous == f) == ft[gw, f])
            model.addConstr(ft[gw + 1, f] == total(v for (previous, n), v in jvars.items() if next_free_transfers(rules, previous, n, chip, gw) == f))

        paid = total((0 if free else max(n - f, 0)) * v for (f, n), v in jvars.items())
        scoring_lineup = {p: active[p] if chip == "bench_boost" else start[p, gw] for p in ids}

        risk_coeffs = {
            p: c
            for p in ids
            if (c := _week_starter_risk_coeff(cfg, players[p].position, xmins[p, gw], p_dnp[p, gw])) > 0.0
        }
        starter_risk_expr: Any = (
            total(coeff * scoring_lineup[p] for p, coeff in risk_coeffs.items()) if risk_coeffs else 0
        )

        # Outfield unified bench cover (waived on BB; light_outfield on FH)
        bcover_penalty_expr: Any = 0
        if chip == "bench_boost" and cfg.bb_waive_bench_cover:
            pass
        elif chip == "free_hit" and cfg.fh_bench_cover_mode == "light_outfield":
            if cfg.fh_bench_cover_penalty > 0.0:
                s_out = model.addVariable(lb=0)
                extra_vars["bcover_fh", gw] = s_out
                model.addConstr(
                    s_out
                    + total(
                        c * active[p]
                        for p in outfield
                        if (c := bench_cover_contribution(xmins[p, gw], bench_cover_xmins=cfg.bench_cover_xmins, ramp_width=cfg.xmins_ramp_width)) > 0.0
                    )
                    >= cfg.bench_cover_min
                )
                bcover_penalty_expr = float(cfg.fh_bench_cover_penalty) * s_out
        elif cfg.bench_cover_mode == "outfield_unified" and cfg.bench_cover_penalty > 0.0:
            bc_s = model.addVariable(lb=0)
            s_d = model.addVariable(lb=0)
            s_m = model.addVariable(lb=0)
            s_f = model.addVariable(lb=0)
            extra_vars["bcover_uni", gw] = bc_s
            extra_vars["bcover_d", gw] = s_d
            extra_vars["bcover_m", gw] = s_m
            extra_vars["bcover_f", gw] = s_f
            c_out = {
                p: c
                for p in outfield
                if (c := bench_cover_contribution(xmins[p, gw], bench_cover_xmins=cfg.bench_cover_xmins, ramp_width=cfg.xmins_ramp_width)) > 0.0
            }
            model.addConstr(bc_s + total(c * active[p] for p, c in c_out.items()) >= cfg.bench_cover_min)
            model.addConstr(s_d + total(c_out[p] * active[p] for p in defs if p in c_out) >= 4)
            model.addConstr(s_m + total(c_out[p] * active[p] for p in mids if p in c_out) >= 3)
            model.addConstr(s_f + total(c_out[p] * active[p] for p in fwds if p in c_out) >= 2)
            model.addConstr(bc_s >= s_d + s_m + s_f)
            bcover_penalty_expr = float(cfg.bench_cover_penalty) * bc_s

        # Defensive stack limiter (waived on FH)
        stack_penalty_expr: Any = 0
        if cfg.def_stack_cap < 5 and cfg.def_stack_penalty > 0.0 and not (chip == "free_hit" and cfg.fh_waive_def_stack):
            stack: list[Any] = []
            for club in clubs:
                slack = model.addVariable(lb=0)
                model.addConstr(
                    total(scoring_lineup[p] for p in ids if players[p].club == club and players[p].position in ("GK", "D"))
                    <= int(cfg.def_stack_cap) + slack
                )
                stack.append(slack)
                extra_vars["dstack", gw, club] = slack
            stack_penalty_expr = float(cfg.def_stack_penalty) * total(stack)

        gk_waived = free or (cfg.gk_waive_if_injured and gw == state.deadline and injured_gk_now)
        gk_cost: Any = 0 if (gk_waived or raw_gk_friction <= 0.0 or not gks) else raw_gk_friction * total(buy[p, gw] for p in gks)

        if chip == "bench_boost":
            score = total(xp[p, gw] * (active[p] + captain[p, gw] + 0.1 * vice[p, gw]) for p in ids)
        else:
            score = total(
                xp[p, gw]
                * (
                    start[p, gw]
                    + (2 if chip == "triple_captain" else 1) * captain[p, gw]
                    + 0.1 * vice[p, gw]
                    + (weights[0] * bench0[p, gw] if players[p].position == "GK" else total(weights[b] * bench_out[p, gw, b] for b in (1, 2, 3)))
                )
                for p in ids
            )

        objective = score - hit_hurdle * paid
        objective += (float(cfg.itb_value) / 10.0) * bank[gw] - starter_risk_expr - bcover_penalty_expr - stack_penalty_expr - gk_cost
        week_objectives.append((DECAY_BASE ** (gw - state.deadline)) * objective)

    week_objectives.append(native_ft_objective(model, weeks, rules, chip_by_gw, ft, joints, DEFAULT_LIVE_FT_OPTIONS, DECAY_BASE))
    model.setObjective(total(week_objectives), sense=highspy.ObjSense.kMaximize)
    asm_elapsed = round(time.perf_counter() - asm_t0, 6)
    handles = {
        "start": start, "captain": captain, "vice": vice,
        "bench0": bench0, "bench_out": bench_out,
        "old": old, "sell_old": sell_old, "new": new, "buy": buy, "sell_new": sell_new,
        "active_old_fh": active_old_fh, "active_new_fh": active_new_fh,
        "bank": bank, "ft": ft, "extra_vars": extra_vars, "j": joints, "no_transfer": no_transfer,
    }
    return model, handles, asm_elapsed


def _lp_kernel_candidate_ids(
    state: ReplayState,
    ids: list[int],
    weeks: list[int],
    players: dict[int, Player],
    xp: dict[tuple[int, int], float],
    xmins: dict[tuple[int, int], float],
    p_dnp: dict[tuple[int, int], float],
    cfg: StartRiskConfig,
    chip_by_gw: dict[int, Chip],
    *,
    time_limit: float,
) -> tuple[list[int], float, float]:
    lp_model, lp_vars, lp_asm = _build_start_risk_milp(
        state, weeks, players, xp, xmins, p_dnp, ids, cfg, chip_by_gw,
        target_gap=0.0, time_limit=time_limit, disable_submip=False,
    )
    lp_model.setOptionValue("solve_relaxation", True)
    lp_model.run()
    lp_run = float(lp_model.getRunTime())
    owned_set = {p.player_id for p in state.squad}
    lp_sol_obj = lp_model.getSolution()
    if not lp_sol_obj.value_valid:
        return _seed_candidate_ids(state, ids, players, xp, xmins, weeks, cfg), lp_run, lp_asm
    lp_sol = lp_sol_obj.col_value
    active_lp: set[int] = set()
    for p in ids:
        activity = 0.0
        for gw in weeks:
            for key in ("new", "buy", "active_new_fh", "start"):
                if (p, gw) in lp_vars[key]:
                    activity += float(lp_sol[lp_vars[key][p, gw].index])
        if activity > 1e-4:
            active_lp.add(p)
    extras: set[int] = set(owned_set) | active_lp
    tot_ev = {p: sum(xp[p, gw] for gw in weeks) for p in ids}
    if lp_sol_obj.dual_valid and len(lp_sol_obj.col_dual) == lp_model.getNumCol():
        col_dual = lp_sol_obj.col_dual
        rc_sum: dict[int, float] = {}
        for p in ids:
            if p in extras:
                continue
            val = 0.0
            for gw in weeks:
                if (p, gw) in lp_vars["buy"]:
                    val += float(col_dual[lp_vars["buy"][p, gw].index])
                if (p, gw) in lp_vars["active_new_fh"]:
                    val += float(col_dual[lp_vars["active_new_fh"][p, gw].index])
                elif (p, gw) in lp_vars["new"]:
                    val += float(col_dual[lp_vars["new"][p, gw].index])
            rc_sum[p] = val
        for pos in sorted({players[p].position for p in rc_sum}):
            pos_cands = sorted((p for p in rc_sum if players[p].position == pos), key=lambda p: (-rc_sum[p], -tot_ev[p], p))
            extras.update(pos_cands[:_LP_KERNEL_TOP_RC_PER_POS])
    top_ev = sorted(ids, key=lambda p: (-tot_ev[p], p))[:_LP_KERNEL_TOP_EV]
    return sorted(extras | set(top_ev)), lp_run, lp_asm


def solve_start_risk_strategic(
    state: ReplayState,
    horizon: int,
    forecast_df: pd.DataFrame,
    cfg: StartRiskConfig,
    chip_calendar: tuple[tuple[int, Chip], ...],
    *,
    target_gap: float = 0.0,
    time_limit_seconds: float = float(DEFAULT_CERTIFIED_TIME_LIMIT_SECONDS),
    require_optimal: bool = True,
    disable_pruning: bool = False,
) -> tuple[Decision, SolverCertificate, dict[int, Player], dict[tuple[int, int], float]]:
    rules = get_rules(state.rules_version)
    validate_squad(state.squad, allow_club_overage=state.deadline > 1)
    validate_chip_calendar(rules, chip_calendar)
    chip_by_gw = dict(chip_calendar)

    solve_t0 = time.perf_counter()
    players, xp, xmins, p_dnp = _forecast_universe_with_dnp(state, horizon, forecast_df)
    weeks = list(range(state.deadline, state.deadline + horizon))
    ids = _exact_undominated_ids(
        state, players, xp, xmins, p_dnp, weeks, cfg, chip_by_gw, disable_pruning=disable_pruning,
    )

    seed_run_time = 0.0
    total_assembly_seconds = 0.0
    seed_model: highspy.Highs | None = None
    seed_vars: dict[str, Any] | None = None
    has_start = False
    if len(ids) > _SEED_MIN_CANDIDATES and time_limit_seconds >= _SEED_MIN_BUDGET_SECONDS:
        has_free_chip = any(chip_by_gw.get(gw) in ("wildcard", "free_hit") for gw in weeks)
        if has_free_chip:
            seed_ids, lp_run_time, lp_asm = _lp_kernel_candidate_ids(
                state, ids, weeks, players, xp, xmins, p_dnp, cfg, chip_by_gw,
                time_limit=min(_LP_TIME_CAP, _LP_TIME_FRACTION * time_limit_seconds),
            )
            seed_run_time += lp_run_time
            total_assembly_seconds += lp_asm
            seed_gap = max(target_gap, 0.0)
            seed_budget = min(
                _SEED_AFTER_LP_CAP,
                max(_SEED_AFTER_LP_MIN, _SEED_AFTER_LP_FRACTION * (time_limit_seconds - seed_run_time)),
            )
        else:
            seed_ids = _seed_candidate_ids(state, ids, players, xp, xmins, weeks, cfg)
            seed_gap = max(target_gap, 0.05)
            seed_budget = min(_SEED_TIME_CAP, _SEED_TIME_FRACTION * time_limit_seconds)
        seed_model, seed_vars, seed_asm = _build_start_risk_milp(
            state, weeks, players, xp, xmins, p_dnp, seed_ids, cfg, chip_by_gw,
            target_gap=seed_gap, time_limit=seed_budget, disable_submip=False,
        )
        total_assembly_seconds += seed_asm
        seed_model.run()
        seed_run_time += float(seed_model.getRunTime())
        has_start = (
            seed_model.getSolution().value_valid
            and seed_model.getInfo().primal_solution_status == highspy.SolutionStatus.kSolutionStatusFeasible
        )

    elapsed_wall = time.perf_counter() - solve_t0
    remaining_budget = (
        max(1e-3, min(time_limit_seconds - seed_run_time - 0.5, time_limit_seconds - elapsed_wall))
        if seed_model is not None
        else max(1e-3, time_limit_seconds)
    )
    model, hvars, full_asm = _build_start_risk_milp(
        state, weeks, players, xp, xmins, p_dnp, ids, cfg, chip_by_gw,
        target_gap=target_gap, time_limit=remaining_budget, disable_submip=has_start,
    )
    assembly_time_seconds = round(total_assembly_seconds + full_asm, 6)
    if has_start and seed_model is not None and seed_vars is not None:
        if not strat_cal._inject_mip_start(seed_model, seed_vars, model, hvars):
            strat_cal._set_highs_heuristics(model, enabled=True)
    model.run()

    info = model.getInfo()
    status = model.getModelStatus()
    if (
        not model.getSolution().value_valid
        or info.primal_solution_status != highspy.SolutionStatus.kSolutionStatusFeasible
    ):
        raise UncertifiedSolveError(
            f"Solve infeasible/no incumbent at GW{state.deadline}: {model.modelStatusToString(status)}"
        )
    if require_optimal and (
        status != highspy.HighsModelStatus.kOptimal or float(info.mip_gap) > max(target_gap, 0.0) + 1e-8
    ):
        raise UncertifiedSolveError(
            f"Optimality failed at GW{state.deadline}: {model.modelStatusToString(status)} gap={float(info.mip_gap)}"
        )

    decision, plans = strat_cal._extract_decision(model, hvars, state, weeks, ids, players, chip_by_gw, rules)
    objective_value, bound = model.getObjectiveValue(), float(info.mip_dual_bound)
    status_str = (
        "OPTIMAL"
        if status == highspy.HighsModelStatus.kOptimal
        else model.modelStatusToString(status).upper().replace(" ", "_")
    )
    cert = SolverCertificate(
        True,
        objective_value,
        bound,
        abs(bound - objective_value),
        float(info.mip_gap),
        status_str,
        round(seed_run_time + float(model.getRunTime()), 6),
        1,
        42,
        f"highs-{model.version()}-f3-dnp",
        "certified" if status == highspy.HighsModelStatus.kOptimal else "time_capped",
        {
            "config_id": cfg.config_id,
            "starter_dnp_penalty": cfg.starter_dnp_penalty,
            "assembly_time_seconds": assembly_time_seconds,
            "plans": plans,
        },
        solver_binary_sha256=replay_solver_binary_sha256(),
    )
    return decision, cert, players, xmins


def _compute_gw_row(
    cfg: StartRiskConfig,
    season: str,
    gw: int,
    chip: Chip | None,
    state: ReplayState,
    decision: Decision,
    cert: SolverCertificate,
    tr: Any,
    players_map: dict[int, Player],
    outcomes_dict: dict[int, Outcome],
) -> dict[str, Any]:
    active_15_ids = decision.lineup.starters + decision.lineup.bench
    active_squad_tuple = tuple(players_map[p] for p in active_15_ids)
    allow_overage = gw > 1 and not decision.transfers and chip != "free_hit"
    scoring_slots, _, _ = resolve_lineup_scoring_slots(
        active_squad_tuple, decision.lineup, outcomes_dict, chip, allow_club_overage=allow_overage,
    )
    scoring_lineup_ids = active_15_ids if chip == "bench_boost" else decision.lineup.starters
    zero_min_out = sum(
        1 for p in scoring_lineup_ids if players_map[p].position != "GK" and outcomes_dict[p].minutes == 0
    )
    zero_min_gk = sum(
        1 for p in scoring_lineup_ids if players_map[p].position == "GK" and outcomes_dict[p].minutes == 0
    )
    autosub_unfilled_0pt = (
        sum(1 for p in scoring_slots if players_map[p].position != "GK" and outcomes_dict[p].minutes == 0)
        if chip != "bench_boost"
        else 0
    )
    return {
        "starter_dnp_penalty": cfg.starter_dnp_penalty,
        "config_id": cfg.config_id,
        "season": season,
        "gw": gw,
        "chip": chip or "none",
        "net_points": int(tr.net),
        "gross_points": int(tr.gross + tr.captain_increment),
        "hit_points": int(tr.hit),
        "paid_hits": int(tr.hit // 4),
        "zero_min_starters": zero_min_out + zero_min_gk,
        "zero_min_outfield_starters": zero_min_out,
        "zero_min_gk_starters": zero_min_gk,
        "autosub_unfilled_0pt": autosub_unfilled_0pt,
        "wall_seconds": float(cert.runtime_seconds),
        "mip_gap": float(cert.relative_gap),
        "status": str(cert.termination_status),
    }


def run_parity_check() -> pd.DataFrame:
    """Verify exact 0%-loss pruning parity on normal (GW1, GW10), BB (GW8), and FH (GW12) at weight=3.0."""
    season = "2025-26"
    prepare_season_cache_with_dnp(season, cache_root=CACHE_ROOT, workers=4)
    anchor, wide_by_gw, outcomes_by_gw = load_cached_season_bundle(season, cache_root=CACHE_ROOT)
    calendar = strat_cal.calendars_for_season(season)[CALENDAR_NAME]
    cfg_base = cfg_for_weight(0.0)
    cfg_test = cfg_for_weight(3.0)
    target_gws = (1, 8, 10, 12)
    rules = get_rules(season)
    state = anchor.to_replay_state(season, rules_id=rules.rules_id)
    states_by_gw: dict[int, ReplayState] = {}
    parity_states_path = CACHE_ROOT / "parity_states.json"
    if parity_states_path.is_file():
        raw_states = json.loads(parity_states_path.read_text(encoding="utf-8"))
        states_by_gw = {int(k): strat_cal._replay_state_from_dict(v) for k, v in raw_states.items()}
    else:
        for gw in range(1, max(target_gws) + 1):
            state = refresh_replay_market(state, wide_by_gw[gw])
            if gw in target_gws:
                states_by_gw[gw] = state
            if gw < max(target_gws):
                eff_h = clipped_replay_horizon(gw, last_gw=38, horizon=DEFAULT_HORIZON)
                dec, cert_w, _, _ = solve_start_risk_strategic(
                    state, eff_h, wide_by_gw[gw], cfg_base, calendar,
                    target_gap=0.0, time_limit_seconds=600.0, require_optimal=True,
                )
                print(f"[Parity warmup] GW{gw:02d}/{max(target_gws) - 1:02d} OPTIMAL ({cert_w.runtime_seconds:.1f}s)", flush=True)
                state = transition(state, dec, outcomes_by_gw[gw]).state
        strat_cal._write_json_atomic(parity_states_path, {str(gw): asdict(st) for gw, st in states_by_gw.items()})

    rows: list[dict[str, Any]] = []
    chip_map = dict(calendar)
    for gw in target_gws:
        eff_h = clipped_replay_horizon(gw, last_gw=38, horizon=DEFAULT_HORIZON)
        _, cert_p, _, _ = solve_start_risk_strategic(
            states_by_gw[gw], eff_h, wide_by_gw[gw], cfg_test, calendar,
            target_gap=0.0, time_limit_seconds=600.0, require_optimal=True, disable_pruning=False,
        )
        _, cert_u, _, _ = solve_start_risk_strategic(
            states_by_gw[gw], eff_h, wide_by_gw[gw], cfg_test, calendar,
            target_gap=0.0, time_limit_seconds=600.0, require_optimal=True, disable_pruning=True,
        )
        diff = abs(cert_p.objective - cert_u.objective)
        passed = diff <= 1e-5
        rows.append({
            "config_id": cfg_test.config_id,
            "season": season,
            "gw": gw,
            "chip": chip_map.get(gw) or "none",
            "obj_pruned": round(cert_p.objective, 6),
            "obj_unpruned": round(cert_u.objective, 6),
            "abs_obj_diff": round(diff, 8),
            "pruned_s": round(cert_p.runtime_seconds, 3),
            "unpruned_s": round(cert_u.runtime_seconds, 3),
            "parity_pass": passed,
        })
        print(f"[Parity] {cfg_test.config_id} GW{gw:02d} ({chip_map.get(gw) or 'none'}): diff={diff:.2e} pass={passed}", flush=True)
        if not passed:
            raise AssertionError(f"Pruning parity failed GW{gw}: diff={diff}")
    df = pd.DataFrame(rows)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUTPUT_DIR / "pruning_parity.csv", index=False)
    print("PARITY_COMPLETE=true", flush=True)
    return df


def _checkpoint_path(config_id: str, season: str) -> Path:
    return CACHE_ROOT / "results" / f"{config_id}__{season}__{CALENDAR_NAME}.json"


def _progress_path(config_id: str, season: str) -> Path:
    return CACHE_ROOT / "progress" / f"{config_id}__{season}__{CALENDAR_NAME}.json"


def run_trajectory(cfg: StartRiskConfig, season: str) -> list[dict[str, Any]]:
    ckpt = _checkpoint_path(cfg.config_id, season)
    if ckpt.is_file():
        payload = json.loads(ckpt.read_text(encoding="utf-8"))
        if payload.get("config_spec") == asdict(cfg) and len(payload.get("gw_rows", [])) == 38:
            print(f"[Traj CACHED] {cfg.config_id} {season}", flush=True)
            return list(payload["gw_rows"])

    anchor, wide_by_gw, outcomes_by_gw = load_cached_season_bundle(season, cache_root=CACHE_ROOT)
    calendar = strat_cal.calendars_for_season(season)[CALENDAR_NAME]
    chip_by_gw = dict(calendar)
    rules = get_rules(season)
    state = anchor.to_replay_state(season, rules_id=rules.rules_id)
    gw_rows: list[dict[str, Any]] = []
    start_gw = 1
    prog = _progress_path(cfg.config_id, season)
    if prog.is_file():
        pp = json.loads(prog.read_text(encoding="utf-8"))
        if pp.get("config_spec") == asdict(cfg) and int(pp.get("last_completed_gw", 0)) >= 1:
            start_gw = int(pp["last_completed_gw"]) + 1
            state = strat_cal._replay_state_from_dict(pp["next_state"])
            gw_rows = list(pp["gw_rows"])
            print(f"[Traj RESUME] {cfg.config_id} {season} from GW{start_gw:02d}", flush=True)

    for gw in range(start_gw, 39):
        forecast_df = wide_by_gw[gw]
        state = refresh_replay_market(state, forecast_df)
        eff_h = clipped_replay_horizon(gw, last_gw=38, horizon=DEFAULT_HORIZON)
        decision, cert, players_map, _ = solve_start_risk_strategic(
            state, eff_h, forecast_df, cfg, calendar,
            target_gap=0.0, time_limit_seconds=600.0, require_optimal=True,
        )
        validate_decision_legality(state, decision)
        tr = transition(state, decision, outcomes_by_gw[gw])
        row = _compute_gw_row(
            cfg, season, gw, chip_by_gw.get(gw), state, decision, cert, tr, players_map, dict(outcomes_by_gw[gw].outcomes),
        )
        gw_rows.append(row)
        state = tr.state
        strat_cal._write_json_atomic(
            prog,
            {"config_spec": asdict(cfg), "last_completed_gw": gw, "next_state": asdict(state), "gw_rows": gw_rows},
        )
        print(
            f"[Traj] {cfg.config_id} {season} GW{gw:02d}/38: net={tr.net} 0m={row['zero_min_starters']} "
            f"gap={cert.relative_gap:.1e} ({cert.runtime_seconds:.1f}s)",
            flush=True,
        )

    assert len(gw_rows) == 38
    assert all(r["status"] == "OPTIMAL" and r["mip_gap"] <= 1e-8 for r in gw_rows)
    strat_cal._write_json_atomic(ckpt, {"config_spec": asdict(cfg), "gw_rows": gw_rows})
    return gw_rows


def _summarize(weekly_df: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    f3_net: dict[str, int] = {}
    for w in WEIGHT_GRID:
        sub_w = weekly_df[weekly_df["starter_dnp_penalty"] == w]
        for scope in (*ALLOWED_SEASONS, "combined"):
            sub = sub_w if scope == "combined" else sub_w[sub_w["season"] == scope]
            net = int(sub["net_points"].sum())
            if w == 0.0:
                f3_net[scope] = net
            nets = sub["net_points"].to_numpy(dtype=float)
            rows.append({
                "starter_dnp_penalty": w,
                "config_id": cfg_for_weight(w).config_id,
                "season": scope,
                "gws": int(len(sub)),
                "optimal_gws": int((sub["status"] == "OPTIMAL").sum()),
                "total_net_points": net,
                "delta_vs_f3": net - f3_net[scope],
                "min_gw_score": int(nets.min()),
                "p10_gw_score": round(float(np.percentile(nets, 10)), 2),
                "zero_min_starters": int(sub["zero_min_starters"].sum()),
                "zero_min_outfield_starters": int(sub["zero_min_outfield_starters"].sum()),
                "zero_min_gk_starters": int(sub["zero_min_gk_starters"].sum()),
                "autosub_unfilled_0pt": int(sub["autosub_unfilled_0pt"].sum()),
                "total_hits": int(sub["paid_hits"].sum()),
                "total_hit_points": int(sub["hit_points"].sum()),
                "wall_seconds": round(float(sub["wall_seconds"].sum()), 2),
            })
    return pd.DataFrame(rows)


def run_sweep() -> None:
    print("serial-safe max_concurrent_runs=1 (physical_cores=4, threads=1, gap=0.0, cap=600s)", flush=True)
    for season in ALLOWED_SEASONS:
        prepare_season_cache_with_dnp(season, cache_root=CACHE_ROOT, workers=4)

    all_rows: list[dict[str, Any]] = []
    for w in WEIGHT_GRID:
        cfg = cfg_for_weight(w)
        for season in ALLOWED_SEASONS:
            all_rows.extend(run_trajectory(cfg, season))

    weekly_df = pd.DataFrame(all_rows).sort_values(["starter_dnp_penalty", "season", "gw"])
    summary_df = _summarize(weekly_df)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    weekly_df.to_csv(OUTPUT_DIR / "start_risk_grid_weekly.csv", index=False)
    summary_df.to_csv(OUTPUT_DIR / "start_risk_grid_summary.csv", index=False)
    print("\n=== 76-GW START-RISK GRID SUMMARY ===")
    print(summary_df.to_string(index=False))
    print("SWEEP_COMPLETE=true", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("cache", "parity", "sweep"), required=True)
    args = parser.parse_args()
    if args.phase == "cache":
        for season in ALLOWED_SEASONS:
            prepare_season_cache_with_dnp(season, cache_root=CACHE_ROOT, workers=4)
    elif args.phase == "parity":
        run_parity_check()
    else:
        run_sweep()


if __name__ == "__main__":
    main()

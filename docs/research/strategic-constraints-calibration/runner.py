"""Isolated past-season empirical audit & lever sweep for Strategic Arm constraints (#345)."""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, as_completed, wait
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import sys
import time
from typing import Any, Literal, cast
import urllib.request

import highspy
import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[3]
IDEATION_DIR = REPO / "docs/research/candidate-ideation"
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
if str(IDEATION_DIR) not in sys.path:
    sys.path.insert(0, str(IDEATION_DIR))

from backtesting.historical_qualification import (  # noqa: E402
    PREDECLARED_GUARDRAIL_CALENDARS_ONE_CHIP_SET,
    PREDECLARED_GUARDRAIL_CALENDARS_TWO_CHIP_SETS,
)
from backtesting.ownership_anchor import UniverseSchema, solve_ownership_anchor  # noqa: E402
from backtesting.replay_state import (  # noqa: E402
    Decision,
    Lineup,
    Outcome,
    OutcomeBatch,
    Player,
    ReplayState,
    resolve_lineup_scoring_slots,
    score_lineup,
    state_hash,
    transition,
    validate_squad,
)
from backtesting.rolling_replay import (  # noqa: E402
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
from commands.run_stage_a_and_b import MIRROR_ROOT, _outcomes_for_gw  # noqa: E402
from historical_replay_inputs import stage_s1_inputs  # noqa: E402
from models.scoring_matrix import Position  # noqa: E402
from run_s1_replay import champion_factory, forecast  # noqa: E402
from s2_historical_replay_inputs import stage_s2_inputs  # noqa: E402
from solver.live_ft_policy import DEFAULT_LIVE_FT_OPTIONS  # noqa: E402
from solver.scenarios import effective_horizon_scale  # noqa: E402
from solver.xmins_risk import bench_cover_contribution, outfield_starter_risk_penalty  # noqa: E402

ALLOWED_SEASONS: frozenset[str] = frozenset({"2025-26", "2024-25"})
CONFIG_ROOT: Path = REPO / "config"
DEFAULT_CACHE_ROOT: Path = REPO / ".tmp/agent/strategic-constraints-calibration"
OUTPUT_DIR: Path = Path(__file__).resolve().parent

BenchCoverMode = Literal["legacy_15", "outfield_only", "outfield_unified", "outfield_additive", "off"]
FhCoverMode = Literal["same", "off", "light_outfield"]

_SEED_MIN_CANDIDATES = 85
_SEED_MIN_BUDGET_SECONDS = 15.0
_SEED_TOP_NAILED = 25
_SEED_TOP_EV = 45
_LP_KERNEL_TOP_EV = 10
_LP_KERNEL_TOP_RC_PER_POS = 5
_LP_KERNEL_GAP = 0.0
_HEURISTIC_SEED_GAP = 0.05
_LP_TIME_FRACTION = 0.15
_LP_TIME_CAP = 6.0
_SEED_AFTER_LP_FRACTION = 0.22
_SEED_AFTER_LP_MIN = 1.5
_SEED_AFTER_LP_CAP = 13.0
_SEED_TIME_FRACTION = 0.2
_SEED_TIME_CAP = 9.5

STAGE1_PAIRED_IDS: tuple[str, ...] = (
    "B0_current",
    "B1_unconstrained_risk",
    "C1_outfield_only_1p5",
    "C2_unified_0p5",
    "C3_unified_1p0",
    "C4_unified_1p5",
    "C6_additive_1p0_1p0",
    "C8_cover_off",
    "S1_pen_4",
    "S3_floor_60",
    "S5_gk_starter_risk",
    "S6_captain_2x",
    "S7_starter_off",
    "K1_bb_waive_starter_cover",
    "K2_bb_waive_all_risk",
    "K4_fh_cover_light_def_off",
    "K5_fh_cover_off_def_off",
    "H1_hit_0p0",
    "H2_hit_0p8",
    "H5_hit_lim2",
    "D1_def_off",
    "G1_gk_off",
    "G3_gk_1p5_injwaive",
    "W1_bw_light",
)
CURATED_STAGE1_IDS: frozenset[str] = frozenset(STAGE1_PAIRED_IDS)


def available_ram_gib() -> float:
    """Read Linux MemAvailable in GiB from /proc/meminfo."""
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                kb = int(line.split()[1])
                return kb / (1024.0 * 1024.0)
    return 8.0


def _resolve_workers(requested: int) -> int:
    return min(max(1, int(requested)), 2) if available_ram_gib() >= 3.5 else 1


def _require_ram_headroom() -> None:
    avail = available_ram_gib()
    if avail < 3.0:
        raise RuntimeError(f"Available RAM dropped below 3.0 GiB ({avail:.2f} GiB); stopping safely")


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp")
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    tmp.replace(path)


def _cfg_spec(cfg: StrategicConstraintConfig) -> dict[str, Any]:
    return {k: list(v) if isinstance(v, tuple) else v for k, v in asdict(cfg).items()}


@dataclass(frozen=True)
class StrategicConstraintConfig:
    """Isolated experimental Strategic Arm constraint configuration."""

    config_id: str
    block: str = "baseline"
    bench_cover_mode: BenchCoverMode = "legacy_15"
    bench_cover_min: int = 12
    bench_cover_xmins: float = 65.0
    bench_cover_penalty: float = 1.5
    pos_cover_penalty: float = 1.5
    starter_xmins_floor: float = 65.0
    starter_xmins_penalty: float = 10.0
    xmins_ramp_width: float = 30.0
    include_gk_starter_risk: bool = False
    captain_risk_mult: float = 0.0
    hit_friction: float = 1.8
    scale_hit_friction: bool = True
    weekly_hit_limit: int = 1
    def_stack_cap: int = 2
    def_stack_penalty: float = 1.2
    gk_transfer_friction: float = 1.5
    scale_gk_friction: bool = True
    gk_waive_if_injured: bool = False
    bench_weights: tuple[float, float, float, float] = (0.03, 0.21, 0.06, 0.002)
    bb_waive_starter_risk: bool = False
    bb_waive_bench_cover: bool = False
    bb_waive_def_stack: bool = False
    bb_waive_gk_friction: bool = False
    fh_bench_cover_mode: FhCoverMode = "same"
    fh_waive_def_stack: bool = False


def validate_season(season: str) -> None:
    """Fail-closed guard barring sealed 2026-27 data."""
    if season not in ALLOWED_SEASONS:
        raise ValueError(f"Season {season!r} is barred; allowed={sorted(ALLOWED_SEASONS)}")


def calendars_for_season(season: str) -> dict[str, tuple[tuple[int, Chip], ...]]:
    """Return predeclared K=3 chip calendars for the given historical season."""
    validate_season(season)
    if get_rules(season).two_chip_sets:
        return dict(PREDECLARED_GUARDRAIL_CALENDARS_TWO_CHIP_SETS)
    return dict(PREDECLARED_GUARDRAIL_CALENDARS_ONE_CHIP_SET)


def _download_checked(url: str, dest: Path, expected_sha256: str) -> None:
    if dest.is_file() and hashlib.sha256(dest.read_bytes()).hexdigest() == expected_sha256:
        return
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "fpl-jubilee-ascent-research"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
            actual = hashlib.sha256(data).hexdigest()
            if actual != expected_sha256:
                raise ValueError(f"SHA-256 mismatch for {url}: got {actual}, expected {expected_sha256}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            return
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt < 2:
                time.sleep(1.0 + attempt)
    raise RuntimeError(f"Failed downloading mirror file {url} -> {dest}: {last_err}")


def hydrate_mirrors(season: str) -> None:
    """Ensure required empirical mirror files for `season` exist and match manifest SHA-256."""
    validate_season(season)
    manifest_name = f"dev_mirror_{season.replace('-', '_')}_manifest.json"
    manifest = json.loads((CONFIG_ROOT / manifest_name).read_text(encoding="utf-8"))
    settled_end_gw = 7 if season == "2025-26" else 1
    seen_rel: dict[str, tuple[str, str]] = {}
    for origin in manifest["origins"]:
        gw = int(origin["gw"])
        labels: list[str] = ["bootstrap", "fixtures"]
        if gw <= settled_end_gw:
            labels.append("settled_outcomes")
        for label in labels:
            meta = origin.get(label)
            if not isinstance(meta, dict):
                continue
            rel = meta.get("local_relpath")
            url = meta.get("url")
            sha = meta.get("blob_sha256")
            if rel and url and sha and rel not in seen_rel:
                seen_rel[str(rel)] = (str(url), str(sha))
    downloaded = 0
    for rel, (url, sha) in seen_rel.items():
        dest = MIRROR_ROOT / rel
        existed = dest.is_file()
        _download_checked(url, dest, sha)
        if not existed:
            downloaded += 1
    if downloaded:
        print(f"[hydrate] {season}: downloaded {downloaded} verified mirror files", flush=True)


def _normalize_wide_forecast_types(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in ("player_id", "position_id", "club_id", "now_cost"):
        out[col] = out[col].astype(int)
    out["purchase_eligible"] = out["purchase_eligible"].astype(bool)
    return out


def _generate_one_gw_forecast(args: tuple[str, Path, Path, Path, int, str]) -> int:
    season, season_dir, proj_out, seed, gw, deadline = args
    _, factory, _ = champion_factory()
    wide_path = season_dir / "wide_forecasts" / f"gw{gw:02d}.parquet"
    if wide_path.is_file():
        return gw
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
    wide.to_parquet(wide_path, index=False)
    return gw


def prepare_season_cache(
    season: str,
    cache_root: Path = DEFAULT_CACHE_ROOT,
    *,
    max_new_gws: int | None = None,
    workers: int = 1,
) -> bool:
    """Stage historical inputs and precompute Champion wide forecasts & GW1 anchor.

    Returns True if all 38 wide forecasts and meta.json are ready.
    """
    validate_season(season)
    hydrate_mirrors(season)
    champ_name, _, _ = champion_factory()
    season_dir = cache_root / season
    wide_dir = season_dir / "wide_forecasts"
    meta_path = season_dir / "meta.json"
    all_wide_ready = all((wide_dir / f"gw{gw:02d}.parquet").is_file() for gw in range(1, 39))
    if meta_path.is_file() and all_wide_ready:
        existing = json.loads(meta_path.read_text(encoding="utf-8"))
        if existing.get("champion") == champ_name:
            return True

    season_dir.mkdir(parents=True, exist_ok=True)
    wide_dir.mkdir(parents=True, exist_ok=True)
    prior_seed = "2024-25" if season == "2025-26" else "2023-24"
    seed_dir = season_dir / "seed" / f"seed_{prior_seed}"
    staged_ok = (
        (season_dir / "verified_inputs/gw38/market.parquet").is_file()
        and (season_dir / "verified_inputs/gw38/snapshots").is_dir()
        and (seed_dir / "players.parquet").is_file()
    )
    if staged_ok:
        manifest_name = f"dev_mirror_{season.replace('-', '_')}_manifest.json"
        manifest = json.loads((CONFIG_ROOT / manifest_name).read_text(encoding="utf-8"))
        seed = seed_dir
    else:
        manifest, seed = stage_s1_inputs(season_dir) if season == "2025-26" else stage_s2_inputs(season_dir)

    deadlines = {int(origin["gw"]): str(origin["deadline_utc"]) for origin in manifest["origins"]}
    proj_out = season_dir / "champ_projections"
    pending_gws = [gw for gw in range(1, 39) if not (wide_dir / f"gw{gw:02d}.parquet").is_file()]
    if max_new_gws is not None:
        pending_gws = pending_gws[:max_new_gws]

    if pending_gws:
        tasks = [(season, season_dir, proj_out, seed, gw, deadlines[gw]) for gw in pending_gws]
        eff_workers = _resolve_workers(workers)
        if eff_workers > 1 and len(tasks) > 1:
            with ProcessPoolExecutor(max_workers=eff_workers) as pool:
                futs = [pool.submit(_generate_one_gw_forecast, t) for t in tasks]
                for fut in as_completed(futs):
                    fut.result()
        else:
            for t in tasks:
                _generate_one_gw_forecast(t)

    if not all((wide_dir / f"gw{gw:02d}.parquet").is_file() for gw in range(1, 39)):
        return False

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
        "anchor": anchor.to_dict(),
    }
    meta_path.write_text(json.dumps(meta, indent=2, sort_keys=True), encoding="utf-8")
    return True


def load_cached_season_bundle(
    season: str,
    cache_root: Path = DEFAULT_CACHE_ROOT,
) -> tuple[Any, dict[int, pd.DataFrame], dict[int, OutcomeBatch]]:
    """Load cached anchor, 38 wide Champion forecasts, and settled OutcomeBatches."""
    validate_season(season)
    season_dir = cache_root / season
    meta = json.loads((season_dir / "meta.json").read_text(encoding="utf-8"))
    anchor = solve_ownership_anchor_from_meta(meta["anchor"])
    wide_by_gw = {
        gw: _normalize_wide_forecast_types(
            pd.read_parquet(season_dir / "wide_forecasts" / f"gw{gw:02d}.parquet")
        )
        for gw in range(1, 39)
    }
    outcomes_by_gw = {gw: _outcomes_for_gw(season, gw) for gw in range(1, 39)}
    return anchor, wide_by_gw, outcomes_by_gw


_WORKER_SEASON_CACHE: dict[tuple[str, str], tuple[Any, dict[int, pd.DataFrame], dict[int, OutcomeBatch]]] = {}


def _get_cached_season_bundle(
    season: str,
    cache_root: Path = DEFAULT_CACHE_ROOT,
) -> tuple[Any, dict[int, pd.DataFrame], dict[int, OutcomeBatch]]:
    key = (season, str(cache_root.resolve()))
    if key not in _WORKER_SEASON_CACHE:
        _WORKER_SEASON_CACHE[key] = load_cached_season_bundle(season, cache_root=cache_root)
    return _WORKER_SEASON_CACHE[key]


def solve_ownership_anchor_from_meta(raw: dict[str, Any]) -> Any:
    from backtesting.ownership_anchor import OwnershipAnchor

    return OwnershipAnchor.from_dict(raw)


def _forecast_universe(
    state: ReplayState,
    horizon: int,
    forecasts: pd.DataFrame,
) -> tuple[dict[int, Player], dict[tuple[int, int], float], dict[tuple[int, int], float]]:
    weeks = range(state.deadline, state.deadline + horizon)
    required = {"player_id", "position_id", "club_id", "now_cost", "purchase_eligible"}
    required.update(f"{gw}_{suffix}" for gw in weeks for suffix in ("Pts", "xMins"))
    if not required <= set(forecasts.columns) or forecasts.empty:
        raise ValueError("Incomplete forecast columns")
    players: dict[int, Player] = {}
    points: dict[tuple[int, int], float] = {}
    minutes: dict[tuple[int, int], float] = {}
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
    return players, points, minutes


def _week_bcover_mode(cfg: StrategicConstraintConfig, chip: Chip | None) -> tuple[BenchCoverMode, float]:
    if chip == "bench_boost" and cfg.bb_waive_bench_cover:
        return "off", 0.0
    if chip == "free_hit":
        if cfg.fh_bench_cover_mode == "off":
            return "off", 0.0
        if cfg.fh_bench_cover_mode == "light_outfield":
            return "outfield_only", 0.5
    return cfg.bench_cover_mode, float(cfg.bench_cover_penalty)


def _week_bcover_active_for_pos(
    cfg: StrategicConstraintConfig,
    chip: Chip | None,
    pos: Position,
) -> bool:
    mode, pen = _week_bcover_mode(cfg, chip)
    if mode == "off":
        return False
    if mode == "outfield_additive":
        active_pen = pen > 0.0 or cfg.pos_cover_penalty > 0.0
    else:
        active_pen = pen > 0.0
    if not active_pen:
        return False
    if mode == "legacy_15":
        return cfg.bench_cover_min > 0
    return pos != "GK"


def _week_starter_risk_coeff(
    cfg: StrategicConstraintConfig,
    chip: Chip | None,
    pos: Position,
    xmins_val: float,
) -> float:
    if cfg.starter_xmins_penalty <= 0.0:
        return 0.0
    if chip == "bench_boost" and cfg.bb_waive_starter_risk:
        return 0.0
    is_risk_pos = (pos != "GK") or cfg.include_gk_starter_risk
    return outfield_starter_risk_penalty(
        xmins_val,
        floor=cfg.starter_xmins_floor,
        penalty=cfg.starter_xmins_penalty,
        ramp_width=cfg.xmins_ramp_width,
        is_outfield=is_risk_pos,
    )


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
    weeks: list[int],
    cfg: StrategicConstraintConfig,
    chip_by_gw: dict[int, Chip],
    *,
    disable_pruning: bool = False,
) -> list[int]:
    owned_set = {p.player_id for p in state.squad}
    if disable_pruning:
        return sorted(
            p for p, pl in players.items() if p in owned_set or pl.purchase_eligible
        )
    k_by_pos: dict[Position, int] = {"GK": 2, "D": 3, "M": 3, "F": 3}
    starter_penalty = {
        (p, gw): _week_starter_risk_coeff(cfg, chip_by_gw.get(gw), pl.position, xmins[p, gw])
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
    cfg: StrategicConstraintConfig,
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


def _set_highs_heuristics(model: highspy.Highs, *, enabled: bool) -> None:
    model.setOptionValue("mip_heuristic_effort", 0.05 if enabled else 0.0)
    for opt in (
        "mip_heuristic_run_rens",
        "mip_heuristic_run_rins",
        "mip_heuristic_run_feasibility_jump",
        "mip_heuristic_run_shifting",
        "mip_heuristic_run_zi_round",
    ):
        model.setOptionValue(opt, enabled)
    if not enabled:
        model.setOptionValue("mip_heuristic_run_root_reduced_cost", True)


def _build_experimental_milp(
    state: ReplayState,
    weeks: list[int],
    players: dict[int, Player],
    xp: dict[tuple[int, int], float],
    xmins: dict[tuple[int, int], float],
    ids: list[int],
    cfg: StrategicConstraintConfig,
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
        _set_highs_heuristics(model, enabled=False)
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

    # Fixed Live FT policy (DEFAULT_LIVE_FT_OPTIONS)
    ft_base_val = float(DEFAULT_LIVE_FT_OPTIONS["ft_value"])
    ft_val_map = cast(dict[str, float], DEFAULT_LIVE_FT_OPTIONS["ft_value_list"])
    ft_value = {f: sum(float(ft_val_map.get(str(n), ft_base_val)) for n in range(f + 1)) for f in ft_states}
    ft_use_pen = float(DEFAULT_LIVE_FT_OPTIONS["ft_use_penalty"])
    ft_overflow_pen = float(DEFAULT_LIVE_FT_OPTIONS["ft_overflow_penalty"])
    spare_hold_w = float(DEFAULT_LIVE_FT_OPTIONS["spare_ft_hold_weight"])
    ft_hold_weights = {f: spare_hold_w * max(0.0, ft_value[f] - ft_value[1]) for f in ft_states}
    decay_base = 0.85

    horizon = len(weeks)
    scale = effective_horizon_scale(horizon, decay_base=decay_base)
    eff_hit_friction = float(cfg.hit_friction) * (scale if cfg.scale_hit_friction else 1.0)
    hit_hurdle = 4.0 + eff_hit_friction
    raw_gk_friction = float(cfg.gk_transfer_friction) * (scale if cfg.scale_gk_friction else 1.0)
    owned_gks = [p.player_id for p in state.squad if p.position == "GK"]
    injured_gk_now = max((xmins[p, state.deadline] for p in owned_gks), default=0.0) < cfg.starter_xmins_floor

    clubs = sorted({p.club for p in players.values()})
    held_club_counts: Counter[int] = Counter(p.club for p in state.squad)
    club_excess: dict[int, int] = (
        {club: max(0, held_club_counts.get(club, 0) - 3) for club in clubs}
        if state.deadline > 1
        else {}
    )
    has_club_overage: bool = any(v > 0 for v in club_excess.values())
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
        allow_hold_overage: bool = has_club_overage and chip != "free_hit"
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
        ft_use = total(n * v for (_, n), v in jvars.items()) if not free else 0
        scoring_lineup = {p: active[p] if chip == "bench_boost" else start[p, gw] for p in ids}

        # 1. Starter xMins Risk Ramp (outfield + optional GKP + optional Captain 2x)
        risk_coeffs = {
            p: c
            for p in ids
            if (c := _week_starter_risk_coeff(cfg, chip, players[p].position, xmins[p, gw])) > 0.0
        }
        floor_penalty: Any = total(coeff * scoring_lineup[p] for p, coeff in risk_coeffs.items()) if risk_coeffs else 0
        if cfg.captain_risk_mult > 0.0 and risk_coeffs:
            floor_penalty += float(cfg.captain_risk_mult) * total(coeff * captain[p, gw] for p, coeff in risk_coeffs.items())

        # 2. Bench / Injury Cover Protection
        bcover_mode, bcover_pen = _week_bcover_mode(cfg, chip)
        bcover_penalty_expr: Any = 0
        if bcover_mode == "legacy_15" and bcover_pen > 0.0 and cfg.bench_cover_min > 0:
            cover = model.addVariable(lb=0)
            extra_vars["bcover", gw] = cover
            model.addConstr(
                cover
                + total(
                    c * active[p]
                    for p in ids
                    if (c := bench_cover_contribution(xmins[p, gw], bench_cover_xmins=cfg.bench_cover_xmins, ramp_width=cfg.xmins_ramp_width)) > 0.0
                )
                >= cfg.bench_cover_min
            )
            bcover_penalty_expr = bcover_pen * cover
        elif bcover_mode == "outfield_only" and bcover_pen > 0.0:
            s_out = model.addVariable(lb=0)
            extra_vars["bcover_out", gw] = s_out
            model.addConstr(
                s_out
                + total(
                    c * active[p]
                    for p in outfield
                    if (c := bench_cover_contribution(xmins[p, gw], bench_cover_xmins=cfg.bench_cover_xmins, ramp_width=cfg.xmins_ramp_width)) > 0.0
                )
                >= 11
            )
            bcover_penalty_expr = bcover_pen * s_out
        elif bcover_mode == "outfield_unified" and bcover_pen > 0.0:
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
            model.addConstr(bc_s + total(c * active[p] for p, c in c_out.items()) >= 11)
            model.addConstr(s_d + total(c_out[p] * active[p] for p in defs if p in c_out) >= 4)
            model.addConstr(s_m + total(c_out[p] * active[p] for p in mids if p in c_out) >= 3)
            model.addConstr(s_f + total(c_out[p] * active[p] for p in fwds if p in c_out) >= 2)
            model.addConstr(bc_s >= s_d + s_m + s_f)
            bcover_penalty_expr = bcover_pen * bc_s
        elif bcover_mode == "outfield_additive" and (bcover_pen > 0.0 or cfg.pos_cover_penalty > 0.0):
            s_out = model.addVariable(lb=0)
            s_d = model.addVariable(lb=0)
            s_m = model.addVariable(lb=0)
            s_f = model.addVariable(lb=0)
            extra_vars["bcover_out", gw] = s_out
            extra_vars["bcover_d", gw] = s_d
            extra_vars["bcover_m", gw] = s_m
            extra_vars["bcover_f", gw] = s_f
            c_out = {
                p: c
                for p in outfield
                if (c := bench_cover_contribution(xmins[p, gw], bench_cover_xmins=cfg.bench_cover_xmins, ramp_width=cfg.xmins_ramp_width)) > 0.0
            }
            model.addConstr(s_out + total(c * active[p] for p, c in c_out.items()) >= 11)
            model.addConstr(s_d + total(c_out[p] * active[p] for p in defs if p in c_out) >= 4)
            model.addConstr(s_m + total(c_out[p] * active[p] for p in mids if p in c_out) >= 3)
            model.addConstr(s_f + total(c_out[p] * active[p] for p in fwds if p in c_out) >= 2)
            bcover_penalty_expr = bcover_pen * s_out + float(cfg.pos_cover_penalty) * (s_d + s_m + s_f)

        # 3. Defensive Stack Limiter
        def_stack_active = (
            cfg.def_stack_cap < 5
            and cfg.def_stack_penalty > 0.0
            and not (chip == "bench_boost" and cfg.bb_waive_def_stack)
            and not (chip == "free_hit" and cfg.fh_waive_def_stack)
        )
        stack_penalty_expr: Any = 0
        if def_stack_active:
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

        # 4. GK Transfer Friction
        gk_waived = (
            free
            or (chip == "bench_boost" and cfg.bb_waive_gk_friction)
            or (cfg.gk_waive_if_injured and gw == state.deadline and injured_gk_now)
        )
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

        ft_gain = total(ft_value[f] * ft[gw + 1, f] for f in ft_states) - total(ft_value[f] * ft[gw, f] for f in ft_states)
        if spare_hold_w > 0.0 and gw < weeks[-1] and not free:
            ft_gain += total(
                ft_hold_weights[next_f] * v
                for (previous, n), v in jvars.items()
                if (next_f := next_free_transfers(rules, previous, n, chip, gw)) >= 2
                and not (
                    gw > 1
                    and not (rules.afcon_gw15_topup and gw == 15)
                    and max(previous - n, 0) + 1 > rules.free_transfer_cap
                )
            )
        if ft_overflow_pen > 0.0 and not free:
            overflow_vars = [
                v
                for (previous, n), v in jvars.items()
                if gw > 1
                and not (rules.afcon_gw15_topup and gw == 15)
                and max(previous - n, 0) + 1 > rules.free_transfer_cap
            ]
            if overflow_vars:
                ft_gain -= ft_overflow_pen * total(overflow_vars)

        objective = score - hit_hurdle * paid - ft_use_pen * ft_use
        objective += ft_gain + 0.008 * bank[gw] - floor_penalty - bcover_penalty_expr - stack_penalty_expr - gk_cost
        week_objectives.append((decay_base ** (gw - state.deadline)) * objective)

    model.setObjective(total(week_objectives), sense=highspy.ObjSense.kMaximize)
    asm_elapsed = round(time.perf_counter() - asm_t0, 6)
    handles = {
        "start": start,
        "captain": captain,
        "vice": vice,
        "bench0": bench0,
        "bench_out": bench_out,
        "old": old,
        "sell_old": sell_old,
        "new": new,
        "buy": buy,
        "sell_new": sell_new,
        "active_old_fh": active_old_fh,
        "active_new_fh": active_new_fh,
        "bank": bank,
        "ft": ft,
        "extra_vars": extra_vars,
        "j": joints,
        "no_transfer": no_transfer,
    }
    return model, handles, asm_elapsed


def _lp_kernel_candidate_ids(
    state: ReplayState,
    ids: list[int],
    weeks: list[int],
    players: dict[int, Player],
    xp: dict[tuple[int, int], float],
    xmins: dict[tuple[int, int], float],
    cfg: StrategicConstraintConfig,
    chip_by_gw: dict[int, Chip],
    *,
    time_limit: float,
) -> tuple[list[int], float, float]:
    lp_model, lp_vars, lp_asm = _build_experimental_milp(
        state,
        weeks,
        players,
        xp,
        xmins,
        ids,
        cfg,
        chip_by_gw,
        target_gap=0.0,
        time_limit=time_limit,
        disable_submip=False,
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
            if (p, gw) in lp_vars["new"]:
                activity += float(lp_sol[lp_vars["new"][p, gw].index])
            if (p, gw) in lp_vars["buy"]:
                activity += float(lp_sol[lp_vars["buy"][p, gw].index])
            if (p, gw) in lp_vars["active_new_fh"]:
                activity += float(lp_sol[lp_vars["active_new_fh"][p, gw].index])
            if (p, gw) in lp_vars["start"]:
                activity += float(lp_sol[lp_vars["start"][p, gw].index])
        if activity > 1e-4:
            active_lp.add(p)
    extras: set[int] = set(owned_set) | active_lp
    tot_ev = {p: sum(xp[p, gw] for gw in weeks) for p in ids}
    if lp_sol_obj.dual_valid and len(lp_sol_obj.col_dual) == lp_model.getNumCol():
        col_dual = lp_sol_obj.col_dual

        def _gw_rc(p: int, gw: int) -> float:
            rc = float(col_dual[lp_vars["buy"][p, gw].index]) if (p, gw) in lp_vars["buy"] else 0.0
            if (p, gw) in lp_vars["active_new_fh"]:
                return rc + float(col_dual[lp_vars["active_new_fh"][p, gw].index])
            if (p, gw) in lp_vars["new"]:
                return rc + float(col_dual[lp_vars["new"][p, gw].index])
            return rc

        rc_sum = {p: sum(_gw_rc(p, gw) for gw in weeks) for p in ids if p not in extras}
        for pos in sorted({players[p].position for p in rc_sum}):
            pos_cands = sorted((p for p in rc_sum if players[p].position == pos), key=lambda p: (-rc_sum[p], -tot_ev[p], p))
            extras.update(pos_cands[:_LP_KERNEL_TOP_RC_PER_POS])
    top_ev = sorted(ids, key=lambda p: (-tot_ev[p], p))[:_LP_KERNEL_TOP_EV]
    return sorted(extras | set(top_ev)), lp_run, lp_asm


def _inject_mip_start(
    seed_model: highspy.Highs,
    seed_vars: dict[str, Any],
    target_model: highspy.Highs,
    target_vars: dict[str, Any],
) -> bool:
    if (
        not seed_model.getSolution().value_valid
        or seed_model.getInfo().primal_solution_status != highspy.SolutionStatus.kSolutionStatusFeasible
    ):
        return False
    s_sol = seed_model.getSolution().col_value
    col_vals = [0.0] * target_model.getNumCol()
    for key_group in (
        "start",
        "captain",
        "vice",
        "bench0",
        "bench_out",
        "old",
        "sell_old",
        "new",
        "buy",
        "sell_new",
        "active_old_fh",
        "active_new_fh",
        "bank",
        "ft",
        "extra_vars",
        "no_transfer",
    ):
        s_map, t_map = seed_vars[key_group], target_vars[key_group]
        for key, s_var in s_map.items():
            if key in t_map:
                col_vals[t_map[key].index] = s_sol[s_var.index]
    for gw, s_j in seed_vars["j"].items():
        t_j = target_vars["j"][gw]
        for fn, s_var in s_j.items():
            if fn in t_j:
                col_vals[t_j[fn].index] = s_sol[s_var.index]
    return target_model.setSolution(len(col_vals), list(range(len(col_vals))), col_vals) == highspy.HighsStatus.kOk


def _extract_decision(
    model: highspy.Highs,
    hvars: dict[str, Any],
    state: ReplayState,
    weeks: list[int],
    ids: list[int],
    players: dict[int, Player],
    chip_by_gw: dict[int, Chip],
    rules: Any,
) -> tuple[Decision, list[dict[str, Any]]]:
    col_vals = list(model.getSolution().col_value)

    def _val(var: Any) -> float:
        return col_vals[var.index]

    def _selected(values: Any, gw: int) -> tuple[int, ...]:
        return tuple(p for p in ids if _val(values[p, gw]) > 0.5)

    gks = [p for p in ids if players[p].position == "GK"]
    outfield = [p for p in ids if players[p].position != "GK"]
    owned_ids = {p.player_id for p in state.squad}
    ft_states = list(range(rules.free_transfer_cap + 1))

    def _lineup_for_gw(gw: int) -> dict[str, Any]:
        starters_gw = _selected(hvars["start"], gw)
        captain_gw = _selected(hvars["captain"], gw)[0]
        vice_gw = _selected(hvars["vice"], gw)[0]
        if gks and (gks[0], gw) in hvars["bench0"]:
            bench0_gk = next(p for p in gks if _val(hvars["bench0"][p, gw]) > 0.5)
            bench_slots = tuple(
                next(p for p in outfield if _val(hvars["bench_out"][p, gw, slot]) > 0.5)
                for slot in (1, 2, 3)
            )
            bench_gw: tuple[int, ...] = (bench0_gk, *bench_slots)
        else:
            starter_set = set(starters_gw)
            active_gw = tuple(
                p
                for p in ids
                if (_val(hvars["old"][p, gw]) if p in owned_ids else 0.0) + _val(hvars["new"][p, gw]) > 0.5
            )
            bench_gks = tuple(p for p in active_gw if p not in starter_set and players[p].position == "GK")
            bench_out = tuple(p for p in active_gw if p not in starter_set and players[p].position != "GK")
            bench_gw = (*bench_gks, *bench_out)
        return {"starters": starters_gw, "bench": bench_gw, "captain": captain_gw, "vice": vice_gw}

    plans: list[dict[str, Any]] = []
    for gw in weeks:
        outgoing = tuple(
            p
            for p in ids
            if _val(hvars["sell_new"][p, gw]) + (_val(hvars["sell_old"][p, gw]) if p in owned_ids else 0.0) > 0.5
        )
        incoming = _selected(hvars["buy"], gw)
        plans.append(
            {
                "gw": gw,
                "transfers_out": outgoing,
                "transfers_in": incoming,
                "bank": round(_val(hvars["bank"][gw])),
                "free_transfers": next(f for f in ft_states if _val(hvars["ft"][gw, f]) > 0.5),
                "post_free_transfers": next(f for f in ft_states if _val(hvars["ft"][gw + 1, f]) > 0.5),
                "chip": chip_by_gw.get(gw),
                "lineup": _lineup_for_gw(gw),
            }
        )
    first = weeks[0]
    first_lineup = plans[0]["lineup"]
    lineup = Lineup(first_lineup["starters"], first_lineup["bench"], first_lineup["captain"], first_lineup["vice"])
    decision = Decision(
        tuple(zip(plans[0]["transfers_out"], (players[p] for p in plans[0]["transfers_in"]), strict=True)),
        lineup,
        state_hash(state),
        state.deadline,
        chip_by_gw.get(first),
    )
    return decision, plans


def solve_experimental_strategic(
    state: ReplayState,
    horizon: int,
    forecast_df: pd.DataFrame,
    cfg: StrategicConstraintConfig,
    chip_calendar: tuple[tuple[int, Chip], ...],
    *,
    target_gap: float = 0.005,
    time_limit_seconds: float = 15.0,
    require_optimal: bool = False,
    disable_pruning: bool = False,
) -> tuple[Decision, SolverCertificate, dict[int, Player], dict[tuple[int, int], float]]:
    """Solve 1..6 GW Strategic MILP with experimental constraints and return decision + universe."""
    rules = get_rules(state.rules_version)
    validate_squad(state.squad, allow_club_overage=state.deadline > 1)
    validate_chip_calendar(rules, chip_calendar)
    chip_by_gw = dict(chip_calendar)

    solve_t0 = time.perf_counter()
    players, xp, xmins = _forecast_universe(state, horizon, forecast_df)
    weeks = list(range(state.deadline, state.deadline + horizon))
    ids = _exact_undominated_ids(
        state,
        players,
        xp,
        xmins,
        weeks,
        cfg,
        chip_by_gw,
        disable_pruning=disable_pruning,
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
                state,
                ids,
                weeks,
                players,
                xp,
                xmins,
                cfg,
                chip_by_gw,
                time_limit=min(_LP_TIME_CAP, _LP_TIME_FRACTION * time_limit_seconds),
            )
            seed_run_time += lp_run_time
            total_assembly_seconds += lp_asm
            seed_gap = max(target_gap, _LP_KERNEL_GAP)
            seed_budget = min(
                _SEED_AFTER_LP_CAP,
                max(_SEED_AFTER_LP_MIN, _SEED_AFTER_LP_FRACTION * (time_limit_seconds - seed_run_time)),
            )
        else:
            seed_ids = _seed_candidate_ids(state, ids, players, xp, xmins, weeks, cfg)
            seed_gap = max(target_gap, _HEURISTIC_SEED_GAP)
            seed_budget = min(_SEED_TIME_CAP, _SEED_TIME_FRACTION * time_limit_seconds)
        seed_model, seed_vars, seed_asm = _build_experimental_milp(
            state,
            weeks,
            players,
            xp,
            xmins,
            seed_ids,
            cfg,
            chip_by_gw,
            target_gap=seed_gap,
            time_limit=seed_budget,
            disable_submip=False,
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
    model, hvars, full_asm = _build_experimental_milp(
        state,
        weeks,
        players,
        xp,
        xmins,
        ids,
        cfg,
        chip_by_gw,
        target_gap=target_gap,
        time_limit=remaining_budget,
        disable_submip=has_start,
    )
    assembly_time_seconds = round(total_assembly_seconds + full_asm, 6)
    if has_start and seed_model is not None and seed_vars is not None:
        if not _inject_mip_start(seed_model, seed_vars, model, hvars):
            _set_highs_heuristics(model, enabled=True)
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
        status != highspy.HighsModelStatus.kOptimal or float(info.mip_gap) > target_gap + 1e-8
    ):
        raise UncertifiedSolveError(
            f"Optimality failed at GW{state.deadline}: {model.modelStatusToString(status)} gap={float(info.mip_gap)}"
        )

    decision, plans = _extract_decision(model, hvars, state, weeks, ids, players, chip_by_gw, rules)
    objective_value, bound = model.getObjectiveValue(), float(info.mip_dual_bound)
    status_str = (
        "OPTIMAL"
        if status == highspy.HighsModelStatus.kOptimal
        else (
            "TIME_LIMIT"
            if status == highspy.HighsModelStatus.kTimeLimit
            else model.modelStatusToString(status).upper().replace(" ", "_")
        )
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
        f"highs-{model.version()}-strat-exp",
        "certified" if status == highspy.HighsModelStatus.kOptimal else "time_capped",
        {
            "config_id": cfg.config_id,
            "assembly_time_seconds": assembly_time_seconds,
            "plans": plans,
        },
        solver_binary_sha256=replay_solver_binary_sha256(),
    )
    return decision, cert, players, xmins


def build_stage1_configs(*, curated: bool = False) -> list[StrategicConstraintConfig]:
    """Build Stage 1 lever sweep grid (36 full configs or 26 curated high-leverage configs)."""
    configs: list[StrategicConstraintConfig] = [
        # Baselines
        StrategicConstraintConfig(config_id="B0_current", block="baseline"),
        StrategicConstraintConfig(
            config_id="B1_unconstrained_risk",
            block="baseline",
            bench_cover_mode="off",
            bench_cover_penalty=0.0,
            starter_xmins_penalty=0.0,
            hit_friction=0.0,
            def_stack_penalty=0.0,
            gk_transfer_friction=0.0,
        ),
        # Block C — #345 Bench Cover
        StrategicConstraintConfig(config_id="C1_outfield_only_1p5", block="bench_cover", bench_cover_mode="outfield_only", bench_cover_penalty=1.5),
        StrategicConstraintConfig(config_id="C2_unified_0p5", block="bench_cover", bench_cover_mode="outfield_unified", bench_cover_penalty=0.5),
        StrategicConstraintConfig(config_id="C3_unified_1p0", block="bench_cover", bench_cover_mode="outfield_unified", bench_cover_penalty=1.0),
        StrategicConstraintConfig(config_id="C4_unified_1p5", block="bench_cover", bench_cover_mode="outfield_unified", bench_cover_penalty=1.5),
        StrategicConstraintConfig(config_id="C5_unified_2p5", block="bench_cover", bench_cover_mode="outfield_unified", bench_cover_penalty=2.5),
        StrategicConstraintConfig(config_id="C6_additive_1p0_1p0", block="bench_cover", bench_cover_mode="outfield_additive", bench_cover_penalty=1.0, pos_cover_penalty=1.0),
        StrategicConstraintConfig(config_id="C7_additive_1p5_1p5", block="bench_cover", bench_cover_mode="outfield_additive", bench_cover_penalty=1.5, pos_cover_penalty=1.5),
        StrategicConstraintConfig(config_id="C8_cover_off", block="bench_cover", bench_cover_mode="off", bench_cover_penalty=0.0),
        # Block S — Starter xMins Floor, GKP & Captain
        StrategicConstraintConfig(config_id="S1_pen_4", block="starter_xmins", starter_xmins_penalty=4.0),
        StrategicConstraintConfig(config_id="S2_pen_6", block="starter_xmins", starter_xmins_penalty=6.0),
        StrategicConstraintConfig(config_id="S3_floor_60", block="starter_xmins", starter_xmins_floor=60.0),
        StrategicConstraintConfig(config_id="S4_floor_70", block="starter_xmins", starter_xmins_floor=70.0),
        StrategicConstraintConfig(config_id="S5_gk_starter_risk", block="starter_xmins", include_gk_starter_risk=True),
        StrategicConstraintConfig(config_id="S6_captain_2x", block="starter_xmins", captain_risk_mult=1.0),
        StrategicConstraintConfig(config_id="S7_starter_off", block="starter_xmins", starter_xmins_penalty=0.0),
        # Block K — Chip-Aware BB & FH
        StrategicConstraintConfig(config_id="K1_bb_waive_starter_cover", block="chip_aware", bb_waive_starter_risk=True, bb_waive_bench_cover=True),
        StrategicConstraintConfig(
            config_id="K2_bb_waive_all_risk",
            block="chip_aware",
            bb_waive_starter_risk=True,
            bb_waive_bench_cover=True,
            bb_waive_def_stack=True,
            bb_waive_gk_friction=True,
        ),
        StrategicConstraintConfig(config_id="K3_fh_cover_off", block="chip_aware", fh_bench_cover_mode="off"),
        StrategicConstraintConfig(config_id="K4_fh_cover_light_def_off", block="chip_aware", fh_bench_cover_mode="light_outfield", fh_waive_def_stack=True),
        StrategicConstraintConfig(config_id="K5_fh_cover_off_def_off", block="chip_aware", fh_bench_cover_mode="off", fh_waive_def_stack=True),
        StrategicConstraintConfig(
            config_id="K6_bb_fh_recommended",
            block="chip_aware",
            bb_waive_starter_risk=True,
            bb_waive_bench_cover=True,
            bb_waive_def_stack=True,
            fh_bench_cover_mode="light_outfield",
            fh_waive_def_stack=True,
        ),
        # Block H — Hit Friction & Limit
        StrategicConstraintConfig(config_id="H1_hit_0p0", block="hit_friction", hit_friction=0.0),
        StrategicConstraintConfig(config_id="H2_hit_0p8", block="hit_friction", hit_friction=0.8),
        StrategicConstraintConfig(config_id="H3_hit_2p5", block="hit_friction", hit_friction=2.5),
        StrategicConstraintConfig(config_id="H4_hit_1p8_unscaled", block="hit_friction", hit_friction=1.8, scale_hit_friction=False),
        StrategicConstraintConfig(config_id="H5_hit_lim2", block="hit_friction", hit_friction=1.8, weekly_hit_limit=2),
        # Block D — Defensive Stack Cap
        StrategicConstraintConfig(config_id="D1_def_off", block="def_stack", def_stack_penalty=0.0),
        StrategicConstraintConfig(config_id="D2_def_0p6", block="def_stack", def_stack_penalty=0.6),
        StrategicConstraintConfig(config_id="D3_def_2p4", block="def_stack", def_stack_penalty=2.4),
        # Block G — GK Transfer Friction
        StrategicConstraintConfig(config_id="G1_gk_off", block="gk_friction", gk_transfer_friction=0.0),
        StrategicConstraintConfig(config_id="G2_gk_0p75", block="gk_friction", gk_transfer_friction=0.75),
        StrategicConstraintConfig(config_id="G3_gk_1p5_injwaive", block="gk_friction", gk_transfer_friction=1.5, gk_waive_if_injured=True),
        # Block W — Bench Weights Interaction
        StrategicConstraintConfig(config_id="W1_bw_light", block="bench_weights", bench_weights=(0.01, 0.10, 0.03, 0.001)),
        StrategicConstraintConfig(config_id="W2_bw_very_light", block="bench_weights", bench_weights=(0.01, 0.05, 0.02, 0.001)),
    ]
    if curated:
        return [c for c in configs if c.config_id in CURATED_STAGE1_IDS]
    return configs


def build_stage2_finalists() -> list[StrategicConstraintConfig]:
    """Build operator-selected Stage 2 combined finalist bundles."""
    return [
        StrategicConstraintConfig(
            config_id="F2_unified_starter4_hits",
            block="stage2_finalist",
            bench_cover_mode="outfield_unified",
            bench_cover_penalty=1.5,
            starter_xmins_penalty=4.0,
            weekly_hit_limit=2,
            bb_waive_bench_cover=True,
            fh_bench_cover_mode="light_outfield",
            fh_waive_def_stack=True,
        ),
        StrategicConstraintConfig(
            config_id="F3_F2_plus_gk_risk",
            block="stage2_finalist",
            bench_cover_mode="outfield_unified",
            bench_cover_penalty=1.5,
            starter_xmins_penalty=4.0,
            include_gk_starter_risk=True,
            weekly_hit_limit=2,
            gk_waive_if_injured=True,
            bb_waive_bench_cover=True,
            fh_bench_cover_mode="light_outfield",
            fh_waive_def_stack=True,
        ),
        StrategicConstraintConfig(
            config_id="F2_hit0p8",
            block="stage2_finalist",
            bench_cover_mode="outfield_unified",
            bench_cover_penalty=1.5,
            starter_xmins_penalty=4.0,
            hit_friction=0.8,
            weekly_hit_limit=2,
            bb_waive_bench_cover=True,
            fh_bench_cover_mode="light_outfield",
            fh_waive_def_stack=True,
        ),
    ]


def _compute_gw_diagnostics(
    cfg: StrategicConstraintConfig,
    season: str,
    cal_name: str,
    gw: int,
    chip: Chip | None,
    state: ReplayState,
    decision: Decision,
    cert: SolverCertificate,
    tr: Any,
    players_map: dict[int, Player],
    xmins: dict[tuple[int, int], float],
    outcomes_dict: dict[int, Outcome],
) -> dict[str, Any]:
    active_15_ids = decision.lineup.starters + decision.lineup.bench
    active_squad_tuple = tuple(players_map[p] for p in active_15_ids)
    allow_overage = gw > 1 and not decision.transfers and chip != "free_hit"
    scoring_slots, _, _ = resolve_lineup_scoring_slots(
        active_squad_tuple,
        decision.lineup,
        outcomes_dict,
        chip,
        allow_club_overage=allow_overage,
    )

    nailed_all = sum(1 for p in active_15_ids if xmins[p, gw] >= 65.0)
    nailed_out = sum(1 for p in active_15_ids if players_map[p].position != "GK" and xmins[p, gw] >= 65.0)
    nailed_gk = sum(1 for p in active_15_ids if players_map[p].position == "GK" and xmins[p, gw] >= 65.0)
    nailed_d = sum(1 for p in active_15_ids if players_map[p].position == "D" and xmins[p, gw] >= 65.0)
    nailed_m = sum(1 for p in active_15_ids if players_map[p].position == "M" and xmins[p, gw] >= 65.0)
    nailed_f = sum(1 for p in active_15_ids if players_map[p].position == "F" and xmins[p, gw] >= 65.0)

    started_d = sum(1 for p in decision.lineup.starters if players_map[p].position == "D")
    started_m = sum(1 for p in decision.lineup.starters if players_map[p].position == "M")
    started_f = sum(1 for p in decision.lineup.starters if players_map[p].position == "F")

    non_bb = chip != "bench_boost"
    gkp_loophole = int(non_bb and nailed_all >= 12 and nailed_out < 11 and nailed_gk == 2)
    pos_cover_gap = int(non_bb and (nailed_d < 4 or nailed_m < 3 or nailed_f < 2))
    at_min_unbacked = int(
        non_bb
        and (
            (started_d == 3 and nailed_d < 4)
            or (started_m == 2 and nailed_m < 3)
            or (started_f == 1 and nailed_f < 2)
        )
    )

    starter_set = set(decision.lineup.starters)
    no_show_out = sum(
        1 for p in decision.lineup.starters if players_map[p].position != "GK" and outcomes_dict[p].minutes == 0
    )
    cameo_out = sum(
        1 for p in decision.lineup.starters if players_map[p].position != "GK" and 1 <= outcomes_dict[p].minutes < 60
    )
    autosub_needed = (
        sum(1 for p in decision.lineup.starters if players_map[p].position != "GK" and not outcomes_dict[p].appeared)
        if non_bb
        else 0
    )
    autosub_unfilled_0pt = (
        sum(1 for p in scoring_slots if players_map[p].position != "GK" and outcomes_dict[p].minutes == 0)
        if non_bb
        else 0
    )
    subbed_in_out = [p for p in scoring_slots if p not in starter_set and players_map[p].position != "GK"]
    autosub_cameo_lt60 = sum(1 for p in subbed_in_out if 1 <= outcomes_dict[p].minutes < 60) if non_bb else 0
    autosub_full_ge60 = sum(1 for p in subbed_in_out if outcomes_dict[p].minutes >= 60) if non_bb else 0

    doubtful_gk_start = int(
        any(players_map[p].position == "GK" and xmins[p, gw] < 65.0 for p in decision.lineup.starters)
    )
    zero_min_gk_scoring = sum(
        1 for p in scoring_slots if players_map[p].position == "GK" and outcomes_dict[p].minutes == 0
    )

    cap_id = decision.lineup.captain
    sub65_cap = int(xmins[cap_id, gw] < 65.0)
    zero_min_cap = int(outcomes_dict[cap_id].minutes == 0)
    cameo_cap = int(1 <= outcomes_dict[cap_id].minutes < 60)

    scoring_lineup_ids = active_15_ids if chip == "bench_boost" else decision.lineup.starters
    club_def_gk = Counter(
        players_map[p].club for p in scoring_lineup_ids if players_map[p].position in ("GK", "D")
    )
    def_stack_breach = int(any(cnt > 2 for cnt in club_def_gk.values()))
    def_stack_excess = sum(max(0, cnt - 2) for cnt in club_def_gk.values())

    gk_transfer_in = 0
    gk_transfer_when_injured = 0
    if chip not in ("wildcard", "free_hit"):
        owned_gk_max_xm = max((xmins[p.player_id, gw] for p in state.squad if p.position == "GK"), default=0.0)
        for _, bought_pl in decision.transfers:
            if bought_pl.position == "GK":
                gk_transfer_in += 1
                if owned_gk_max_xm < cfg.starter_xmins_floor:
                    gk_transfer_when_injured += 1

    is_bb = chip == "bench_boost"
    is_fh = chip == "free_hit"
    paid_hits = int(tr.hit // 4)
    return {
        "season": season,
        "calendar": cal_name,
        "config_id": cfg.config_id,
        "block": cfg.block,
        "gw": gw,
        "chip": chip or "none",
        "net_points": int(tr.net),
        "gross_points": int(tr.gross),
        "captain_increment": int(tr.captain_increment),
        "hit_points": int(tr.hit),
        "paid_hits": paid_hits,
        "transfers_made": len(decision.transfers),
        "active_nailed_all": nailed_all,
        "active_nailed_outfield": nailed_out,
        "active_nailed_gk": nailed_gk,
        "active_nailed_d": nailed_d,
        "active_nailed_m": nailed_m,
        "active_nailed_f": nailed_f,
        "gkp_loophole": gkp_loophole,
        "pos_cover_gap": pos_cover_gap,
        "at_min_unbacked": at_min_unbacked,
        "no_show_outfield_starters": no_show_out,
        "cameo_outfield_starters": cameo_out,
        "autosub_needed": autosub_needed,
        "autosub_unfilled_0pt": autosub_unfilled_0pt,
        "autosub_cameo_lt60": autosub_cameo_lt60,
        "autosub_full_ge60": autosub_full_ge60,
        "doubtful_gk_start": doubtful_gk_start,
        "zero_min_gk_scoring": zero_min_gk_scoring,
        "sub65_captain_start": sub65_cap,
        "zero_min_captain": zero_min_cap,
        "cameo_captain": cameo_cap,
        "def_stack_breach": def_stack_breach,
        "def_stack_excess": def_stack_excess,
        "gk_transfer_in": gk_transfer_in,
        "gk_transfer_when_injured": gk_transfer_when_injured,
        "bb_playing_ge60": sum(1 for p in active_15_ids if outcomes_dict[p].minutes >= 60) if is_bb else 0,
        "bb_playing_gt0": sum(1 for p in active_15_ids if outcomes_dict[p].minutes > 0) if is_bb else 0,
        "bb_sub65_count": sum(1 for p in active_15_ids if xmins[p, gw] < 65.0) if is_bb else 0,
        "bb_hits": paid_hits if is_bb else 0,
        "fh_outfield_cover": nailed_out if is_fh else 0,
        "fh_pos_gap": pos_cover_gap if is_fh else 0,
        "fh_def_stack_breach": def_stack_breach if is_fh else 0,
        "wall_seconds": float(cert.runtime_seconds),
        "mip_gap": float(cert.relative_gap),
        "status": str(cert.termination_status),
    }


def _replay_state_from_dict(raw: dict[str, Any]) -> ReplayState:
    squad = tuple(
        Player(
            int(p["player_id"]),
            cast(Position, p["position"]),
            int(p["club"]),
            int(p["purchase"]),
            int(p["market"]),
            bool(p["purchase_eligible"]),
        )
        for p in raw["squad"]
    )
    chip_hist = tuple((int(g), cast(Chip, str(c)), int(w)) for g, c, w in raw["chip_history"])
    return ReplayState(
        rules_version=str(raw["rules_version"]),
        squad=squad,
        bank=int(raw["bank"]),
        rules_id=str(raw["rules_id"]),
        deadline=int(raw["deadline"]),
        free_transfers=int(raw["free_transfers"]),
        chip_history=chip_hist,
        previous_transfers=int(raw["previous_transfers"]),
        previous_hits=int(raw["previous_hits"]),
        parent_hash=raw["parent_hash"],
    )


def _parity_solve_worker(
    args: tuple[StrategicConstraintConfig, ReplayState, int, pd.DataFrame, tuple[tuple[int, Chip], ...], bool],
) -> tuple[str, int, bool, float, float]:
    cfg, st, eff_h, forecast_df, calendar, disable_pruning = args
    _, cert, _, _ = solve_experimental_strategic(
        st,
        eff_h,
        forecast_df,
        cfg,
        calendar,
        target_gap=0.0,
        time_limit_seconds=180.0,
        require_optimal=True,
        disable_pruning=disable_pruning,
    )
    return cfg.config_id, st.deadline, disable_pruning, float(cert.objective), float(cert.runtime_seconds)


def _parity_ckpt_path(cache_root: Path, config_id: str, gw: int, disable_pruning: bool) -> Path:
    tag = "unpruned" if disable_pruning else "pruned"
    return cache_root / "parity_results" / f"{config_id}__gw{gw:02d}__{tag}.json"


def run_pruning_parity_check(
    cache_root: Path = DEFAULT_CACHE_ROOT,
    *,
    workers: int = 2,
    max_minutes: float | None = None,
) -> pd.DataFrame | None:
    """Verify 0%-loss exactness of k-domination pruning across standard, BB, and FH deadlines."""
    t_start = time.perf_counter()
    season = "2025-26"
    if not prepare_season_cache(season, cache_root=cache_root, workers=workers):
        raise RuntimeError(f"Season cache incomplete for {season}")
    anchor, wide_by_gw, outcomes_by_gw = load_cached_season_bundle(season, cache_root=cache_root)
    calendar = calendars_for_season(season)["early_wildcard"]
    rules = get_rules(season)

    b0 = StrategicConstraintConfig(config_id="B0_current")
    combined_stress = StrategicConstraintConfig(
        config_id="stress_unified_gk_cap_bb_fh",
        bench_cover_mode="outfield_unified",
        include_gk_starter_risk=True,
        captain_risk_mult=1.0,
        bb_waive_starter_risk=True,
        bb_waive_bench_cover=True,
        bb_waive_def_stack=True,
        bb_waive_gk_friction=True,
        fh_bench_cover_mode="light_outfield",
        fh_waive_def_stack=True,
    )
    additive_cfg = StrategicConstraintConfig(
        config_id="C7_additive_1p5_1p5",
        bench_cover_mode="outfield_additive",
    )

    target_gws = {1, 8, 10, 12}
    parity_states_path = cache_root / "parity_states.json"
    states_by_gw: dict[int, ReplayState] = {}
    if parity_states_path.is_file():
        raw_states = json.loads(parity_states_path.read_text(encoding="utf-8"))
        if {int(k) for k in raw_states} == target_gws:
            states_by_gw = {int(k): _replay_state_from_dict(v) for k, v in raw_states.items()}
    if not states_by_gw:
        state = anchor.to_replay_state(season, rules_id=rules.rules_id)
        for gw in range(1, 13):
            forecast_df = wide_by_gw[gw]
            state = refresh_replay_market(state, forecast_df)
            if gw in target_gws:
                states_by_gw[gw] = state
            if gw < 12:
                eff_h = clipped_replay_horizon(gw, last_gw=38, horizon=DEFAULT_HORIZON)
                dec, _, _, _ = solve_experimental_strategic(
                    state,
                    eff_h,
                    forecast_df,
                    b0,
                    calendar,
                    target_gap=0.005,
                    time_limit_seconds=90.0,
                    require_optimal=False,
                )
                state = transition(state, dec, outcomes_by_gw[gw]).state
                print(f"[Parity warmup] GW{gw:02d}/11 ready", flush=True)
        _write_json_atomic(parity_states_path, {str(gw): asdict(st) for gw, st in states_by_gw.items()})

    tasks = [
        (
            cfg,
            states_by_gw[gw],
            clipped_replay_horizon(gw, last_gw=38, horizon=DEFAULT_HORIZON),
            wide_by_gw[gw],
            calendar,
            disable_pruning,
        )
        for cfg in (combined_stress, additive_cfg)
        for gw in sorted(target_gws)
        for disable_pruning in (False, True)
    ]
    results: dict[tuple[str, int, bool], tuple[float, float]] = {}
    pending: list[tuple[StrategicConstraintConfig, ReplayState, int, pd.DataFrame, tuple[tuple[int, Chip], ...], bool]] = []
    for t in tasks:
        cfg_t, st_t, _, _, _, dis_t = t
        ckpt = _parity_ckpt_path(cache_root, cfg_t.config_id, st_t.deadline, dis_t)
        if ckpt.is_file():
            payload = json.loads(ckpt.read_text(encoding="utf-8"))
            results[cfg_t.config_id, st_t.deadline, dis_t] = (
                float(payload["objective"]),
                float(payload["runtime_seconds"]),
            )
        else:
            pending.append(t)

    eff_workers = _resolve_workers(workers)
    chunk_size = eff_workers
    print(f"[Parity] Pending solves: {len(pending)} / {len(tasks)} (workers={eff_workers})", flush=True)
    for idx in range(0, len(pending), chunk_size):
        _require_ram_headroom()
        elapsed_min = (time.perf_counter() - t_start) / 60.0
        if max_minutes is not None and idx > 0 and elapsed_min >= max_minutes:
            print(
                f"[Parity PAUSED] {idx}/{len(pending)} solved this pass (elapsed={elapsed_min:.2f}m >= {max_minutes}m)",
                flush=True,
            )
            return None
        chunk = pending[idx : idx + chunk_size]
        if eff_workers > 1 and len(chunk) > 1:
            with ProcessPoolExecutor(max_workers=eff_workers) as pool:
                for fut in as_completed([pool.submit(_parity_solve_worker, t) for t in chunk]):
                    cid, gw, dis, obj, rt = fut.result()
                    results[cid, gw, dis] = (obj, rt)
                    _write_json_atomic(
                        _parity_ckpt_path(cache_root, cid, gw, dis),
                        {"objective": obj, "runtime_seconds": rt},
                    )
                    print(
                        f"[Parity solve] {cid} GW{gw:02d} unpruned={dis}: obj={obj:.6f} ({rt:.1f}s)",
                        flush=True,
                    )
        else:
            for t in chunk:
                cid, gw, dis, obj, rt = _parity_solve_worker(t)
                results[cid, gw, dis] = (obj, rt)
                _write_json_atomic(
                    _parity_ckpt_path(cache_root, cid, gw, dis),
                    {"objective": obj, "runtime_seconds": rt},
                )
                print(
                    f"[Parity solve] {cid} GW{gw:02d} unpruned={dis}: obj={obj:.6f} ({rt:.1f}s)",
                    flush=True,
                )

    rows: list[dict[str, Any]] = []
    for cfg in (combined_stress, additive_cfg):
        for gw in sorted(target_gws):
            obj_p, rt_p = results[cfg.config_id, gw, False]
            obj_u, rt_u = results[cfg.config_id, gw, True]
            diff = abs(obj_p - obj_u)
            passed = diff <= 1e-5
            rows.append(
                {
                    "config_id": cfg.config_id,
                    "season": season,
                    "gw": gw,
                    "chip": dict(calendar).get(gw) or "none",
                    "obj_pruned": round(obj_p, 6),
                    "obj_unpruned": round(obj_u, 6),
                    "abs_obj_diff": round(diff, 8),
                    "pruned_s": round(rt_p, 3),
                    "unpruned_s": round(rt_u, 3),
                    "parity_pass": passed,
                }
            )
            print(
                f"[Parity] {cfg.config_id} GW{gw:02d}: diff={diff:.2e} pass={passed} ({rt_p:.2f}s vs {rt_u:.2f}s)",
                flush=True,
            )
            if not passed:
                raise AssertionError(f"Pruning parity failed for {cfg.config_id} GW{gw}: diff={diff}")

    df = pd.DataFrame(rows)
    df.to_csv(OUTPUT_DIR / "pruning_parity.csv", index=False)
    print("PARITY_COMPLETE=true", flush=True)
    return df


def _traj_progress_path(cache_root: Path, config_id: str, season: str, cal_name: str) -> Path:
    return cache_root / "traj_progress" / f"{config_id}__{season}__{cal_name}.json"


def run_trajectory(
    cfg: StrategicConstraintConfig,
    season: str,
    cal_name: str,
    calendar: tuple[tuple[int, Chip], ...],
    *,
    cache_root: Path = DEFAULT_CACHE_ROOT,
    target_gap: float = 0.005,
    time_limit_seconds: float = 90.0,
    require_optimal: bool = False,
    max_minutes: float | None = None,
    progress_path: Path | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], dict[str, dict[str, Any]], bool]:
    """Run one 38-GW rolling trajectory with per-GW incremental checkpointing."""
    validate_season(season)
    anchor, wide_by_gw, outcomes_by_gw = load_cached_season_bundle(season, cache_root=cache_root)
    rules = get_rules(season)
    state = anchor.to_replay_state(season, rules_id=rules.rules_id)
    chip_by_gw = dict(calendar)

    wall_t0 = time.perf_counter()
    start_gw = 1
    prior_elapsed = 0.0
    gw_rows: list[dict[str, Any]] = []
    pre_states: dict[str, dict[str, Any]] = {}
    if progress_path is not None and progress_path.is_file():
        payload = json.loads(progress_path.read_text(encoding="utf-8"))
        if payload.get("config_spec") == _cfg_spec(cfg) and int(payload.get("last_completed_gw", 0)) >= 1:
            start_gw = int(payload["last_completed_gw"]) + 1
            state = _replay_state_from_dict(payload["next_state"])
            gw_rows = list(payload["gw_rows"])
            pre_states = dict(payload["pre_states"])
            prior_elapsed = float(payload.get("elapsed_seconds", 0.0))
            print(f"[Traj RESUME] {cfg.config_id} {season} from GW{start_gw:02d}/38", flush=True)

    for gw in range(start_gw, 39):
        if max_minutes is not None and gw > start_gw and (time.perf_counter() - wall_t0) / 60.0 >= max_minutes:
            print(f"[Traj PAUSED] {cfg.config_id} {season} after GW{gw - 1:02d}/38", flush=True)
            return None, gw_rows, pre_states, False
        forecast_df = wide_by_gw[gw]
        state = refresh_replay_market(state, forecast_df)
        pre_states[str(gw)] = asdict(state)
        eff_h = clipped_replay_horizon(gw, last_gw=38, horizon=DEFAULT_HORIZON)
        decision, cert, players_map, xmins = solve_experimental_strategic(
            state,
            eff_h,
            forecast_df,
            cfg,
            calendar,
            target_gap=target_gap,
            time_limit_seconds=time_limit_seconds,
            require_optimal=require_optimal,
        )
        validate_decision_legality(state, decision)
        tr = transition(state, decision, outcomes_by_gw[gw])
        chip = chip_by_gw.get(gw)
        outcomes_dict: dict[int, Outcome] = dict(outcomes_by_gw[gw].outcomes)
        gw_rows.append(
            _compute_gw_diagnostics(
                cfg,
                season,
                cal_name,
                gw,
                chip,
                state,
                decision,
                cert,
                tr,
                players_map,
                xmins,
                outcomes_dict,
            )
        )
        state = tr.state
        if progress_path is not None:
            _write_json_atomic(
                progress_path,
                {
                    "config_spec": _cfg_spec(cfg),
                    "last_completed_gw": gw,
                    "next_state": asdict(state),
                    "gw_rows": gw_rows,
                    "pre_states": pre_states,
                    "elapsed_seconds": round(prior_elapsed + (time.perf_counter() - wall_t0), 3),
                },
            )
        print(
            f"[Traj] {cfg.config_id} {season} GW{gw:02d}/38: net={tr.net} ({cert.runtime_seconds:.1f}s)",
            flush=True,
        )

    wall_total = round(prior_elapsed + (time.perf_counter() - wall_t0), 3)
    gw_nets = [float(r["net_points"]) for r in gw_rows]
    traj_summary = {
        "season": season,
        "calendar": cal_name,
        "config_id": cfg.config_id,
        "block": cfg.block,
        "total_net_points": sum(r["net_points"] for r in gw_rows),
        "total_gross_points": sum(r["gross_points"] + r["captain_increment"] for r in gw_rows),
        "total_hit_points": sum(r["hit_points"] for r in gw_rows),
        "paid_hits": sum(r["paid_hits"] for r in gw_rows),
        "p10_gw_score": round(float(np.percentile(gw_nets, 10)), 2),
        "min_gw_score": int(min(gw_nets)),
        "gw_std": round(float(np.std(gw_nets, ddof=1)), 2),
        "no_show_outfield": sum(r["no_show_outfield_starters"] for r in gw_rows),
        "cameo_outfield": sum(r["cameo_outfield_starters"] for r in gw_rows),
        "autosub_needed": sum(r["autosub_needed"] for r in gw_rows),
        "autosub_unfilled_0pt": sum(r["autosub_unfilled_0pt"] for r in gw_rows),
        "autosub_cameo_lt60": sum(r["autosub_cameo_lt60"] for r in gw_rows),
        "autosub_full_ge60": sum(r["autosub_full_ge60"] for r in gw_rows),
        "gkp_loophole_gws": sum(r["gkp_loophole"] for r in gw_rows),
        "pos_cover_gap_gws": sum(r["pos_cover_gap"] for r in gw_rows),
        "at_min_unbacked_gws": sum(r["at_min_unbacked"] for r in gw_rows),
        "doubtful_gk_gws": sum(r["doubtful_gk_start"] for r in gw_rows),
        "zero_min_gk_gws": sum(r["zero_min_gk_scoring"] for r in gw_rows),
        "sub65_cap_gws": sum(r["sub65_captain_start"] for r in gw_rows),
        "zero_min_cap_gws": sum(r["zero_min_captain"] for r in gw_rows),
        "cameo_cap_gws": sum(r["cameo_captain"] for r in gw_rows),
        "def_stack_breach_gws": sum(r["def_stack_breach"] for r in gw_rows),
        "gk_transfers": sum(r["gk_transfer_in"] for r in gw_rows),
        "gk_injured_transfers": sum(r["gk_transfer_when_injured"] for r in gw_rows),
        "optimal_gws": sum(1 for r in gw_rows if r["status"] == "OPTIMAL"),
        "wall_seconds": wall_total,
    }
    return traj_summary, gw_rows, pre_states, True


def _checkpoint_path(cache_root: Path, config_id: str, season: str, cal_name: str) -> Path:
    return cache_root / "results" / f"{config_id}__{season}__{cal_name}.json"


def _run_or_load_trajectory(
    cfg: StrategicConstraintConfig,
    season: str,
    cal_name: str,
    calendar: tuple[tuple[int, Chip], ...],
    *,
    cache_root: Path,
    target_gap: float = 0.005,
    time_limit_seconds: float = 90.0,
    require_optimal: bool = False,
    max_minutes: float | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], dict[str, dict[str, Any]], bool]:
    ckpt = _checkpoint_path(cache_root, cfg.config_id, season, cal_name)
    if ckpt.is_file():
        payload = json.loads(ckpt.read_text(encoding="utf-8"))
        if payload.get("config_spec") == _cfg_spec(cfg) and "pre_states" in payload:
            return payload["summary"], payload["gw_rows"], payload["pre_states"], True
    progress = _traj_progress_path(cache_root, cfg.config_id, season, cal_name)
    summary, gw_rows, pre_states, complete = run_trajectory(
        cfg,
        season,
        cal_name,
        calendar,
        cache_root=cache_root,
        target_gap=target_gap,
        time_limit_seconds=time_limit_seconds,
        require_optimal=require_optimal,
        max_minutes=max_minutes,
        progress_path=progress,
    )
    if not complete or summary is None:
        return None, gw_rows, pre_states, False
    _write_json_atomic(
        ckpt,
        {
            "config_spec": _cfg_spec(cfg),
            "summary": summary,
            "gw_rows": gw_rows,
            "pre_states": pre_states,
        },
    )
    return summary, gw_rows, pre_states, True


def _trajectory_worker(
    args: tuple[StrategicConstraintConfig, str, str, tuple[tuple[int, Chip], ...], Path, float, float, bool, float | None],
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], dict[str, dict[str, Any]], bool]:
    cfg, season, cal_name, cal, cache_root, target_gap, time_limit, require_optimal, max_minutes = args
    return _run_or_load_trajectory(
        cfg,
        season,
        cal_name,
        cal,
        cache_root=cache_root,
        target_gap=target_gap,
        time_limit_seconds=time_limit,
        require_optimal=require_optimal,
        max_minutes=max_minutes,
    )


def _run_trajectory_batch(
    tasks: list[tuple[StrategicConstraintConfig, str, str, tuple[tuple[int, Chip], ...], Path, float, float, bool]],
    *,
    workers: int,
    max_minutes: float | None = None,
) -> list[tuple[dict[str, Any] | None, list[dict[str, Any]], dict[str, dict[str, Any]], bool]]:
    eff_workers = _resolve_workers(workers)
    batch_t0 = time.perf_counter()
    out: list[tuple[dict[str, Any] | None, list[dict[str, Any]], dict[str, dict[str, Any]], bool]] = []
    for idx in range(0, len(tasks), eff_workers):
        elapsed_min = (time.perf_counter() - batch_t0) / 60.0
        if max_minutes is not None and idx > 0 and elapsed_min >= max_minutes:
            break
        rem_min = None if max_minutes is None else max(0.0, max_minutes - elapsed_min)
        chunk = [(*t, rem_min) for t in tasks[idx : idx + eff_workers]]
        if eff_workers > 1 and len(chunk) > 1:
            _require_ram_headroom()
            with ProcessPoolExecutor(max_workers=eff_workers) as pool:
                futs = [pool.submit(_trajectory_worker, t) for t in chunk]
                for fut in as_completed(futs):
                    out.append(fut.result())
        else:
            for t in chunk:
                out.append(_trajectory_worker(t))
        if any(not res[3] for res in out):
            break
    return out


def run_stage0(
    cache_root: Path = DEFAULT_CACHE_ROOT,
    *,
    workers: int = 2,
    max_minutes: float | None = None,
) -> tuple[pd.DataFrame | None, pd.DataFrame | None, float]:
    """Run Stage 0 baseline diagnostic across 2025-26 & 2024-25 on early_wildcard."""
    for season in ("2025-26", "2024-25"):
        if not prepare_season_cache(season, cache_root=cache_root, workers=workers):
            raise RuntimeError(f"Season cache incomplete for {season}")
    b0 = StrategicConstraintConfig(config_id="B0_current", block="baseline")
    tasks = [
        (
            b0,
            season,
            "early_wildcard",
            calendars_for_season(season)["early_wildcard"],
            cache_root,
            0.005,
            90.0,
            False,
        )
        for season in ("2025-26", "2024-25")
    ]
    results = _run_trajectory_batch(tasks, workers=workers, max_minutes=max_minutes)
    if len(results) < len(tasks) or any(not complete or summary is None for summary, _, _, complete in results):
        print("[Stage 0 PAUSED]", flush=True)
        return None, None, 0.0
    summaries: list[dict[str, Any]] = []
    weekly_all: list[dict[str, Any]] = []
    for summary, gw_rows, _, _ in results:
        assert summary is not None
        summaries.append(summary)
        weekly_all.extend(gw_rows)
        print(
            f"[Stage 0] {summary['season']} {summary['calendar']}: net={summary['total_net_points']} "
            f"gkp_loop={summary['gkp_loophole_gws']} pos_gap={summary['pos_cover_gap_gws']} "
            f"unfilled_0pt={summary['autosub_unfilled_0pt']} ({summary['wall_seconds']}s)",
            flush=True,
        )
    audit_df = pd.DataFrame(summaries).sort_values(["season", "calendar"], ascending=[False, True])
    weekly_df = pd.DataFrame(weekly_all).sort_values(["season", "calendar", "gw"], ascending=[False, True, True])
    audit_df.to_csv(OUTPUT_DIR / "stage0_baseline_audit.csv", index=False)
    weekly_df.to_csv(OUTPUT_DIR / "stage0_baseline_weekly.csv", index=False)
    mean_replay_s = float(audit_df["wall_seconds"].mean())
    print(f"[Stage 0] Mean 38-GW replay wall time: {mean_replay_s:.2f}s", flush=True)
    print("STAGE0_COMPLETE=true", flush=True)
    return audit_df, weekly_df, mean_replay_s


def run_rolling_345(
    cache_root: Path = DEFAULT_CACHE_ROOT,
    *,
    workers: int = 2,
    max_minutes: float | None = None,
) -> pd.DataFrame | None:
    """Run direct 76-GW rolling comparison of B0_current vs C4_unified_1p5 on both seasons."""
    for season in ("2025-26", "2024-25"):
        if not prepare_season_cache(season, cache_root=cache_root, workers=workers):
            raise RuntimeError(f"Season cache incomplete for {season}")
    by_id = {c.config_id: c for c in build_stage1_configs()}
    b0 = by_id["B0_current"]
    c4 = by_id["C4_unified_1p5"]
    tasks = [
        (
            cfg,
            season,
            "early_wildcard",
            calendars_for_season(season)["early_wildcard"],
            cache_root,
            0.005,
            90.0,
            False,
        )
        for cfg in (b0, c4)
        for season in ("2025-26", "2024-25")
    ]
    results = _run_trajectory_batch(tasks, workers=workers, max_minutes=max_minutes)
    if len(results) < len(tasks) or any(not complete or summary is None for summary, _, _, complete in results):
        print("[Rolling #345 PAUSED]", flush=True)
        return None
    summaries = [cast(dict[str, Any], summary) for summary, _, _, _ in results]
    b0_by_season = {s["season"]: int(s["total_net_points"]) for s in summaries if s["config_id"] == "B0_current"}
    rows = []
    for s in summaries:
        row = dict(s)
        row["delta_vs_b0"] = int(s["total_net_points"]) - b0_by_season[s["season"]]
        rows.append(row)
    df = pd.DataFrame(rows).sort_values(["season", "config_id"], ascending=[False, True])
    df.to_csv(OUTPUT_DIR / "stage1_rolling_345.csv", index=False)
    for row in rows:
        print(
            f"[Rolling #345] {row['season']} {row['config_id']}: net={row['total_net_points']} "
            f"(delta={row['delta_vs_b0']:+d}) gkp_loop={row['gkp_loophole_gws']} "
            f"pos_gap={row['pos_cover_gap_gws']} unfilled_0pt={row['autosub_unfilled_0pt']}",
            flush=True,
        )
    print("ROLLING_345_COMPLETE=true", flush=True)
    return df


def run_stage2_rolling(
    cache_root: Path = DEFAULT_CACHE_ROOT,
    *,
    workers: int = 2,
    max_minutes: float | None = None,
) -> pd.DataFrame | None:
    """Run 76-GW rolling comparison of B0_current, C4_unified_1p5, F2, and F3."""
    for season in ("2025-26", "2024-25"):
        if not prepare_season_cache(season, cache_root=cache_root, workers=workers):
            raise RuntimeError(f"Season cache incomplete for {season}")
    s1_by_id = {c.config_id: c for c in build_stage1_configs()}
    s2_by_id = {c.config_id: c for c in build_stage2_finalists()}
    b0 = s1_by_id["B0_current"]
    c4 = s1_by_id["C4_unified_1p5"]
    f2 = s2_by_id["F2_unified_starter4_hits"]
    f3 = s2_by_id["F3_F2_plus_gk_risk"]
    f2_h08 = s2_by_id["F2_hit0p8"]
    cals = {s: calendars_for_season(s)["early_wildcard"] for s in ("2025-26", "2024-25")}
    tasks = [
        (b0, "2025-26", "early_wildcard", cals["2025-26"], cache_root, 0.005, 90.0, False),
        (b0, "2024-25", "early_wildcard", cals["2024-25"], cache_root, 0.005, 90.0, False),
        (c4, "2025-26", "early_wildcard", cals["2025-26"], cache_root, 0.005, 90.0, False),
        (c4, "2024-25", "early_wildcard", cals["2024-25"], cache_root, 0.005, 90.0, False),
        (f2, "2024-25", "early_wildcard", cals["2024-25"], cache_root, 0.005, 90.0, False),
        (f3, "2024-25", "early_wildcard", cals["2024-25"], cache_root, 0.005, 90.0, False),
        (f2, "2025-26", "early_wildcard", cals["2025-26"], cache_root, 0.005, 90.0, False),
        (f3, "2025-26", "early_wildcard", cals["2025-26"], cache_root, 0.005, 90.0, False),
        (f2_h08, "2024-25", "early_wildcard", cals["2024-25"], cache_root, 0.005, 90.0, False),
        (f2_h08, "2025-26", "early_wildcard", cals["2025-26"], cache_root, 0.005, 90.0, False),
    ]
    results = _run_trajectory_batch(tasks, workers=workers, max_minutes=max_minutes)
    if len(results) < len(tasks) or any(not complete or summary is None for summary, _, _, complete in results):
        print("[Stage 2 Rolling PAUSED]", flush=True)
        return None
    order_map = {
        "B0_current": 0,
        "C4_unified_1p5": 1,
        "F2_unified_starter4_hits": 2,
        "F3_F2_plus_gk_risk": 3,
        "F2_hit0p8": 4,
    }
    summaries: list[dict[str, Any]] = []
    weekly_all: list[dict[str, Any]] = []
    for summary, gw_rows, _, _ in results:
        assert summary is not None
        summaries.append(summary)
        weekly_all.extend(gw_rows)
    b0_by_season = {s["season"]: int(s["total_net_points"]) for s in summaries if s["config_id"] == "B0_current"}
    rows = []
    for s in summaries:
        row = dict(s)
        row["delta_vs_b0"] = int(s["total_net_points"]) - b0_by_season[s["season"]]
        rows.append(row)
    rows.sort(key=lambda r: (-int(r["season"][:4]), order_map[r["config_id"]]))
    df = pd.DataFrame(rows)
    df.to_csv(OUTPUT_DIR / "stage2_rolling_finalists.csv", index=False)
    weekly_all.sort(key=lambda r: (-int(r["season"][:4]), order_map[r["config_id"]], int(r["gw"])))
    pd.DataFrame(weekly_all).to_csv(OUTPUT_DIR / "stage2_rolling_finalists_weekly.csv", index=False)
    for row in rows:
        print(
            f"[Stage 2 Rolling] {row['season']} {row['config_id']}: net={row['total_net_points']} "
            f"(delta={row['delta_vs_b0']:+d}) gkp_loop={row['gkp_loophole_gws']} "
            f"pos_gap={row['pos_cover_gap_gws']} unfilled_0pt={row['autosub_unfilled_0pt']} "
            f"0min_gk={row['zero_min_gk_gws']}",
            flush=True,
        )
    print("STAGE2_ROLLING_COMPLETE=true", flush=True)
    return df


def select_stratified_panel(weekly_df: pd.DataFrame) -> pd.DataFrame:
    """Select deterministic 16-GW two-season panel (all chips + stressed early/mid/late GWs)."""
    rows: list[dict[str, Any]] = []
    specs = (
        ("2025-26", [5, 8, 12, 28, 30], 3),
        ("2024-25", [5, 28, 31], 5),
    )
    for season, mandatory_gws, extra_count in specs:
        sub = weekly_df[(weekly_df["season"] == season) & (weekly_df["calendar"] == "early_wildcard")].copy()
        sub["stress_score"] = (
            4 * sub["gkp_loophole"]
            + 3 * sub["at_min_unbacked"]
            + 3 * sub["autosub_unfilled_0pt"]
            + 2 * sub["autosub_needed"]
            + 1 * sub["pos_cover_gap"]
            + 1 * sub["paid_hits"]
        )
        by_gw = sub.set_index("gw")
        chosen: list[tuple[int, str]] = [(gw, "mandatory_chip") for gw in mandatory_gws]
        pool = sub[(sub["gw"].between(2, 37)) & (~sub["gw"].isin(mandatory_gws))].copy()
        pool = pool.sort_values(by=["stress_score", "gw"], ascending=[False, True])

        selected_extra: list[tuple[int, str]] = []
        used_gws = set(mandatory_gws)
        for seg_name, lo, hi in (("early", 2, 13), ("mid", 14, 25), ("late", 26, 37)):
            seg_pool = pool[(pool["gw"].between(lo, hi)) & (~pool["gw"].isin(used_gws))]
            if not seg_pool.empty:
                gw_pick = int(seg_pool.iloc[0]["gw"])
                selected_extra.append((gw_pick, f"stress_{seg_name}"))
                used_gws.add(gw_pick)
        for row in pool.itertuples(index=False):
            if len(selected_extra) >= extra_count:
                break
            gw_val = int(row.gw)
            if gw_val not in used_gws:
                selected_extra.append((gw_val, "stress_top"))
                used_gws.add(gw_val)
        chosen.extend(selected_extra[:extra_count])
        chosen.sort(key=lambda item: item[0])
        for gw, reason in chosen:
            r = by_gw.loc[gw]
            rows.append(
                {
                    "season": season,
                    "gw": int(gw),
                    "chip": str(r["chip"]),
                    "selection_reason": reason,
                    "stress_score": int(r["stress_score"]),
                    "gkp_loophole": int(r["gkp_loophole"]),
                    "pos_cover_gap": int(r["pos_cover_gap"]),
                    "at_min_unbacked": int(r["at_min_unbacked"]),
                    "autosub_needed": int(r["autosub_needed"]),
                    "autosub_unfilled_0pt": int(r["autosub_unfilled_0pt"]),
                    "paid_hits": int(r["paid_hits"]),
                }
            )
    panel_df = pd.DataFrame(rows)
    panel_df.to_csv(OUTPUT_DIR / "stage1_panel_gws.csv", index=False)
    return panel_df


def _paired_checkpoint_path(cache_root: Path, config_id: str, season: str, gw: int) -> Path:
    return cache_root / "paired_results" / f"{config_id}__{season}__gw{gw:02d}.json"


def _compute_hgw_realized_decayed(
    plans: list[dict[str, Any]],
    tr_net_gw0: int,
    players_map: dict[int, Player],
    outcomes_by_gw: dict[int, OutcomeBatch],
    decay_base: float = 0.85,
) -> float:
    wk_nets: list[float] = []
    for k, plan_k in enumerate(plans):
        t = int(plan_k["gw"])
        pchip = cast(Chip | None, plan_k.get("chip"))
        if k >= 1 and pchip in ("wildcard", "free_hit"):
            break
        if k == 0:
            wk_nets.append(float(tr_net_gw0))
            continue
        p_starters = tuple(int(p) for p in plan_k["lineup"]["starters"])
        p_bench = tuple(int(p) for p in plan_k["lineup"]["bench"])
        p_cap = int(plan_k["lineup"]["captain"])
        p_vice = int(plan_k["lineup"]["vice"])
        planned_squad = tuple(players_map[p] for p in (*p_starters, *p_bench))
        plan_lineup = Lineup(p_starters, p_bench, p_cap, p_vice)
        gross_k, cap_k = score_lineup(
            planned_squad,
            plan_lineup,
            dict(outcomes_by_gw[t].outcomes),
            pchip,
            allow_club_overage=True,
        )
        hits_k = 0 if pchip in ("wildcard", "free_hit") else 4 * max(0, len(plan_k["transfers_in"]) - int(plan_k["free_transfers"]))
        wk_nets.append(float(gross_k + cap_k - hits_k))
    num = sum((decay_base**k) * v for k, v in enumerate(wk_nets))
    den = sum(decay_base**k for k in range(len(wk_nets)))
    return round(num / den, 4) if den > 0 else 0.0


def _paired_worker(
    args: tuple[StrategicConstraintConfig, str, int, ReplayState, tuple[tuple[int, Chip], ...], Path],
) -> dict[str, Any]:
    cfg, season, gw, pre_state, calendar, cache_root = args
    ckpt = _paired_checkpoint_path(cache_root, cfg.config_id, season, gw)
    if ckpt.is_file():
        payload = json.loads(ckpt.read_text(encoding="utf-8"))
        if payload.get("config_spec") == _cfg_spec(cfg):
            return payload["record"]

    _, wide_by_gw, outcomes_by_gw = _get_cached_season_bundle(season, cache_root=cache_root)
    forecast_df = wide_by_gw[gw]
    eff_h = clipped_replay_horizon(gw, last_gw=38, horizon=DEFAULT_HORIZON)
    decision, cert, players_map, xmins = solve_experimental_strategic(
        pre_state,
        eff_h,
        forecast_df,
        cfg,
        calendar,
        target_gap=0.005,
        time_limit_seconds=90.0,
        require_optimal=False,
    )
    validate_decision_legality(pre_state, decision)
    tr = transition(pre_state, decision, outcomes_by_gw[gw])
    chip = dict(calendar).get(gw)
    outcomes_dict: dict[int, Outcome] = dict(outcomes_by_gw[gw].outcomes)
    diag = _compute_gw_diagnostics(
        cfg,
        season,
        "early_wildcard",
        gw,
        chip,
        pre_state,
        decision,
        cert,
        tr,
        players_map,
        xmins,
        outcomes_dict,
    )
    plans = cast(list[dict[str, Any]], cert.strategic_audit["plans"])
    diag["net_1gw"] = int(tr.net)
    diag["hgw_realized_decayed"] = _compute_hgw_realized_decayed(
        plans,
        int(tr.net),
        players_map,
        outcomes_by_gw,
    )
    _write_json_atomic(ckpt, {"config_spec": _cfg_spec(cfg), "record": diag})
    return diag


def _aggregate_stage1_paired(
    configs: list[StrategicConstraintConfig],
    records: list[dict[str, Any]],
) -> pd.DataFrame:
    by_cfg: dict[str, list[dict[str, Any]]] = {}
    for r in records:
        by_cfg.setdefault(r["config_id"], []).append(r)

    b0_map = {(r["season"], int(r["gw"])): r for r in by_cfg["B0_current"]}
    b0_s1_1gw = sum(int(r["net_1gw"]) for r in by_cfg["B0_current"] if r["season"] == "2025-26")
    b0_s2_1gw = sum(int(r["net_1gw"]) for r in by_cfg["B0_current"] if r["season"] == "2024-25")
    b0_sum_1gw = b0_s1_1gw + b0_s2_1gw
    b0_s1_hgw = float(np.mean([float(r["hgw_realized_decayed"]) for r in by_cfg["B0_current"] if r["season"] == "2025-26"]))
    b0_s2_hgw = float(np.mean([float(r["hgw_realized_decayed"]) for r in by_cfg["B0_current"] if r["season"] == "2024-25"]))
    b0_mean_hgw = float(np.mean([float(r["hgw_realized_decayed"]) for r in by_cfg["B0_current"]]))

    rows: list[dict[str, Any]] = []
    for cfg in configs:
        cid = cfg.config_id
        recs = by_cfg[cid]
        s1_recs = [r for r in recs if r["season"] == "2025-26"]
        s2_recs = [r for r in recs if r["season"] == "2024-25"]
        sum_1gw = sum(int(r["net_1gw"]) for r in recs)
        s1_1gw = sum(int(r["net_1gw"]) for r in s1_recs)
        s2_1gw = sum(int(r["net_1gw"]) for r in s2_recs)
        mean_hgw = float(np.mean([float(r["hgw_realized_decayed"]) for r in recs]))
        s1_hgw = float(np.mean([float(r["hgw_realized_decayed"]) for r in s1_recs]))
        s2_hgw = float(np.mean([float(r["hgw_realized_decayed"]) for r in s2_recs]))
        gw_nets = [float(r["net_1gw"]) for r in recs]
        bb_recs = [r for r in recs if r["chip"] == "bench_boost"]
        fh_recs = [r for r in recs if r["chip"] == "free_hit"]
        _ = b0_map
        rows.append(
            {
                "config_id": cid,
                "block": cfg.block,
                "sum_1gw_net": int(sum_1gw),
                "delta_1gw_vs_b0": int(sum_1gw - b0_sum_1gw),
                "s1_delta_1gw": int(s1_1gw - b0_s1_1gw),
                "s2_delta_1gw": int(s2_1gw - b0_s2_1gw),
                "mean_hgw_decayed": round(mean_hgw, 2),
                "delta_hgw_vs_b0": round(mean_hgw - b0_mean_hgw, 2),
                "s1_delta_hgw": round(s1_hgw - b0_s1_hgw, 2),
                "s2_delta_hgw": round(s2_hgw - b0_s2_hgw, 2),
                "p10_1gw_net": round(float(np.percentile(gw_nets, 10)), 2),
                "min_1gw_net": int(min(gw_nets)),
                "no_show_outfield": int(sum(int(r["no_show_outfield_starters"]) for r in recs)),
                "autosub_unfilled_0pt": int(sum(int(r["autosub_unfilled_0pt"]) for r in recs)),
                "autosub_cameo_lt60": int(sum(int(r["autosub_cameo_lt60"]) for r in recs)),
                "gkp_loophole_gws": int(sum(int(r["gkp_loophole"]) for r in recs)),
                "pos_cover_gap_gws": int(sum(int(r["pos_cover_gap"]) for r in recs)),
                "at_min_unbacked_gws": int(sum(int(r["at_min_unbacked"]) for r in recs)),
                "doubtful_gk_gws": int(sum(int(r["doubtful_gk_start"]) for r in recs)),
                "sub65_cap_gws": int(sum(int(r["sub65_captain_start"]) for r in recs)),
                "def_stack_breach_gws": int(sum(int(r["def_stack_breach"]) for r in recs)),
                "gk_transfers": int(sum(int(r["gk_transfer_in"]) for r in recs)),
                "paid_hits": int(sum(int(r["paid_hits"]) for r in recs)),
                "bb_mean_net": round(float(np.mean([float(r["net_1gw"]) for r in bb_recs])), 2) if bb_recs else 0.0,
                "bb_hits": int(sum(int(r["bb_hits"]) for r in bb_recs)),
                "fh_mean_net": round(float(np.mean([float(r["net_1gw"]) for r in fh_recs])), 2) if fh_recs else 0.0,
                "mean_wall_s": round(float(np.mean([float(r["wall_seconds"]) for r in recs])), 2),
            }
        )
    return pd.DataFrame(rows)


def _build_paired_chip_audit(records: list[dict[str, Any]]) -> pd.DataFrame:
    target_ids = {
        "B0_current",
        "B1_unconstrained_risk",
        "K1_bb_waive_starter_cover",
        "K2_bb_waive_all_risk",
        "K4_fh_cover_light_def_off",
        "K5_fh_cover_off_def_off",
        "C4_unified_1p5",
    }
    rows = [
        {
            "config_id": r["config_id"],
            "season": r["season"],
            "gw": r["gw"],
            "chip": r["chip"],
            "net_1gw": r["net_1gw"],
            "hgw_realized_decayed": r["hgw_realized_decayed"],
            "gross_points": r["gross_points"],
            "captain_increment": r["captain_increment"],
            "hit_points": r["hit_points"],
            "paid_hits": r["paid_hits"],
            "transfers_made": r["transfers_made"],
            "bb_playing_ge60": r["bb_playing_ge60"],
            "bb_playing_gt0": r["bb_playing_gt0"],
            "bb_sub65_count": r["bb_sub65_count"],
            "fh_outfield_cover": r["fh_outfield_cover"],
            "fh_pos_gap": r["fh_pos_gap"],
            "fh_def_stack_breach": r["fh_def_stack_breach"],
            "def_stack_breach": r["def_stack_breach"],
            "active_nailed_outfield": r["active_nailed_outfield"],
        }
        for r in records
        if r["config_id"] in target_ids and r["chip"] in ("bench_boost", "free_hit")
    ]
    return pd.DataFrame(rows).sort_values(["season", "gw", "config_id"], ascending=[False, True, True])


def run_stage1_paired(
    cache_root: Path = DEFAULT_CACHE_ROOT,
    *,
    workers: int = 2,
    max_minutes: float | None = 6.0,
) -> tuple[pd.DataFrame | None, pd.DataFrame | None, bool]:
    """Run 24-lever stratified 16-GW common-state paired + 6-GW decayed rollout screen."""
    t_start = time.perf_counter()
    for season in ("2025-26", "2024-25"):
        if not prepare_season_cache(season, cache_root=cache_root, workers=workers):
            raise RuntimeError(f"Season cache incomplete for {season}")

    # Load Stage 0 baseline checkpoints & pre_states (or run Stage 0 if missing)
    b0 = StrategicConstraintConfig(config_id="B0_current", block="baseline")
    pre_states_by_season: dict[str, dict[int, ReplayState]] = {}
    stage0_weekly_rows: list[dict[str, Any]] = []
    for season in ("2025-26", "2024-25"):
        cal = calendars_for_season(season)["early_wildcard"]
        _, gw_rows, pre_raw, complete = _run_or_load_trajectory(
            b0,
            season,
            "early_wildcard",
            cal,
            cache_root=cache_root,
            target_gap=0.005,
            time_limit_seconds=90.0,
            require_optimal=False,
        )
        if not complete:
            raise RuntimeError(f"Stage 0 checkpoint incomplete for {season}; run --phase stage0 first")
        stage0_weekly_rows.extend(gw_rows)
        pre_states_by_season[season] = {int(k): _replay_state_from_dict(v) for k, v in pre_raw.items()}

    panel_df = select_stratified_panel(pd.DataFrame(stage0_weekly_rows))
    panel_pairs = [(str(r.season), int(r.gw)) for r in panel_df.itertuples(index=False)]

    by_id = {c.config_id: c for c in build_stage1_configs()}
    configs = [by_id[cid] for cid in STAGE1_PAIRED_IDS]

    # Step 1: Ensure B0_current paired checkpoints exist first (used for exact chip-only skip)
    b0_pending = [
        (b0, season, gw, pre_states_by_season[season][gw], calendars_for_season(season)["early_wildcard"], cache_root)
        for season, gw in panel_pairs
        if not _paired_checkpoint_path(cache_root, "B0_current", season, gw).is_file()
    ]
    eff_workers = _resolve_workers(workers)
    chunk_size = eff_workers
    if b0_pending:
        for idx in range(0, len(b0_pending), chunk_size):
            _require_ram_headroom()
            if max_minutes is not None and idx > 0 and (time.perf_counter() - t_start) / 60.0 >= max_minutes:
                print(f"[Stage 1 Paired] Paused during B0_current ({idx}/{len(b0_pending)})", flush=True)
                return None, None, False
            chunk = b0_pending[idx : idx + chunk_size]
            if eff_workers > 1 and len(chunk) > 1:
                with ProcessPoolExecutor(max_workers=eff_workers) as pool:
                    for fut in as_completed([pool.submit(_paired_worker, t) for t in chunk]):
                        fut.result()
            else:
                for t in chunk:
                    _paired_worker(t)

    # Load B0 records for exact chip-only horizon reuse
    b0_records: dict[tuple[str, int], dict[str, Any]] = {}
    for season, gw in panel_pairs:
        b0_ckpt = _paired_checkpoint_path(cache_root, "B0_current", season, gw)
        b0_records[season, gw] = json.loads(b0_ckpt.read_text(encoding="utf-8"))["record"]

    # Step 2: Materialize exact chip-only skips + gather remaining pending paired tasks
    bb_only_ids = {"K1_bb_waive_starter_cover", "K2_bb_waive_all_risk"}
    fh_only_ids = {"K4_fh_cover_light_def_off", "K5_fh_cover_off_def_off"}
    pending_tasks: list[tuple[StrategicConstraintConfig, str, int, ReplayState, tuple[tuple[int, Chip], ...], Path]] = []
    for cfg in configs:
        if cfg.config_id == "B0_current":
            continue
        for season, gw in panel_pairs:
            ckpt = _paired_checkpoint_path(cache_root, cfg.config_id, season, gw)
            if ckpt.is_file():
                payload = json.loads(ckpt.read_text(encoding="utf-8"))
                if payload.get("config_spec") == _cfg_spec(cfg):
                    continue
            cal = calendars_for_season(season)["early_wildcard"]
            chip_by_gw = dict(cal)
            horizon_chips = {chip_by_gw.get(t) for t in range(gw, min(gw + 6, 39))}
            if (cfg.config_id in bb_only_ids and "bench_boost" not in horizon_chips) or (
                cfg.config_id in fh_only_ids and "free_hit" not in horizon_chips
            ):
                cloned = dict(b0_records[season, gw])
                cloned["config_id"] = cfg.config_id
                cloned["block"] = cfg.block
                cloned["wall_seconds"] = 0.0
                _write_json_atomic(ckpt, {"config_spec": _cfg_spec(cfg), "record": cloned})
                continue
            pending_tasks.append((cfg, season, gw, pre_states_by_season[season][gw], cal, cache_root))

    print(
        f"[Stage 1 Paired] Pending MILP solves: {len(pending_tasks)} / {len(configs) * len(panel_pairs)} "
        f"(workers={eff_workers})",
        flush=True,
    )
    if pending_tasks:
        if eff_workers > 1 and len(pending_tasks) > 1:
            next_idx = 0
            solved_this_pass = 0
            in_flight: set[Any] = set()
            elapsed_min = (time.perf_counter() - t_start) / 60.0
            with ProcessPoolExecutor(max_workers=eff_workers) as pool:
                while next_idx < len(pending_tasks) and len(in_flight) < eff_workers:
                    if (
                        max_minutes is not None
                        and elapsed_min >= max_minutes
                        and (solved_this_pass > 0 or len(in_flight) > 0)
                    ):
                        break
                    _require_ram_headroom()
                    in_flight.add(pool.submit(_paired_worker, pending_tasks[next_idx]))
                    next_idx += 1
                    elapsed_min = (time.perf_counter() - t_start) / 60.0

                while in_flight:
                    done, in_flight = wait(in_flight, return_when=FIRST_COMPLETED)
                    for fut in done:
                        rec = fut.result()
                        solved_this_pass += 1
                        print(
                            f"  done {rec['config_id']} {rec['season']} GW{rec['gw']:02d}: "
                            f"1gw={rec['net_1gw']} hgw={rec['hgw_realized_decayed']:.2f} ({rec['wall_seconds']:.1f}s)",
                            flush=True,
                        )
                    elapsed_min = (time.perf_counter() - t_start) / 60.0
                    while (
                        next_idx < len(pending_tasks)
                        and len(in_flight) < eff_workers
                        and (max_minutes is None or elapsed_min < max_minutes)
                    ):
                        _require_ram_headroom()
                        in_flight.add(pool.submit(_paired_worker, pending_tasks[next_idx]))
                        next_idx += 1
            if solved_this_pass < len(pending_tasks):
                print(
                    f"[Stage 1 Paired PAUSED] {solved_this_pass}/{len(pending_tasks)} solved this pass "
                    f"(elapsed={elapsed_min:.2f}m >= {max_minutes}m)",
                    flush=True,
                )
                return None, None, False
        else:
            for idx, t in enumerate(pending_tasks):
                _require_ram_headroom()
                elapsed_min = (time.perf_counter() - t_start) / 60.0
                if max_minutes is not None and idx > 0 and elapsed_min >= max_minutes:
                    print(
                        f"[Stage 1 Paired PAUSED] {idx}/{len(pending_tasks)} solved this pass "
                        f"(elapsed={elapsed_min:.2f}m >= {max_minutes}m)",
                        flush=True,
                    )
                    return None, None, False
                rec = _paired_worker(t)
                print(
                    f"  done {rec['config_id']} {rec['season']} GW{rec['gw']:02d}: "
                    f"1gw={rec['net_1gw']} hgw={rec['hgw_realized_decayed']:.2f} ({rec['wall_seconds']:.1f}s)",
                    flush=True,
                )

    all_records = [
        json.loads(_paired_checkpoint_path(cache_root, cfg.config_id, season, gw).read_text(encoding="utf-8"))["record"]
        for cfg in configs
        for season, gw in panel_pairs
    ]
    sweep_df = _aggregate_stage1_paired(configs, all_records)
    chip_df = _build_paired_chip_audit(all_records)
    sweep_df.to_csv(OUTPUT_DIR / "stage1_lever_sweep.csv", index=False)
    chip_df.to_csv(OUTPUT_DIR / "stage1_chip_audit.csv", index=False)
    print("STAGE1_PAIRED_COMPLETE=true", flush=True)
    return sweep_df, chip_df, True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--phase",
        choices=("prepare", "parity", "stage0", "rolling-345", "stage1-paired", "stage2-rolling", "all"),
        default="all",
    )
    parser.add_argument("--season", choices=sorted(ALLOWED_SEASONS), default=None)
    parser.add_argument("--max-new-gws", type=int, default=None)
    parser.add_argument("--max-minutes", type=float, default=None)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--cache-root", type=Path, default=DEFAULT_CACHE_ROOT)
    args = parser.parse_args()

    if args.phase == "prepare":
        seasons = [args.season] if args.season else ["2025-26", "2024-25"]
        for s in seasons:
            done = prepare_season_cache(
                s,
                cache_root=args.cache_root,
                max_new_gws=args.max_new_gws,
                workers=args.workers,
            )
            print(f"[Prepare] {s}: complete={done}", flush=True)
        return

    if args.phase in ("parity", "all"):
        run_pruning_parity_check(cache_root=args.cache_root, workers=args.workers, max_minutes=args.max_minutes)
    if args.phase in ("stage0", "all"):
        run_stage0(cache_root=args.cache_root, workers=args.workers, max_minutes=args.max_minutes)
    if args.phase in ("rolling-345", "all"):
        run_rolling_345(cache_root=args.cache_root, workers=args.workers, max_minutes=args.max_minutes)
    if args.phase in ("stage1-paired", "all"):
        run_stage1_paired(cache_root=args.cache_root, workers=args.workers, max_minutes=args.max_minutes)
    if args.phase == "stage2-rolling":
        run_stage2_rolling(cache_root=args.cache_root, workers=args.workers, max_minutes=args.max_minutes)


if __name__ == "__main__":
    main()

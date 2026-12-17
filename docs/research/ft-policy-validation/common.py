"""Shared causal H=10 forecast staging, solver adapter, and exact objective decomposition."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, datetime
import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from typing import Any, Literal, Mapping, Sequence, cast

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[3]
IDEATION_DIR = REPO_ROOT / "docs/research/candidate-ideation"
STRAT_CALIB_DIR = REPO_ROOT / "docs/research/strategic-constraints-calibration"
for _path in (str(REPO_ROOT), str(IDEATION_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from backtesting.historical_qualification import PREDECLARED_GUARDRAIL_CALENDARS_ONE_CHIP_SET, PREDECLARED_GUARDRAIL_CALENDARS_TWO_CHIP_SETS  # noqa: E402
from backtesting.ownership_anchor import OwnershipAnchor, UniverseSchema, solve_ownership_anchor  # noqa: E402
from backtesting.replay_state import Decision, Lineup, OutcomeBatch, Player, ReplayState, state_hash, transfer_squad, transition  # noqa: E402
from backtesting.rolling_replay import clipped_replay_horizon, refresh_replay_market, solve_lineup_milp, validate_decision_legality  # noqa: E402
from backtesting.season_rules import Chip, get_rules, selling_price  # noqa: E402
from backtesting.walkforward import LEDGER_COMPONENTS  # noqa: E402
from commands.run_stage_a_and_b import _outcomes_for_gw  # noqa: E402
from features.availability_snapshots import resolve_latest_snapshot  # noqa: E402
from features.builder import TERMINAL_PLAYER_COLUMNS, build_features  # noqa: E402
from historical_replay_inputs import stage_s1_inputs  # type: ignore[import-not-found]  # noqa: E402
from models.scoring_matrix import Position  # noqa: E402
from run_s1_replay import _expected_fixture_keys, champion_factory  # type: ignore[import-not-found]  # noqa: E402
from s2_historical_replay_inputs import stage_s2_inputs  # type: ignore[import-not-found]  # noqa: E402


def hydrate_mirrors(season: str) -> Any:
    """Load and call strategic-constraints `hydrate_mirrors` without polluting `sys.modules['runner']`."""
    mod_name = "ft_policy_strat_constraints_runner"
    mod = sys.modules.get(mod_name)
    if mod is None:
        runner_path = STRAT_CALIB_DIR / "runner.py"
        spec = importlib.util.spec_from_file_location(mod_name, runner_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"Unable to load mirror helper from {runner_path}")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
    return mod.hydrate_mirrors(season)
from solver.live_ft_policy import apply_live_scenario_arm  # noqa: E402
from solver.scenarios import ARM_STRATEGIC, OUTFIELD_POS_COVER_MIN  # noqa: E402
from solver.solver import prep_data, solve_multi_period_fpl  # noqa: E402
from solver.utils import load_settings  # noqa: E402
from solver.xmins_risk import bench_cover_contribution, outfield_starter_risk_penalty  # noqa: E402

ADMISSIBLE_SEASONS: frozenset[str] = frozenset({"2024-25", "2025-26"})
DEFAULT_H10_CACHE_ROOT: Path = REPO_ROOT / ".tmp/agent/ft-policy-validation/cache"
PANEL_STATE_CACHE_DIR: Path = REPO_ROOT / ".tmp/agent/ft-policy-validation/panel_states_filtered"
ARTIFACTS_DIR: Path = Path(__file__).resolve().parent

DEFAULT_BENCH_WEIGHTS: dict[int, float] = {0: 0.03, 1: 0.21, 2: 0.06, 3: 0.002}
DEFAULT_DECAY_BASE: float = 0.85
DEFAULT_ITB_VALUE: float = 0.08
DEFAULT_VCAP_WEIGHT: float = 0.1
DEFAULT_SOLVE_SECS: int = 60
POOL_FILTER_THRESHOLD: int = 60
POOL_MIN_XMINS_PER_GW: int = 45
POOL_KEEP_TOP_EV_PCT: int = 8
POOL_EV_PER_PRICE_CUTOFF: int = 80
POOL_FODDER_PER_POS: int = 2
CAPTAIN_LINEUP_BOOST: float = 10000.0
VICE_LINEUP_BOOST: float = 5000.0

_POS_TO_ID: dict[Position, int] = {"GK": 1, "D": 2, "M": 3, "F": 4}
_ID_TO_POS: dict[int, Position] = {1: "GK", 2: "D", 3: "M", 4: "F"}
_ID_TO_SOLVER_POS: dict[int, str] = {1: "G", 2: "D", 3: "M", 4: "F"}
_CHIP_SHORT_TO_CANON: dict[str, Chip] = {"WC": "wildcard", "FH": "free_hit", "BB": "bench_boost", "TC": "triple_captain"}


def validate_admissible_season(season: str) -> None:
    """Enforce ADR 0069 seal boundary: strictly bar 2026-27 and unknown seasons."""
    if season not in ADMISSIBLE_SEASONS:
        raise ValueError(f"Season {season!r} is barred; allowed={sorted(ADMISSIBLE_SEASONS)}")


def available_ram_gib() -> float:
    """Return Linux MemAvailable in GiB, falling back to 8.0 GiB elsewhere."""
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / (1024.0 * 1024.0)
    return 8.0


def safe_worker_count(requested: int, *, min_ram_per_worker_gb: float = 2.0) -> int:
    """Clamp worker count when available RAM approaches low-headroom thresholds."""
    avail = available_ram_gib()
    if avail < 3.0:
        return 1
    cap_by_ram = max(1, int((avail - 2.0) // min_ram_per_worker_gb))
    return max(1, min(int(requested), cap_by_ram))


@dataclass(frozen=True)
class FTPolicySpec:
    """FT valuation and objective-mode configuration."""

    config_id: str
    ft_objective_mode: Literal["legacy_diff", "terminal_v2"]
    margins: tuple[float, float, float, float]
    c_use: float
    c_waste: float
    w_hold: float = 0.0
    ft_value: float = 0.0
    is_legacy_comparator: bool = False
    description: str = ""

    @property
    def ft_value_list(self) -> dict[str, float]:
        return {
            "2": round(float(self.margins[0]), 4),
            "3": round(float(self.margins[1]), 4),
            "4": round(float(self.margins[2]), 4),
            "5": round(float(self.margins[3]), 4),
        }

    def to_ft_options(self) -> dict[str, Any]:
        return {
            "ft_value": float(self.ft_value),
            "ft_value_list": self.ft_value_list,
            "ft_use_penalty": float(self.c_use),
            "ft_overflow_penalty": float(self.c_waste),
            "spare_ft_hold_weight": float(self.w_hold),
        }


PHASE3_CONFIGS: tuple[FTPolicySpec, ...] = (
    FTPolicySpec(
        config_id="LEGACY_S0",
        ft_objective_mode="legacy_diff",
        margins=(2.40, 1.44, 0.72, 0.24),
        c_use=0.40,
        c_waste=0.40,
        w_hold=0.0,
        ft_value=1.5,
        is_legacy_comparator=True,
        description="Exact 2026-12-06 LEGACY_S0 on legacy_diff",
    ),
    FTPolicySpec(
        config_id="S0_legacy_u00",
        ft_objective_mode="terminal_v2",
        margins=(2.40, 1.44, 0.72, 0.24),
        c_use=0.00,
        c_waste=0.50,
        description="LEGACY_S0 margins on terminal_v2 with c_use=0.00",
    ),
    FTPolicySpec(
        config_id="S0_legacy_u15",
        ft_objective_mode="terminal_v2",
        margins=(2.40, 1.44, 0.72, 0.24),
        c_use=0.15,
        c_waste=0.50,
        description="LEGACY_S0 margins on terminal_v2 with c_use=0.15",
    ),
    FTPolicySpec(
        config_id="S0_legacy_u40",
        ft_objective_mode="terminal_v2",
        margins=(2.40, 1.44, 0.72, 0.24),
        c_use=0.40,
        c_waste=0.50,
        description="LEGACY_S0 margins on terminal_v2 with c_use=0.40",
    ),
    FTPolicySpec(
        config_id="S1_cap_at_3_u15",
        ft_objective_mode="terminal_v2",
        margins=(2.40, 1.44, 0.00, 0.00),
        c_use=0.15,
        c_waste=0.50,
        description="Cap FT value at 3 FTs with c_use=0.15",
    ),
    FTPolicySpec(
        config_id="S3_2ft_only_u15",
        ft_objective_mode="terminal_v2",
        margins=(2.40, 0.00, 0.00, 0.00),
        c_use=0.15,
        c_waste=0.50,
        description="2nd-FT value only (2.40, 0, 0, 0) with c_use=0.15",
    ),
    FTPolicySpec(
        config_id="S_new_default_u00",
        ft_objective_mode="terminal_v2",
        margins=(1.60, 0.70, 0.20, 0.00),
        c_use=0.00,
        c_waste=0.50,
        description="Provisional live margins on terminal_v2 with c_use=0.00",
    ),
    FTPolicySpec(
        config_id="S_new_default_u15",
        ft_objective_mode="terminal_v2",
        margins=(1.60, 0.70, 0.20, 0.00),
        c_use=0.15,
        c_waste=0.50,
        description="Provisional live margins on terminal_v2 with c_use=0.15",
    ),
)
POLICY_BY_ID: dict[str, FTPolicySpec] = {cfg.config_id: cfg for cfg in PHASE3_CONFIGS}


def _normalize_wide_frame(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in ("player_id", "position_id", "club_id", "now_cost"):
        out[col] = out[col].astype(int)
    out["purchase_eligible"] = out["purchase_eligible"].astype(bool)
    return out


def _build_h10_gw_wide(
    season_dir: Path,
    seed_dir: Path,
    *,
    season: str,
    gw: int,
    deadline: str,
) -> pd.DataFrame:
    """Build causal H=min(10, 39-gw) Champion wide forecast table for one deadline."""
    path = season_dir / "verified_inputs" / f"gw{gw:02d}"
    horizon = clipped_replay_horizon(gw, last_gw=38, horizon=10)
    features = build_features(
        path,
        gw,
        horizon,
        use_archive_seed=False,
        seed_processed_dir=seed_dir,
        as_of_gw=gw,
        history_before_gw=gw,
        target_deadline=deadline,
        availability_snapshot_root=path / "snapshots",
        season=season,
        require_availability_snapshot=True,
        minutes_prior_source="seed_state",
    )
    history = pd.read_parquet(path / "player_performances.parquet")
    timed_availability = {"status", "chance_of_playing_next_round"}
    terminal = set(features).intersection(TERMINAL_PLAYER_COLUMNS) - timed_availability
    max_hist_gw = max((int(x) for x in history["gameweek_id"].tolist()), default=0) if not history.empty else 0
    if (not history.empty and max_hist_gw >= gw) or terminal:
        raise ValueError(f"Point-in-time forecast invariant failed at {season} GW{gw}")

    features["native_rules_version"] = season
    _, factory, _ = champion_factory()
    model = factory()
    model.fit(history)
    projections = model.predict(features, horizon)

    wide = pd.read_parquet(
        path / "market.parquet",
        columns=["player_id", "position_id", "club_id", "now_cost", "purchase_eligible"],
    )
    snapshot = resolve_latest_snapshot(path / "snapshots", season, gw, deadline)
    if snapshot is None:
        raise ValueError(f"Missing source-bound snapshot at {season} GW{gw}")
    targets = range(gw, gw + horizon)
    expected = _expected_fixture_keys(wide, cast(pd.DataFrame, snapshot["fixtures"]), targets)
    actual = pd.MultiIndex.from_frame(projections[["player_id", "gameweek_id", "fixture_id"]]).sort_values()
    if not actual.is_unique or not actual.equals(expected):
        raise ValueError(f"Incomplete, duplicate, or unexpected forecast fixtures at {season} GW{gw}")

    components: list[str] = list(LEDGER_COMPONENTS)
    if "score_head_adjustment" in projections:
        components.append("score_head_adjustment")
    scoring = projections[["projected_points", "projected_minutes", *components]]
    blank = projections["fixture_id"].eq(-1)
    if (
        not np.isfinite(scoring.to_numpy()).all()
        or not scoring["projected_minutes"].between(0, 90).all()
        or not scoring.loc[blank, ["projected_points", "projected_minutes"]].eq(0).all().all()
        or not np.allclose(scoring[components].sum(axis=1), scoring["projected_points"], atol=1e-4, rtol=0)
    ):
        raise ValueError(f"Unreconciled projection components or invalid minutes at {season} GW{gw}")

    by_pgw = projections.groupby(["player_id", "gameweek_id"])[["projected_points", "projected_minutes"]].sum()
    for target in targets:
        agg = by_pgw.xs(target, level="gameweek_id")
        wide[f"{target}_Pts"] = wide["player_id"].map(agg["projected_points"]).astype(float)
        wide[f"{target}_xMins"] = wide["player_id"].map(agg["projected_minutes"]).astype(float)
    return _normalize_wide_frame(wide)


def prepare_h10_season_cache(
    season: str,
    cache_root: Path = DEFAULT_H10_CACHE_ROOT,
    *,
    workers: int = 4,
) -> Path:
    """Stage causal historical inputs and precompute H=10 Champion wide forecasts for GW1..38."""
    validate_admissible_season(season)
    hydrate_mirrors(season)
    champ_name, _, champ_sha = champion_factory()
    season_dir = cache_root / season
    wide_dir = season_dir / "wide_forecasts_h10"
    meta_path = season_dir / "meta.json"
    all_ready = all((wide_dir / f"gw{gw:02d}.parquet").is_file() for gw in range(1, 39))
    if meta_path.is_file() and all_ready:
        existing = json.loads(meta_path.read_text(encoding="utf-8"))
        if existing.get("champion") == champ_name and int(existing.get("horizon", 0)) == 10:
            return season_dir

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
        manifest = json.loads((REPO_ROOT / "config" / manifest_name).read_text(encoding="utf-8"))
        seed = seed_dir
    else:
        manifest, seed = stage_s1_inputs(season_dir) if season == "2025-26" else stage_s2_inputs(season_dir)

    deadlines = {int(origin["gw"]): str(origin["deadline_utc"]) for origin in manifest["origins"]}
    pending = [gw for gw in range(1, 39) if not (wide_dir / f"gw{gw:02d}.parquet").is_file()]
    if pending:
        eff_workers = safe_worker_count(workers, min_ram_per_worker_gb=2.5)
        if eff_workers > 1 and len(pending) > 1:
            from concurrent.futures import ProcessPoolExecutor, as_completed

            with ProcessPoolExecutor(max_workers=eff_workers) as pool:
                futs = {
                    pool.submit(_write_one_h10_gw, season_dir, seed, season, gw, deadlines[gw], wide_dir): gw
                    for gw in pending
                }
                for fut in as_completed(futs):
                    fut.result()
        else:
            for gw in pending:
                _write_one_h10_gw(season_dir, seed, season, gw, deadlines[gw], wide_dir)

    anchor = solve_ownership_anchor(
        pd.read_parquet(season_dir / "verified_inputs/gw01/market.parquet"),
        season,
        gameweek=1,
        anchor_type="opening",
        schema=UniverseSchema(eligibility_col="purchase_eligible"),
    )
    provenance_note = (
        "GW1-7 settled mirror outcomes, GW8-38 completed <gw archive history; all 38 pre-deadline bootstrap+fixtures"
        if season == "2025-26"
        else "GW1 settled mirror outcomes, GW2-38 completed <gw archive history; kickoff amendments gw..gw+5"
    )
    meta = {
        "season": season,
        "champion": champ_name,
        "champion_sha256": champ_sha,
        "horizon": 10,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "anchor": anchor.to_dict(),
        "provenance_note": provenance_note,
    }
    meta_path.write_text(json.dumps(meta, indent=2, sort_keys=True), encoding="utf-8")
    return season_dir


def _write_one_h10_gw(
    season_dir: Path,
    seed: Path,
    season: str,
    gw: int,
    deadline: str,
    wide_dir: Path,
) -> int:
    wide = _build_h10_gw_wide(season_dir, seed, season=season, gw=gw, deadline=deadline)
    wide.to_parquet(wide_dir / f"gw{gw:02d}.parquet", index=False)
    print(f"[h10-cache] {season} GW{gw:02d} ready ({len(wide)} players)", flush=True)
    return gw


def load_h10_season_bundle(
    season: str,
    cache_root: Path = DEFAULT_H10_CACHE_ROOT,
) -> tuple[OwnershipAnchor, dict[int, pd.DataFrame], dict[int, OutcomeBatch], dict[str, Any]]:
    """Load cached anchor, H=10 wide forecasts (GW1..38), settled OutcomeBatches, and metadata."""
    validate_admissible_season(season)
    season_dir = cache_root / season
    meta = json.loads((season_dir / "meta.json").read_text(encoding="utf-8"))
    anchor = OwnershipAnchor.from_dict(meta["anchor"])
    wide_by_gw = {
        gw: _normalize_wide_frame(pd.read_parquet(season_dir / "wide_forecasts_h10" / f"gw{gw:02d}.parquet"))
        for gw in range(1, 39)
    }
    outcomes_by_gw = {gw: _outcomes_for_gw(season, gw) for gw in range(1, 39)}
    return anchor, wide_by_gw, outcomes_by_gw, meta


def initial_state_from_anchor(season: str, anchor: OwnershipAnchor, gw1_wide: pd.DataFrame) -> ReplayState:
    """Construct legal GW1 opening ReplayState from a GW1 OwnershipAnchor and GW1 market."""
    validate_admissible_season(season)
    rules = get_rules(season)
    rows = {int(r["player_id"]): r for r in gw1_wide.to_dict(orient="records")}
    squad: list[Player] = []
    for pid in anchor.player_ids:
        r = rows[int(pid)]
        price = int(r["now_cost"])
        squad.append(
            Player(
                player_id=int(pid),
                position=_ID_TO_POS[int(r["position_id"])],
                club=int(r["club_id"]),
                purchase=price,
                market=price,
                purchase_eligible=bool(r["purchase_eligible"]),
            )
        )
    bank = 1000 - sum(pl.purchase for pl in squad)
    if bank < 0:
        raise ValueError(f"Anchor squad exceeds £100m at GW1 ({bank})")
    return ReplayState(
        rules_version=season,
        squad=tuple(squad),
        bank=bank,
        rules_id=rules.rules_id,
        deadline=1,
        free_transfers=0,
    )


def build_solver_inputs_for_state(
    state: ReplayState,
    wide_df: pd.DataFrame,
    *,
    policy: FTPolicySpec,
    arm: str = ARM_STRATEGIC,
    chip_calendar: Sequence[tuple[int, Chip]] = (),
    secs: int = DEFAULT_SOLVE_SECS,
    extra_options: Mapping[str, Any] | None = None,
    proj_csv_path: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any], pd.DataFrame]:
    """Assemble (my_data, options, proj_df) for solve_multi_period_fpl from a ReplayState."""
    validate_admissible_season(state.rules_version)
    gw = int(state.deadline)
    horizon = clipped_replay_horizon(gw, last_gw=38, horizon=10)
    gws = list(range(gw, gw + horizon))

    owned_by_id = {p.player_id: p for p in state.squad}
    wide = _normalize_wide_frame(wide_df)
    club_ids = sorted(int(c) for c in wide["club_id"].unique())
    teams = [{"id": cid, "name": f"Club{cid}", "short_name": f"C{cid}"} for cid in club_ids]

    elements: list[dict[str, Any]] = []
    proj_rows: list[dict[str, Any]] = []
    wide_records = wide.to_dict(orient="records")

    for rec in wide_records:
        pid = int(rec["player_id"])
        pos_id = int(rec["position_id"])
        cid = int(rec["club_id"])
        now_cost = int(rec["now_cost"])
        eligible = bool(rec["purchase_eligible"])
        if not eligible and pid not in owned_by_id:
            # Exclude unowned ineligible players directly from pool instead of passing
            # options['banned'], avoiding upstream solver.py:1174 squad_fh[p, w] loop typo.
            continue

        elements.append(
            {
                "id": pid,
                "web_name": f"P{pid}",
                "team": cid,
                "element_type": pos_id,
                "now_cost": now_cost,
            }
        )
        prow: dict[str, Any] = {
            "ID": pid,
            "Name": f"P{pid}",
            "Pos": _ID_TO_SOLVER_POS[pos_id],
            "Price": now_cost / 10.0,
            "Team": f"Club{cid}",
        }
        for w in gws:
            prow[f"{w}_Pts"] = float(rec[f"{w}_Pts"])
            prow[f"{w}_xMins"] = float(rec[f"{w}_xMins"])
        proj_rows.append(prow)

    proj_df = pd.DataFrame(proj_rows)
    if proj_csv_path is not None:
        proj_df.to_csv(proj_csv_path, index=False)

    # For full-season player pools (>POOL_FILTER_THRESHOLD), apply a deterministic H-aware
    # filter preserving 0.0000 objective parity while keeping H=10 chip-window MILPs tractable.
    keep_fodder: list[int] = []
    if len(proj_rows) > POOL_FILTER_THRESHOLD:
        pts_cols = [f"{w}_Pts" for w in gws]
        eligible_pool = [rec for rec in wide_records if bool(rec["purchase_eligible"])]
        for pos_id in (1, 2, 3, 4):
            pos_recs = [r for r in eligible_pool if int(r["position_id"]) == pos_id]
            pos_recs.sort(
                key=lambda r: (
                    int(r["now_cost"]),
                    -sum(float(r[c]) for c in pts_cols),
                    int(r["player_id"]),
                )
            )
            keep_fodder.extend(int(r["player_id"]) for r in pos_recs[:POOL_FODDER_PER_POS])
        pool_xmin_lb = int(POOL_MIN_XMINS_PER_GW * horizon)
        pool_keep_top_ev = POOL_KEEP_TOP_EV_PCT
        pool_ev_price_cutoff = POOL_EV_PER_PRICE_CUTOFF
    else:
        pool_xmin_lb = 0
        pool_keep_top_ev = 100
        pool_ev_price_cutoff = 0

    bootstrap = {
        "elements": elements,
        "teams": teams,
        "events": [{"id": w, "is_next": w == gw, "finished": False} for w in gws],
        "element_types": [
            {"id": 1, "singular_name_short": "GKP", "squad_min_play": 1, "squad_max_play": 1, "squad_select": 2},
            {"id": 2, "singular_name_short": "DEF", "squad_min_play": 3, "squad_max_play": 5, "squad_select": 5},
            {"id": 3, "singular_name_short": "MID", "squad_min_play": 2, "squad_max_play": 5, "squad_select": 5},
            {"id": 4, "singular_name_short": "FWD", "squad_min_play": 1, "squad_max_play": 3, "squad_select": 3},
        ],
    }

    picks = [
        {
            "element": p.player_id,
            "position": idx + 1,
            "purchase_price": p.purchase,
            "selling_price": selling_price(p.purchase, p.market),
            "is_captain": idx == 0,
            "is_vice_captain": idx == 1,
        }
        for idx, p in enumerate(state.squad)
    ]
    my_data = {
        "picks": picks,
        "chips": [],
        "transfers": {"bank": int(state.bank), "limit": int(state.free_transfers), "made": 0},
    }

    use_wc: list[int] = []
    use_fh: list[int] = []
    use_bb: list[int] = []
    use_tc: list[int] = []
    for c_gw, chip in chip_calendar:
        if c_gw in gws:
            if chip == "wildcard":
                use_wc.append(int(c_gw))
            elif chip == "free_hit":
                use_fh.append(int(c_gw))
            elif chip == "bench_boost":
                use_bb.append(int(c_gw))
            elif chip == "triple_captain":
                use_tc.append(int(c_gw))

    base_options = load_settings()
    base_options.update(
        {
            "horizon": horizon,
            "override_next_gw": gw,
            "fpl_bootstrap": bootstrap,
            "fpl_fixtures": [],
            "projections_path": str(proj_csv_path) if proj_csv_path is not None else "",
            "xmin_lb": pool_xmin_lb,
            "keep_top_ev_percent": pool_keep_top_ev,
            "ev_per_price_cutoff": pool_ev_price_cutoff,
            "keep": sorted(set(keep_fodder)),
            "secs": int(secs),
            "gap": 0.0,
            "mip_abs_gap": None,
            "threads": 1,
            "parallel": "off",
            "random_seed": 42,
            "verbose": False,
            "objective": "decay",
            "decay_base": DEFAULT_DECAY_BASE,
            "itb_value": DEFAULT_ITB_VALUE,
            "itb_loss_per_transfer": 0.0,
            "vcap_weight": DEFAULT_VCAP_WEIGHT,
            "bench_weights": dict(DEFAULT_BENCH_WEIGHTS),
            "preseason": False,
            "banned": [],
            "use_wc": sorted(use_wc),
            "use_fh": sorted(use_fh),
            "use_bb": sorted(use_bb),
            "use_tc": sorted(use_tc),
            "chip_limits": {"wc": len(use_wc), "fh": len(use_fh), "bb": len(use_bb), "tc": len(use_tc)},
        }
    )
    options = apply_live_scenario_arm(
        base_options,
        arm,
        ft_options=policy.to_ft_options(),
        historical_comparison=True,
        horizon=horizon,
        decay_base=DEFAULT_DECAY_BASE,
    )
    options["ft_objective_mode"] = policy.ft_objective_mode
    if gw == 1:
        # Enforce GW1 transfer lock after apply_live_scenario_arm (which clears no_transfer_gws).
        options["no_transfer_gws"] = [1]
    if extra_options:
        options.update(dict(extra_options))
        if gw == 1:
            no_tr = [int(x) for x in (options.get("no_transfer_gws") or [])]
            if 1 not in no_tr:
                no_tr.insert(0, 1)
            options["no_transfer_gws"] = no_tr
    return my_data, options, proj_df


def solve_deadline_h10(
    state: ReplayState,
    wide_df: pd.DataFrame,
    *,
    policy: FTPolicySpec,
    arm: str = ARM_STRATEGIC,
    chip_calendar: Sequence[tuple[int, Chip]] = (),
    secs: int = DEFAULT_SOLVE_SECS,
    extra_options: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Run solve_multi_period_fpl for one ReplayState and return solution, options, and metadata."""
    with TemporaryDirectory(prefix="ft_val_solve_") as tmp_str:
        proj_path = Path(tmp_str) / "projections.csv"
        my_data, options, _ = build_solver_inputs_for_state(
            state,
            wide_df,
            policy=policy,
            arm=arm,
            chip_calendar=chip_calendar,
            secs=secs,
            extra_options=extra_options,
            proj_csv_path=proj_path,
        )
        try:
            data = prep_data(my_data, options)
            solutions = solve_multi_period_fpl(data, options)
            if not solutions:
                return {"feasible": False, "status": "Infeasible", "error": "Empty solution list", "options": options}
            sol = solutions[0]
            return {"feasible": True, "sol": sol, "options": options, "data": data}
        except (ValueError, IndexError) as exc:
            return {"feasible": False, "status": "Infeasible", "error": str(exc), "options": options}


def extract_decision_from_solution(
    state: ReplayState,
    sol: Mapping[str, Any],
    wide_df: pd.DataFrame,
) -> Decision:
    """Convert solved next_gw picks into a validated immutable Decision."""
    gw = int(state.deadline)
    picks_df: pd.DataFrame = sol["picks"]
    w_df = cast(pd.DataFrame, picks_df[picks_df["week"] == gw].copy())

    rows = {int(r["player_id"]): r for r in _normalize_wide_frame(wide_df).to_dict(orient="records")}
    chip_strs = {str(c) for c in w_df["chip"].tolist() if str(c)}
    chip: Chip | None = _CHIP_SHORT_TO_CANON[next(iter(chip_strs))] if chip_strs else None

    if chip == "free_hit":
        # Solver represents FH 15-man squad via `squad == 1` with transfer_in/out zeroed out.
        fh_squad_ids = {int(r["id"]) for r in cast(pd.DataFrame, w_df[w_df["squad"] == 1]).to_dict(orient="records")}
        owned_ids = {p.player_id for p in state.squad}
        sold_ids = sorted(owned_ids - fh_squad_ids)
        bought_ids = sorted(fh_squad_ids - owned_ids)
    else:
        sold_df = cast(pd.DataFrame, w_df[w_df["transfer_out"] == 1])
        bought_df = cast(pd.DataFrame, w_df[w_df["transfer_in"] == 1])
        sold_ids = sorted(int(r["id"]) for r in sold_df.to_dict(orient="records"))
        bought_ids = sorted(int(r["id"]) for r in bought_df.to_dict(orient="records"))

    owned_pos: dict[int, Position] = {p.player_id: p.position for p in state.squad}
    bought_by_pos: dict[Position, list[Player]] = {"GK": [], "D": [], "M": [], "F": []}
    for pid in bought_ids:
        rec = rows[pid]
        pos = _ID_TO_POS[int(rec["position_id"])]
        price = int(rec["now_cost"])
        bought_by_pos[pos].append(Player(pid, pos, int(rec["club_id"]), price, price, bool(rec["purchase_eligible"])))

    transfers: list[tuple[int, Player]] = []
    for sid in sold_ids:
        tr_pos = cast(Position, owned_pos[sid])
        transfers.append((sid, bought_by_pos[tr_pos].pop(0)))

    cap_rows = w_df[w_df["captain"] == 1]["id"].tolist()
    vice_rows = w_df[w_df["vicecaptain"] == 1]["id"].tolist()
    if len(cap_rows) != 1 or len(vice_rows) != 1:
        raise ValueError(f"Expected 1 captain and 1 vice at GW{gw}, got cap={cap_rows}, vice={vice_rows}")
    cap_id = int(cap_rows[0])
    vice_id = int(vice_rows[0])

    starters = tuple(sorted(int(pid) for pid in w_df[w_df["lineup"] == 1]["id"].tolist()))
    bench_rows = cast(pd.DataFrame, w_df[w_df["bench"] >= 0]).sort_values("bench")
    bench = tuple(int(pid) for pid in bench_rows["id"].tolist())
    if chip == "bench_boost" or len(starters) != 11:
        # On Bench Boost, solver marks all 15 players `lineup == 1`; derive a legal 11+4
        # partition while guaranteeing captain/vice remain starters.
        updated_squad, _ = transfer_squad(
            state.squad,
            state.bank,
            tuple(transfers),
            allow_pre_transfer_club_overage=gw > 1,
        )
        gw_xp = {p.player_id: float(rows[p.player_id][f"{gw}_Pts"]) for p in updated_squad}
        gw_xp[cap_id] = gw_xp.get(cap_id, 0.0) + CAPTAIN_LINEUP_BOOST
        gw_xp[vice_id] = gw_xp.get(vice_id, 0.0) + VICE_LINEUP_BOOST
        bb_lineup = solve_lineup_milp(updated_squad, gw_xp, allow_club_overage=gw > 1)
        starters = bb_lineup.starters
        bench = bb_lineup.bench

    decision = Decision(
        transfers=tuple(transfers),
        lineup=Lineup(starters=starters, bench=bench, captain=cap_id, vice=vice_id),
        expected_state_hash=state_hash(state),
        issued_deadline=gw,
        chip=chip,
    )
    validate_decision_legality(state, decision)
    return decision


def decompose_plan_objective(
    sol: Mapping[str, Any],
    wide_df: pd.DataFrame,
    options: Mapping[str, Any],
    *,
    initial_squad_ids: Sequence[int] | None = None,
) -> dict[str, Any]:
    """Recompute every active MILP objective term from unrounded wide forecasts and picks."""
    picks_df: pd.DataFrame = sol["picks"]
    stats: Mapping[int, Mapping[str, Any]] = sol["statistics"]
    audit: Mapping[str, Any] = sol["ft_objective_audit"]

    next_gw = int(audit["next_gw"])
    last_gw = int(audit["last_gw"])
    gws = list(range(next_gw, last_gw + 1))
    horizon = len(gws)
    gamma = float(audit["decay_base"])
    ft_mode = str(audit["ft_objective_mode"])
    hit_cost = float(options.get("hit_cost", 4.0))
    vcap_weight = float(options.get("vcap_weight", DEFAULT_VCAP_WEIGHT))
    bench_weights = {int(k): float(v) for k, v in (options.get("bench_weights") or DEFAULT_BENCH_WEIGHTS).items()}
    itb_value = float(options.get("itb_value", DEFAULT_ITB_VALUE))
    ft_use_pen = float(options.get("ft_use_penalty") or 0.0)
    ft_overflow_pen = float(options.get("ft_overflow_penalty") or 0.0)
    ft_value_default = float(options.get("ft_value", 1.5))
    ft_value_list = options.get("ft_value_list") or {}

    wide = _normalize_wide_frame(wide_df)
    pts_lookup: dict[tuple[int, int], float] = {}
    xmins_lookup: dict[tuple[int, int], float] = {}
    pos_lookup: dict[int, int] = {}
    club_lookup: dict[int, int] = {}
    for rec in wide.to_dict(orient="records"):
        pid = int(rec["player_id"])
        pos_lookup[pid] = int(rec["position_id"])
        club_lookup[pid] = int(rec["club_id"])
        for w in gws:
            pts_lookup[pid, w] = float(rec[f"{w}_Pts"])
            xmins_lookup[pid, w] = float(rec[f"{w}_xMins"])

    strategic_mode = bool(options.get("strategic_mode", False))
    strat_opts = dict(options.get("strategic_options") or {})
    hit_friction = float(strat_opts.get("hit_friction", options.get("hit_friction", 0.0))) if strategic_mode else 0.0
    starter_floor = float(strat_opts.get("starter_xmins_floor", 65.0))
    starter_pen = float(strat_opts.get("starter_xmins_penalty", 4.0))
    ramp_width = max(0.0, float(strat_opts.get("xmins_ramp_width", 30.0)))
    include_gk_risk = bool(strat_opts.get("include_gk_starter_risk", True))
    bcover_mode = str(strat_opts.get("bench_cover_mode", "outfield_unified"))
    bcover_min = int(strat_opts.get("bench_cover_min", 11))
    bcover_xmins = float(strat_opts.get("bench_cover_xmins", 65.0))
    bcover_pen = float(strat_opts.get("bench_cover_penalty", 1.5))
    def_stack_cap = int(strat_opts.get("def_stack_cap", 2))
    def_stack_pen = float(strat_opts.get("def_stack_penalty", 1.2))
    gk_friction = float(strat_opts.get("gk_transfer_friction", 1.5))
    gk_waive_inj = bool(strat_opts.get("gk_waive_if_injured", True))
    bb_waive_bc = bool(strat_opts.get("bb_waive_bench_cover", True))
    fh_bc_mode = str(strat_opts.get("fh_bench_cover_mode", "light_outfield"))
    fh_bc_pen = float(strat_opts.get("fh_bench_cover_penalty", 0.5))
    fh_waive_ds = bool(strat_opts.get("fh_waive_def_stack", True))

    if initial_squad_ids is None:
        gw1_df = picks_df[picks_df["week"] == next_gw]
        gw1_chip = next((str(c) for c in gw1_df["chip"].tolist() if str(c)), "")
        if gw1_chip == "FH":
            owned_init = [int(pid) for pid in gw1_df["id"].tolist()]
        else:
            kept = gw1_df[(gw1_df["squad"] == 1) & (gw1_df["transfer_in"] == 0)]["id"].tolist()
            sold = gw1_df[gw1_df["transfer_out"] == 1]["id"].tolist()
            owned_init = [int(pid) for pid in [*kept, *sold]]
    else:
        owned_init = [int(pid) for pid in initial_squad_ids]
    owned_gks = [pid for pid in owned_init if pos_lookup.get(pid) == 1]
    gk_waived_next_gw = bool(
        strategic_mode
        and gk_waive_inj
        and owned_gks
        and max((xmins_lookup.get((pid, next_gw), 0.0) for pid in owned_gks), default=0.0) < starter_floor
    )

    p1_raw = p1_w = p2_10_raw = p2_10_w = 0.0
    vcap_bench_raw = vcap_bench_w = 0.0
    hit_pen_raw = hit_pen_w = 0.0
    strat_pen_raw = strat_pen_w = 0.0
    itb_raw = itb_w = 0.0
    c_waste_raw = c_waste_w = 0.0

    # FT state values for legacy_diff exact diff & holding leakage breakdown
    ft_state_vals: dict[int, float] = {}
    for s in range(6):
        ft_state_vals[s] = ft_state_vals.get(s - 1, 0.0) + float(ft_value_list.get(str(s), ft_value_default) if ft_value_list else ft_value_default)
    legacy_ft_diff_w = 0.0
    legacy_hold_leakage_w = 0.0

    free_used_map = {int(k): int(v) for k, v in audit["free_transfers_used_by_gw"].items()}
    hits_map = {int(k): int(v) for k, v in audit["hits_by_gw"].items()}
    overflow_map = {int(k): int(v) for k, v in audit["overflow_by_gw"].items()}

    for k, w in enumerate(gws):
        disc = pow(gamma, k)
        w_df = cast(pd.DataFrame, picks_df[picks_df["week"] == w])
        w_stat = stats[w]
        chip_w = str(w_stat.get("chip") or "")

        w_lineup_xp = 0.0
        w_vcap_bench = 0.0
        w_starter_risk = 0.0
        w_bcover_all = 0.0
        w_bcover_out = 0.0
        w_bcover_pos: dict[int, float] = {2: 0.0, 3: 0.0, 4: 0.0}
        def_gk_by_club: dict[int, int] = {}
        gk_tr_in = 0

        for row in w_df.to_dict(orient="records"):
            pid = int(row["id"])
            xp = pts_lookup[pid, w]
            xm = xmins_lookup[pid, w]
            pos_id = pos_lookup[pid]
            cid = club_lookup[pid]

            is_lineup = int(row["lineup"]) == 1
            is_squad = int(row["squad"]) == 1
            is_cap = int(row["captain"]) == 1
            is_vice = int(row["vicecaptain"]) == 1
            is_tc = is_cap and chip_w == "TC"
            bench_slot = int(row["bench"])
            is_tr_in = int(row["transfer_in"]) == 1

            w_lineup_xp += xp * ((1 if is_lineup else 0) + (1 if is_cap else 0) + (1 if is_tc else 0))
            w_vcap_bench += xp * (
                (vcap_weight if is_vice else 0.0)
                + (bench_weights.get(bench_slot, 0.0) if bench_slot >= 0 else 0.0)
            )

            if strategic_mode:
                if is_lineup and starter_pen > 0.0:
                    w_starter_risk += outfield_starter_risk_penalty(
                        xm,
                        floor=starter_floor,
                        penalty=starter_pen,
                        ramp_width=ramp_width,
                        is_outfield=(include_gk_risk or pos_id != 1),
                    )
                if is_squad:
                    contrib = bench_cover_contribution(xm, bench_cover_xmins=bcover_xmins, ramp_width=ramp_width)
                    w_bcover_all += contrib
                    if pos_id in (2, 3, 4):
                        w_bcover_out += contrib
                        w_bcover_pos[pos_id] += contrib
                if is_lineup and pos_id in (1, 2):
                    def_gk_by_club[cid] = def_gk_by_club.get(cid, 0) + 1
                if is_tr_in and pos_id == 1:
                    gk_tr_in += 1

        if k == 0:
            p1_raw += w_lineup_xp
            p1_w += disc * w_lineup_xp
        else:
            p2_10_raw += w_lineup_xp
            p2_10_w += disc * w_lineup_xp
        vcap_bench_raw += w_vcap_bench
        vcap_bench_w += disc * w_vcap_bench

        hits_w = int(hits_map.get(w, round(float(w_stat["pt"]))))
        w_hit_pen = -hit_cost * hits_w
        hit_pen_raw += w_hit_pen
        hit_pen_w += disc * w_hit_pen

        w_strat = 0.0
        if strategic_mode:
            w_strat += hit_friction * hits_w + w_starter_risk
            skip_std = (chip_w == "BB" and bb_waive_bc) or (chip_w == "FH" and fh_bc_mode != "same")
            if bcover_mode != "off" and bcover_min > 0 and bcover_pen > 0.0 and not skip_std:
                if bcover_mode == "legacy_15":
                    w_strat += bcover_pen * max(0.0, bcover_min - w_bcover_all)
                elif bcover_mode == "outfield_only":
                    w_strat += bcover_pen * max(0.0, bcover_min - w_bcover_out)
                elif bcover_mode == "outfield_unified":
                    pos_short = sum(max(0.0, target - w_bcover_pos[pos_id]) for pos_id, target in OUTFIELD_POS_COVER_MIN.items())
                    w_strat += bcover_pen * max(0.0, float(bcover_min) - w_bcover_out, pos_short)
            if chip_w == "FH" and bcover_mode != "off" and bcover_min > 0 and fh_bc_mode == "light_outfield" and fh_bc_pen > 0.0:
                w_strat += fh_bc_pen * max(0.0, float(bcover_min) - w_bcover_out)
            if def_stack_cap < 5 and def_stack_pen > 0.0 and not (chip_w == "FH" and fh_waive_ds):
                w_strat += def_stack_pen * sum(max(0, cnt - def_stack_cap) for cnt in def_gk_by_club.values())
            if gk_friction > 0.0 and not (gk_waived_next_gw and w == next_gw) and chip_w not in ("WC", "FH"):
                w_strat += gk_friction * gk_tr_in

        strat_pen_raw -= w_strat
        strat_pen_w -= disc * w_strat

        itb_val_w = float(w_stat["itb"])
        itb_raw += itb_value * itb_val_w
        itb_w += disc * itb_value * itb_val_w

        ov_w = int(overflow_map.get(w, 0))
        if ft_mode == "legacy_diff" or w < 38:
            c_waste_raw -= ft_overflow_pen * ov_w
            c_waste_w -= disc * ft_overflow_pen * ov_w

        if ft_mode == "legacy_diff":
            b_curr = int(round(float(w_stat["ft"])))
            b_next = int(round(float(w_stat["ft_after"])))
            legacy_ft_diff_w += disc * (ft_state_vals[b_next] - ft_state_vals[b_curr])
            if k >= 1:
                legacy_hold_leakage_w += (1.0 - gamma) * pow(gamma, k - 1) * ft_state_vals[b_curr]

    if ft_mode == "terminal_v2":
        c_use_raw = -ft_use_pen * float(sum(free_used_map.values()))
        c_use_w = c_use_raw
        term_raw = float(audit["terminal_ft_raw_value"])
        term_w = float(audit["terminal_ft_contribution"])
        ft_net_w = term_w + c_use_w + c_waste_w
    else:
        tr_counts = {int(w): int(round(float(stats[w]["ft_used"]))) for w in gws}
        c_use_raw = -ft_use_pen * float(sum(tr_counts.values()))
        c_use_w = -ft_use_pen * float(sum(tr_counts[w] * pow(gamma, k) for k, w in enumerate(gws)))
        term_raw = float(audit["terminal_ft_raw_value"])
        term_w = pow(gamma, horizon - 1) * term_raw
        ft_net_w = legacy_ft_diff_w + c_use_w + c_waste_w

    reconciled = p1_w + p2_10_w + vcap_bench_w + hit_pen_w + strat_pen_w + itb_w + ft_net_w
    incumbent = float(sol["solver_incumbent"])
    best_bound = float(sol["solver_best_bound"])
    actual_abs_gap = float(sol["solver_actual_abs_gap"])

    return {
        "feasible": True,
        "ft_objective_mode": ft_mode,
        "next_gw": next_gw,
        "last_gw": last_gw,
        "horizon": horizon,
        "P_1_raw": p1_raw,
        "P_1_weighted": p1_w,
        "P_2_10_raw": p2_10_raw,
        "P_2_10_weighted": p2_10_w,
        "vcap_bench_raw": vcap_bench_raw,
        "vcap_bench_weighted": vcap_bench_w,
        "hit_pen_raw": hit_pen_raw,
        "hit_pen_weighted": hit_pen_w,
        "strategic_pen_raw": strat_pen_raw,
        "strategic_pen_weighted": strat_pen_w,
        "itb_raw": itb_raw,
        "itb_weighted": itb_w,
        "c_use_raw": c_use_raw,
        "c_use_weighted": c_use_w,
        "c_waste_raw": c_waste_raw,
        "c_waste_weighted": c_waste_w,
        "terminal_v_b11_raw": term_raw,
        "terminal_v_b11_weighted": term_w,
        "legacy_ft_diff_weighted": legacy_ft_diff_w,
        "legacy_hold_leakage_weighted": legacy_hold_leakage_w,
        "reconciled_total_weighted": reconciled,
        "solver_incumbent": incumbent,
        "solver_best_bound": best_bound,
        "solver_actual_abs_gap": actual_abs_gap,
        "solver_rel_gap": float(sol["solver_rel_gap"]),
        "solver_certified": bool(sol["solver_certified"]),
        "solver_certification_label": str(sol["solver_certification_label"]),
        "reconciliation_abs_err": abs(reconciled - incumbent),
    }


def extract_trajectory_steps(sol: Mapping[str, Any]) -> list[dict[str, int | str]]:
    """Extract ordered {gw, b_t, u_t, h_t, b_after, chip} trajectory steps from a solved plan."""
    stats: Mapping[int, Mapping[str, Any]] = sol["statistics"]
    audit: Mapping[str, Any] = sol["ft_objective_audit"]
    next_gw = int(audit["next_gw"])
    last_gw = int(audit["last_gw"])
    steps: list[dict[str, int | str]] = []
    for w in range(next_gw, last_gw + 1):
        st = stats[w]
        steps.append(
            {
                "gw": int(w),
                "b_t": int(round(float(st["ft"]))),
                "u_t": int(round(float(st["ft_used"]))),
                "h_t": int(round(float(st["pt"]))),
                "nt_t": int(round(float(st["nt"]))),
                "b_after": int(round(float(st["ft_after"]))),
                "chip": str(st.get("chip") or ""),
            }
        )
    return steps


def format_trajectory_compact(steps: Sequence[Mapping[str, Any]]) -> str:
    """Format 10-GW {b_t,u_t,h_t} trajectory compactly for reports and CSV cells."""
    parts: list[str] = []
    for s in steps:
        chip_tag = f"[{s['chip']}]" if s.get("chip") else ""
        parts.append(f"GW{s['gw']}:({s['b_t']},{s['u_t']},{s['h_t']}){chip_tag}")
    return " ".join(parts)


def serialize_replay_state(state: ReplayState) -> dict[str, Any]:
    """Serialize ReplayState deterministically for JSON checkpointing."""
    return asdict(state)


def deserialize_replay_state(raw: Mapping[str, Any]) -> ReplayState:
    """Restore ReplayState from JSON checkpoint dict."""
    squad = tuple(
        Player(
            player_id=int(p["player_id"]),
            position=cast(Position, str(p["position"])),
            club=int(p["club"]),
            purchase=int(p["purchase"]),
            market=int(p["market"]),
            purchase_eligible=bool(p["purchase_eligible"]),
        )
        for p in raw["squad"]
    )
    chip_history = cast(
        tuple[tuple[int, Chip, int], ...],
        tuple((int(g), cast(Chip, str(c)), int(win)) for g, c, win in raw["chip_history"]),
    )
    return ReplayState(
        rules_version=str(raw["rules_version"]),
        squad=squad,
        bank=int(raw["bank"]),
        rules_id=str(raw["rules_id"]),
        deadline=int(raw["deadline"]),
        free_transfers=int(raw["free_transfers"]),
        chip_history=chip_history,
        previous_transfers=int(raw["previous_transfers"]),
        previous_hits=int(raw["previous_hits"]),
        parent_hash=raw.get("parent_hash"),
    )


def default_calendar_for_season(season: str, name: str = "early_wildcard") -> tuple[tuple[int, Chip], ...]:
    """Return predeclared K=3 chip calendar appropriate for season rules."""
    validate_admissible_season(season)
    if get_rules(season).two_chip_sets:
        return PREDECLARED_GUARDRAIL_CALENDARS_TWO_CHIP_SETS[name]
    return PREDECLARED_GUARDRAIL_CALENDARS_ONE_CHIP_SET[name]


def derive_causal_state_at_deadline(
    season: str,
    target_gw: int,
    *,
    wide_by_gw: Mapping[int, pd.DataFrame],
    outcomes_by_gw: Mapping[int, Any],
    anchor: OwnershipAnchor,
    chip_calendar: Sequence[tuple[int, Chip]],
    policy: FTPolicySpec | None = None,
    cache_dir: Path = PANEL_STATE_CACHE_DIR,
) -> ReplayState:
    """Roll causally from GW1 anchor to `target_gw`, caching every intermediate GW checkpoint."""
    validate_admissible_season(season)
    if target_gw < 1 or target_gw > 38:
        raise ValueError(f"target_gw out of bounds: {target_gw}")
    pol = policy or POLICY_BY_ID["S_new_default_u15"]
    cal_key = "_".join(f"{g}{c[0]}" for g, c in chip_calendar) or "none"

    def _ckpt_path(gw_idx: int) -> Path:
        return cache_dir / f"{season}_gw{gw_idx:02d}_{pol.config_id}_{cal_key}.json"

    target_ckpt = _ckpt_path(target_gw)
    if target_ckpt.is_file():
        return deserialize_replay_state(json.loads(target_ckpt.read_text(encoding="utf-8")))

    cache_dir.mkdir(parents=True, exist_ok=True)
    start_gw = 1
    state = initial_state_from_anchor(season, anchor, wide_by_gw[1])
    for prev_gw in range(target_gw - 1, 1, -1):
        prev_ckpt = _ckpt_path(prev_gw)
        if prev_ckpt.is_file():
            state = deserialize_replay_state(json.loads(prev_ckpt.read_text(encoding="utf-8")))
            start_gw = prev_gw
            break

    for gw in range(start_gw, target_gw):
        state = refresh_replay_market(state, wide_by_gw[gw])
        res = solve_deadline_h10(
            state,
            wide_by_gw[gw],
            policy=pol,
            arm=ARM_STRATEGIC,
            chip_calendar=chip_calendar,
            secs=DEFAULT_SOLVE_SECS,
        )
        if not res["feasible"]:
            raise RuntimeError(f"Failed deriving causal state at {season} GW{gw}: {res.get('error')}")
        decision = extract_decision_from_solution(state, res["sol"], wide_by_gw[gw])
        next_state = refresh_replay_market(transition(state, decision, outcomes_by_gw[gw]).state, wide_by_gw[gw + 1])
        _ckpt_path(gw + 1).write_text(json.dumps(serialize_replay_state(next_state), indent=2), encoding="utf-8")
        state = next_state

    refreshed = refresh_replay_market(state, wide_by_gw[target_gw])
    if not target_ckpt.is_file():
        target_ckpt.write_text(json.dumps(serialize_replay_state(refreshed), indent=2), encoding="utf-8")
    return refreshed

"""Phase 4B follow-up: test `S_new_default_u15` & `S0_legacy_u15` on `terminal_v2` across unconstrained & no_hit (#329)."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path
import sys
from typing import Any

import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]
for _p in (str(REPO_ROOT), str(SCRIPT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backtesting.replay_state import ReplayState  # noqa: E402
from backtesting.season_rules import Chip  # noqa: E402
from common import (  # type: ignore[import-not-found]  # noqa: E402
    ADMISSIBLE_SEASONS,
    DEFAULT_H10_CACHE_ROOT,
    load_h10_season_bundle,
    prepare_h10_season_cache,
    safe_worker_count,
)
from phase4_backtest import (  # type: ignore[import-not-found]  # noqa: E402
    OUT_VERDICT_CSV as PHASE4_VERDICT_CSV,
    evaluate_decision_criteria,
    flatten_trajectory_payloads,
    format_phase4_summary_tables,
    generate_causal_gw1_seeds,
    run_episode_batch,
    run_trajectory_batch,
)
from solver.scenarios import ARM_NO_HIT, ARM_UNCONSTRAINED  # noqa: E402

FOLLOWUP_ARMS: tuple[str, ...] = (ARM_UNCONSTRAINED, ARM_NO_HIT)
FOLLOWUP_CANDIDATES: tuple[str, ...] = ("S_new_default_u15", "S0_legacy_u15")
FOLLOWUP_POLICIES: tuple[str, ...] = ("LEGACY_S0", *FOLLOWUP_CANDIDATES)

OUT_WEEKLY_CSV = SCRIPT_DIR / "phase4b_followup_weekly_log.csv"
OUT_TRAJ_CSV = SCRIPT_DIR / "phase4b_followup_trajectory_summary.csv"
OUT_EPISODES_CSV = SCRIPT_DIR / "phase4b_followup_episodes.csv"
OUT_VERDICT_CSV = SCRIPT_DIR / "phase4b_followup_verdict_summary.csv"
OUT_NOTE = SCRIPT_DIR / "phase4b-arm-followup.md"


def build_combined_all_arm_matrix(
    phase4_verdicts: pd.DataFrame,
    followup_verdicts: pd.DataFrame,
) -> pd.DataFrame:
    """Combine Phase 4 and Phase 4B follow-up verdict rows without duplicates."""
    combined = pd.concat([phase4_verdicts, followup_verdicts], ignore_index=True)
    combined = combined.drop_duplicates(subset=["arm", "alt_policy"], keep="last")
    return combined.sort_values(["arm", "alt_policy"]).reset_index(drop=True)


def write_phase4b_note(
    *,
    traj_df: pd.DataFrame,
    ep_df: pd.DataFrame,
    followup_verdict_df: pd.DataFrame,
    phase4_verdict_df: pd.DataFrame,
    note_path: Path = OUT_NOTE,
) -> None:
    """Write telegraphic Phase 4B follow-up research note with unified all-arm matrix and HITL stop."""
    tables = format_phase4_summary_tables(traj_df, ep_df)
    verdict_md = followup_verdict_df.to_markdown(index=False) if not followup_verdict_df.empty else "_none_"
    combined_df = build_combined_all_arm_matrix(phase4_verdict_df, followup_verdict_df)
    combined_cols = [
        col
        for col in (
            "arm",
            "alt_policy",
            "verdict",
            "mean_delta_pm_net",
            "ci90_low_primary",
            "ci90_high_primary",
            "mean_delta_realized_net",
            "mean_delta_hits",
            "mean_episode_diff_b2",
            "alt_cert_rate",
            "leg_cert_rate",
        )
        if col in combined_df.columns
    ]
    combined_md = combined_df[combined_cols].to_markdown(index=False) if not combined_df.empty else "_none_"

    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    text = f"""# Phase 4B Follow-Up: Unconstrained & No Hit on Moderate `terminal_v2` Policies

**Updated**: {now_iso}  
**Data stamp**: `2024-25` & `2025-26` causal H=10 Champion (`glm_def_l10_sup_k8`) snapshots + native `player_performances.parquet` (`2026-27` sealed, untouched)  
**Season**: `2024-25` (`historical_filter`), `2025-26` (`S-1` development)  
**Status**: Active (Phase 4B follow-up complete; **MANDATORY HITL STOP** — `solver/live_ft_policy.py`, `ADR 0065`, and Glossary untouched)  
**Purpose**: Test `S_new_default_u15` (`c_use=0.15`) and `S0_legacy_u15` (`c_use=0.15` on legacy FT values) on `"terminal_v2"` against exact `LEGACY_S0` across `unconstrained` and `no_hit`, completing the all-arm matrix for #329.  
**Related**: [Validate the shared Free Transfer policy](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/329) · [Phase 4 Note](phase4-rolling-backtest.md) · [Phase 3 Note](phase3-sensitivity-grid.md)  
**Artifact**: [phase4b_followup_verdict_summary.csv](phase4b_followup_verdict_summary.csv) · [phase4b_followup_trajectory_summary.csv](phase4b_followup_trajectory_summary.csv) · [phase4b_followup_episodes.csv](phase4b_followup_episodes.csv) · [phase4b_followup_weekly_log.csv](phase4b_followup_weekly_log.csv)

## Sources

- **Code**: [common.py](common.py), [phase4_backtest.py](phase4_backtest.py), [phase4b_followup.py](phase4b_followup.py)
- **Prior Baseline**: [phase4_verdict_summary.csv](phase4_verdict_summary.csv), cached `LEGACY_S0` `unconstrained`/`no_hit` trajectories (`PHASE4_CKPT_DIR`), `2024-25` & `2025-26` archives (`2026-27` sealed).

## Agent Prompt

```text
Full redo docs/research/ft-policy-validation/phase4b-arm-followup.md

1. Run `uv run python docs/research/ft-policy-validation/phase4b_followup.py --workers 11`.
2. Inspect `phase4b_followup_verdict_summary.csv` (`verdict`, `mean_delta_pm_net`), `phase4b_followup_trajectory_summary.csv` (`pm_net_total`, `realized_net_total`), and `phase4b_followup_episodes.csv` (`C_wait_plus_G_burst`).
3. Run `uv run pytest tests/test_ft_policy_validation_phase4b_followup.py`.
```

## Method

- **Follow-up grid**: Runs `unconstrained` and `no_hit` across all `20` paired GW1–38 trajectories (`10` causal seeds × `2` seasons, exact `K=3` calendars) on `S_new_default_u15` and `S0_legacy_u15` (`ft_objective_mode="terminal_v2"`), paired identically against the bit-for-bit Phase 4 `LEGACY_S0` trajectories and H=10 caches.
- **Episodes & Bootstrap**: Identical `phase4_backtest` episode trigger (`C_wait + G_burst` from legacy perspective, non-overlapping primary `is_primary=True`), two-level paired block (`L=5` GWs) + cluster (`B=10,000`) bootstrap CIs, and 3-criterion verdict rules.

### Metric Definitions & Direction

| Metric | Symbol | Definition / Formula | Direction | Ideal / Benchmark | Description |
|---|---|---|---|---|---|
| **Post-Match xPts Net** | `pm_net_total`, `mean_delta_pm_net` | `sum(pm_gross + pm_cap - hit_pts)` GW1–38 & delta `alt - leg` | Higher $\\uparrow$ | `>= +3.0` delta & `CI90_low > 0` | Low-variance realized-minutes xG/xA/xGC trajectory score |
| **Bootstrap 90% CIs** | `ci90_low_primary`, `ci90_high_primary`, `ci90_low_traj20`, `ci90_high_traj20` | `[p05, p95]` from L=5 block+cluster (`B=10k`) & 20-traj seed bootstrap | Higher `low` $\\uparrow$ | `ci90_low_primary > 0` | Paired uncertainty intervals on season post-match xPts gain |
| **Realized Net & Hits** | `realized_net_total`, `mean_hits`, `mean_delta_realized_net`, `mean_delta_hits` | Actual FPL points net & transfer hit points GW1–38 | Higher net $\\uparrow$ / Lower hits $\\downarrow$ | `>= -2.0` net delta & hits `< 50%` lineup gain | Actual FPL points & hit cost incurred |
| **Episode Net Attribution** | `n_primary`, `C_wait`, `G_burst`, `C_wait_plus_G_burst` | `sum(pm_net_leg - pm_net_alt)` over `t0..tau` (wait `u<=1`, burst `u>=2`) | Lower $\\downarrow$ (`< 0`) | `< 0` on primary `b_t0>=2` | Legacy wait cost vs. burst gain; negative = legacy lost EV |
| **Solver Certification Coverage** | `cert_solves`, `time_capped`, `alt_cert_rate`, `leg_cert_rate` | Count/rate of `gap=0.0, actual_abs_gap<=0.01` vs. 60s time caps | Higher cert $\\uparrow$ | `phase4b_followup_verdict_summary.csv` | Proof coverage per arm & policy |

## Findings

### Stage 4B Follow-Up Verdicts (`phase4b_followup_verdict_summary.csv`)

{verdict_md}

### Combined All-Arm Decision Matrix (`phase4_verdict_summary.csv` + `phase4b_followup_verdict_summary.csv`)

{combined_md}

### Trajectory Averages by Arm & Policy (`phase4b_followup_trajectory_summary.csv`)

{tables["traj_md"]}

### Primary Non-Overlapping Divergence Episodes (`phase4b_followup_episodes.csv`, `is_primary == True`)

{tables["ep_md"]}

### Primary Divergence Episodes at `b_t0 >= 2` (Criterion 3 Subset, `phase4b_followup_episodes.csv`)

{tables["ep_b2_md"]}

### Per-Season Paired Deltas vs. `LEGACY_S0` (`2024-25` vs. `2025-26`, `phase4b_followup_trajectory_summary.csv`)

{tables["season_md"]}

## Decision

- Phase 4B follow-up complete (mandatory HITL stop). Per [Validate the shared Free Transfer policy](https://github.com/JubileeZ/fpl-jubilee-ascent/issues/329), **no edits were made to `solver/live_ft_policy.py`, `ADR 0065`, or Glossary**. Human operator selects final all-arm parameters using the combined matrix above and [phase4b_followup_verdict_summary.csv](phase4b_followup_verdict_summary.csv).

## Risks and unknowns

- Chip-adjacent `H=10` horizons at `60s` log uncertified solves transparently via `alt_cert_rate` and `leg_cert_rate`.
- `2026-27` remains strictly sealed (`ADMISSIBLE_SEASONS = {{"2024-25", "2025-26"}}`).
"""
    note_path.write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=11)
    parser.add_argument("--cache-root", type=Path, default=DEFAULT_H10_CACHE_ROOT)
    parser.add_argument("--note-only", action="store_true")
    args = parser.parse_args()

    phase4_verdict_df = pd.read_csv(PHASE4_VERDICT_CSV) if PHASE4_VERDICT_CSV.is_file() else pd.DataFrame()
    if args.note_only:
        traj_df = pd.read_csv(OUT_TRAJ_CSV)
        ep_df = pd.read_csv(OUT_EPISODES_CSV)
        verdict_df = pd.read_csv(OUT_VERDICT_CSV)
        write_phase4b_note(
            traj_df=traj_df,
            ep_df=ep_df,
            followup_verdict_df=verdict_df,
            phase4_verdict_df=phase4_verdict_df,
        )
        return 0

    eff_workers = safe_worker_count(args.workers, min_ram_per_worker_gb=1.5)
    seeds_by_season: dict[str, list[tuple[ReplayState, tuple[tuple[int, Chip], ...]]]] = {}
    for season in sorted(ADMISSIBLE_SEASONS):
        prepare_h10_season_cache(season, cache_root=args.cache_root, workers=4)
        _, wide_by_gw, _, _ = load_h10_season_bundle(season, cache_root=args.cache_root)
        seeds_by_season[season] = generate_causal_gw1_seeds(season, wide_by_gw[1], n_seeds=10)

    all_payloads: list[dict[str, Any]] = []
    for arm in FOLLOWUP_ARMS:
        print(f"Phase 4B follow-up ({arm}): policies={FOLLOWUP_POLICIES}", flush=True)
        all_payloads.extend(
            run_trajectory_batch(
                seeds_by_season,
                arm=arm,
                policy_ids=FOLLOWUP_POLICIES,
                cache_root=args.cache_root,
                eff_workers=eff_workers,
                log_prefix="phase4b",
            )
        )

    weekly_df, traj_df = flatten_trajectory_payloads(all_payloads)
    weekly_df.to_csv(OUT_WEEKLY_CSV, index=False)
    traj_df.to_csv(OUT_TRAJ_CSV, index=False)

    ep_tasks: list[tuple[str, int, str, str, str]] = [
        (season, seed_idx, arm, alt_id, str(args.cache_root))
        for arm in FOLLOWUP_ARMS
        for alt_id in FOLLOWUP_CANDIDATES
        for season in sorted(ADMISSIBLE_SEASONS)
        for seed_idx in range(10)
    ]
    ep_df = run_episode_batch(ep_tasks, eff_workers=eff_workers, log_prefix="phase4b")
    ep_df.to_csv(OUT_EPISODES_CSV, index=False)

    verdict_rows = [
        evaluate_decision_criteria(weekly_df, ep_df, arm=arm, alt_policy=alt_id)
        for arm in FOLLOWUP_ARMS
        for alt_id in FOLLOWUP_CANDIDATES
    ]
    verdict_df = pd.DataFrame(verdict_rows)
    verdict_df.to_csv(OUT_VERDICT_CSV, index=False)
    write_phase4b_note(
        traj_df=traj_df,
        ep_df=ep_df,
        followup_verdict_df=verdict_df,
        phase4_verdict_df=phase4_verdict_df,
    )
    print(
        f"Phase 4B follow-up complete: {len(traj_df)} trajectories, {len(ep_df)} episodes, verdicts:\n"
        f"{verdict_df[['arm', 'alt_policy', 'verdict', 'mean_delta_pm_net', 'ci90_low_primary', 'mean_delta_realized_net', 'mean_episode_diff_b2']].to_string(index=False)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
